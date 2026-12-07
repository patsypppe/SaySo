"""Event log: one JSON line per event, with rotation.

Privacy: only allowlisted field names are written, and text values must be
short codes. Transcripts, queries and other free text cannot reach the disk.
"""

import json
import math
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path

from sayso.clock import Clock

SCHEMA_VERSION = 1
ALLOWED_FIELDS = frozenset(
    {"duration_ms", "status", "reason", "state", "action", "peak_level", "chunks", "code",
     "end", "wait_ms", "turn_p", "kind", "alternatives", "confidence", "count", "tuned", "lang"}
)
DEFAULT_MAX_BYTES = 1_000_000
DEFAULT_BACKUPS = 3
_CODE = re.compile(r"[a-z0-9_.-]{1,40}")

type FieldValue = int | float | bool | str


def default_log_path() -> Path:
    return Path.home() / "Library" / "Logs" / "SaySo" / "events.jsonl"


def _is_safe(value: FieldValue) -> bool:
    if isinstance(value, str):
        return _CODE.fullmatch(value) is not None
    if isinstance(value, float):
        return math.isfinite(value)
    return True


class EventLog:
    """Thread-safe. Logging never raises: failures are counted instead."""

    def __init__(
        self,
        path: Path,
        clock: Clock,
        *,
        wall: Callable[[], float] = time.time,
        max_bytes: int = DEFAULT_MAX_BYTES,
        backups: int = DEFAULT_BACKUPS,
    ) -> None:
        self._path = path
        self._clock = clock
        self._wall = wall
        self._max_bytes = max_bytes
        self._backups = backups
        self._lock = threading.Lock()
        self.rejected = 0
        self.write_failures = 0

    def log(self, request_id: str | None, event: str, **fields: FieldValue) -> None:
        safe: dict[str, FieldValue] = {}
        rejected = 0
        for name, value in fields.items():
            if name in ALLOWED_FIELDS and _is_safe(value):
                safe[name] = value
            else:
                rejected += 1
        record = {
            "schema_version": SCHEMA_VERSION,
            "request_id": request_id,
            "event": event,
            "wall": self._wall(),
            "mono": self._clock.monotonic(),
            **safe,
        }
        line = json.dumps(record, allow_nan=False) + "\n"
        with self._lock:
            self.rejected += rejected
            self._append(line)

    def _append(self, line: str) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as file:
                file.write(line)
            if self._path.stat().st_size >= self._max_bytes:
                self._rotate()
        except OSError:
            self.write_failures += 1

    def _rotate(self) -> None:
        oldest = self._backup(self._backups)
        oldest.unlink(missing_ok=True)
        for number in range(self._backups - 1, 0, -1):
            source = self._backup(number)
            if source.exists():
                source.replace(self._backup(number + 1))
        self._path.replace(self._backup(1))

    def _backup(self, number: int) -> Path:
        return self._path.with_name(f"{self._path.name}.{number}")
