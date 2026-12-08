"""Named routines: say "work setup" and SaySo opens several apps, websites and folders.

A step is only ever an "open ..." or "switch to ..." phrase. At run time each step goes
through the same router as a spoken command, so a routine can never quit, type, press
keys or click: it holds no more power than saying those words one by one. Kept on this
Mac only. The file is replaced in one step and readable only by the owner. A damaged
file is never overwritten: routines are off until it is fixed or forgotten.
"""

import json
import os
import re
import tempfile
import threading
from dataclasses import asdict, dataclass
from pathlib import Path

from sayso.storage.config import clean_text

MAX_ROUTINES, MAX_STEPS, MAX_NAME_CHARS, MAX_NAME_WORDS, MAX_STEP_CHARS = 30, 12, 40, 4, 70
MAX_FILE_BYTES = 200_000
DAMAGED = "routines.json could not be read, so routines are off."
STEP_START = ("open ", "switch to ")
# A name starting with one of these would clash with a built-in phrase or a routine prefix.
RESERVED_FIRST_WORDS = frozenset(
    "open quit close switch scroll undo redo type write send save copy cut paste select find "
    "zoom reload refresh go back forward cancel never new run start launch set page".split()
)
# Said as a step, these are refused instead of being read as the name of an app.
OTHER_VERBS = frozenset(
    "quit close type press click scroll send write delete search ask enter paste copy cut".split()
)
_SPLIT = re.compile(r"[\n,;]|\band\b", re.IGNORECASE)


class RoutineError(ValueError):
    """A sentence that is safe to show the owner."""


@dataclass(frozen=True)
class Routine:
    name: str
    steps: tuple[str, ...]


def default_routines_path() -> Path:
    return Path.home() / "Library" / "Application Support" / "SaySo" / "routines.json"


def key_of(name: str) -> str:
    return " ".join(name.split()).casefold()


def parse_steps(text: str) -> tuple[str, ...]:
    """Steps typed one per line, or separated by commas or "and". "slack" means "open slack"."""
    steps = []
    for part in _SPLIT.split(text):
        step = " ".join(part.split()).casefold()
        if step:
            other = step.split()[0] in OTHER_VERBS
            steps.append(step if step.startswith(STEP_START) or other else f"open {step}")
    return tuple(steps)


def _clean(text: str) -> str:
    try:
        return clean_text(text).casefold()
    except ValueError:
        raise RoutineError("Use ordinary words, with no hidden characters.") from None


def checked(routine: Routine) -> Routine:
    """RoutineError for anything odd. Names and steps are lower-cased and tidied."""
    name = _clean(routine.name)
    words = name.split()
    if not name or len(name) > MAX_NAME_CHARS or len(words) > MAX_NAME_WORDS:
        raise RoutineError("A routine name is one to four short words.")
    if words[0] in RESERVED_FIRST_WORDS:
        raise RoutineError(f"A routine name cannot start with “{words[0]}”. Pick another name.")
    if not routine.steps or len(routine.steps) > MAX_STEPS:
        raise RoutineError(f"A routine needs between 1 and {MAX_STEPS} steps.")
    steps = tuple(_clean(step) for step in routine.steps)
    for step in steps:
        if not step.startswith(STEP_START) or len(step) > MAX_STEP_CHARS:
            raise RoutineError("Steps can only open or switch to an app, website or folder.")
        if not step.removeprefix("open ").removeprefix("switch to ").strip():
            raise RoutineError("Every step needs a name to open.")
    return Routine(name, steps)


def _load(path: Path) -> tuple[Routine, ...] | None:
    """None if the file is there but cannot be trusted."""
    try:
        with path.open("rb") as file:
            data = json.loads(file.read(MAX_FILE_BYTES))
        if data["version"] != 1:
            return None
        return tuple(
            checked(Routine(item["name"], tuple(item["steps"]))) for item in data["routines"]
        )[:MAX_ROUTINES]
    except FileNotFoundError:
        return ()
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return None


class RoutineStore:
    """Thread-safe: the settings window and the command thread both use it."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        loaded = _load(path)
        self._routines: tuple[Routine, ...] = loaded or ()
        self.warning: str | None = DAMAGED if loaded is None else None

    def all(self) -> tuple[Routine, ...]:
        with self._lock:
            return self._routines

    def add(self, routine: Routine) -> bool:
        """True if it was kept. A routine with the same name replaces the old one."""
        try:
            routine = checked(routine)
        except RoutineError:
            return False
        with self._lock:
            if self.warning:
                return False
            others = tuple(r for r in self._routines if key_of(r.name) != key_of(routine.name))
            if len(others) >= MAX_ROUTINES:
                return False
            return self._save((*others, routine))

    def remove(self, name: str) -> bool:
        """False if the file could not be changed."""
        with self._lock:
            if self.warning:
                return False
            return self._save(tuple(r for r in self._routines if key_of(r.name) != key_of(name)))

    def clear(self) -> None:
        """Also removes a damaged file, since the owner asked to forget all."""
        with self._lock:
            self._path.unlink(missing_ok=True)
            self._routines, self.warning = (), None

    def _save(self, routines: tuple[Routine, ...]) -> bool:
        data = {"version": 1, "routines": [asdict(routine) for routine in routines]}
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            handle, name = tempfile.mkstemp(dir=self._path.parent, suffix=".tmp")  # 0600
            temp = Path(name)
            try:
                with os.fdopen(handle, "w", encoding="utf-8") as file:
                    json.dump(data, file)
                temp.replace(self._path)
            finally:
                temp.unlink(missing_ok=True)
        except OSError:
            return False
        self._routines = routines
        return True
