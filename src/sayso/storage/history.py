"""The owner's own command history and the model's token count. Kept on this Mac only.

History holds the words heard, how it ended, step names and a token count: never
typed text on its own, screen text or the model's reply. Both files are replaced
in one step and readable only by the owner. A damaged file is left alone.
"""

import json
import os
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

MAX_ENTRIES, MAX_DAYS, MAX_HEARD_CHARS = 200, 400, 300
MAX_PER_REPLY = 10_000_000  # a larger count from the service is not believable
MAX_FILE_BYTES = 2_000_000


def default_history_path() -> Path:
    return Path.home() / "Library" / "Application Support" / "SaySo" / "history.json"


def default_usage_path() -> Path:
    return default_history_path().with_name("usage.json")


def _stamp() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _today() -> str:
    return date.today().isoformat()


def _read(path: Path) -> tuple[Any, bool]:
    """The file's contents (None if there is no file) and whether it may be written."""
    try:
        with path.open("rb") as file:
            return json.loads(file.read(MAX_FILE_BYTES)), True
    except FileNotFoundError:
        return None, True
    except (OSError, ValueError, RecursionError):
        return None, False


def _write(path: Path, data: object) -> None:
    """Never raises: losing a history line must not break a command."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")  # mode 0600
        temp = Path(name)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                json.dump(data, file)
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    except OSError:
        return


@dataclass(frozen=True)
class Tokens:
    input: int = 0
    output: int = 0
    requests: int = 0

    @property
    def total(self) -> int:
        return self.input + self.output

    def __add__(self, other: "Tokens") -> "Tokens":
        return Tokens(
            self.input + other.input, self.output + other.output, self.requests + other.requests
        )

    def __sub__(self, other: "Tokens") -> "Tokens":
        return Tokens(
            self.input - other.input, self.output - other.output, self.requests - other.requests
        )


def _days_from(data: Any) -> dict[str, Tokens] | None:
    try:
        return {
            date.fromisoformat(day).isoformat(): Tokens(*(int(n) for n in counts))
            for day, counts in data["days"].items()
        }
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


class UsageMeter:
    """Tokens the model service says it used, by day. Thread-safe. Numbers only."""

    def __init__(self, path: Path, today: Callable[[], str] = _today) -> None:
        self._path = path
        self._today = today
        self._lock = threading.Lock()
        data, writable = _read(path)
        days = {} if data is None else _days_from(data)
        self._days = days or {}
        self._writable = writable and days is not None
        self._listeners: tuple[Callable[[Tokens, Tokens], None], ...] = ()

    def subscribe(self, listener: Callable[[Tokens, Tokens], None]) -> None:
        """Called after every count with (today, all time), outside the lock."""
        self._listeners = (*self._listeners, listener)

    def add(self, input_tokens: int, output_tokens: int) -> None:
        if not all(0 <= count <= MAX_PER_REPLY for count in (input_tokens, output_tokens)):
            return
        with self._lock:
            day = self._today()
            used = self._days.get(day, Tokens()) + Tokens(input_tokens, output_tokens, 1)
            kept = sorted({**self._days, day: used}.items())[-MAX_DAYS:]
            self._days = dict(kept)
            if self._writable:
                counts = {d: [t.input, t.output, t.requests] for d, t in self._days.items()}
                _write(self._path, {"version": 1, "days": counts})
            today, total = self.last_days_unlocked(1), sum(self._days.values(), Tokens())
        for listener in self._listeners:
            try:
                listener(today, total)
            except Exception:  # noqa: BLE001 - a display must never stop the counting
                pass

    def last_days_unlocked(self, count: int) -> Tokens:
        first = (date.fromisoformat(self._today()) - timedelta(days=count - 1)).isoformat()
        return sum((t for day, t in self._days.items() if day >= first), Tokens())

    def last_days(self, count: int) -> Tokens:
        """Today and the days before it, `count` days in all."""
        with self._lock:
            return self.last_days_unlocked(count)

    def all_time(self) -> Tokens:
        with self._lock:
            return sum(self._days.values(), Tokens())


class HistoryStore:
    """The last commands, newest first. Thread-safe."""

    def __init__(
        self, path: Path, enabled: Callable[[], bool], *, now: Callable[[], str] = _stamp
    ) -> None:
        self._path = path
        self._enabled = enabled
        self._now = now
        self._lock = threading.Lock()
        data, writable = _read(path)
        entries = data.get("entries") if isinstance(data, dict) else None
        good = isinstance(entries, list) and all(isinstance(item, dict) for item in entries)
        self._entries: tuple[dict[str, Any], ...] = tuple(entries) if good else ()  # type: ignore[arg-type]
        self._writable = writable and (data is None or good)

    def add(self, heard: str, *, result: str, steps: Sequence[str], tokens: int) -> None:
        """Does nothing while history is off."""
        if not self._enabled():
            return
        entry = {
            "at": self._now(), "heard": heard[:MAX_HEARD_CHARS], "result": result,
            "steps": list(steps), "tokens": tokens,
        }
        with self._lock:
            self._entries = (entry, *self._entries)[:MAX_ENTRIES]
            if self._writable:
                _write(self._path, {"version": 1, "entries": list(self._entries)})

    def entries(self) -> tuple[dict[str, Any], ...]:
        with self._lock:
            return self._entries

    def clear(self) -> None:
        """Also removes a damaged file, since the owner asked for it to be gone."""
        with self._lock:
            self._entries = ()
            self._path.unlink(missing_ok=True)
            self._writable = True
