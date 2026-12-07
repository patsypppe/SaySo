"""What the owner taught SaySo with "no, I meant X". Kept on this Mac only.

Each lesson says which misheard words mean which app, website or folder. The file
is replaced in one step and readable only by the owner. A damaged file is never
overwritten: lessons are off until it is fixed or forgotten.
"""

import json
import os
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal, get_args

from sayso.storage.config import clean_text

MAX_LESSONS, MAX_HEARD_WORDS, MAX_HEARD_CHARS, MAX_MEANT_CHARS = 200, 3, 40, 60
MAX_TARGET_CHARS = 200
MAX_FILE_BYTES = 200_000
DAMAGED = "lessons.json could not be read, so lessons are off."

Kind = Literal["app", "site", "folder"]


@dataclass(frozen=True)
class Lesson:
    heard: str
    meant: str
    kind: Kind
    target: str  # bundle id, site id or folder name
    added: str  # YYYY-MM-DD


def default_lessons_path() -> Path:
    return Path.home() / "Library" / "Application Support" / "SaySo" / "lessons.json"


def _today() -> str:
    return time.strftime("%Y-%m-%d")


def _key(heard: str) -> str:
    return " ".join(heard.split()).casefold()


def _checked(lesson: Lesson) -> Lesson:
    """ValueError for anything odd; the same text rules as config.json."""
    heard, meant = clean_text(lesson.heard), clean_text(lesson.meant)
    if len(heard) > MAX_HEARD_CHARS or len(heard.split()) > MAX_HEARD_WORDS:
        raise ValueError("too many words")
    if len(meant) > MAX_MEANT_CHARS or lesson.kind not in get_args(Kind):
        raise ValueError("not a lesson")
    target, added = clean_text(lesson.target), clean_text(lesson.added)
    if len(target) > MAX_TARGET_CHARS:
        raise ValueError("not a lesson")
    return Lesson(heard, meant, lesson.kind, target, added)


def _load(path: Path) -> tuple[Lesson, ...] | None:
    """None if the file is there but cannot be trusted."""
    try:
        with path.open("rb") as file:
            data = json.loads(file.read(MAX_FILE_BYTES))
        if data["version"] != 1:
            return None
        return tuple(_checked(Lesson(**item)) for item in data["lessons"])[-MAX_LESSONS:]
    except FileNotFoundError:
        return ()
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return None


class LessonStore:
    """Thread-safe: the settings window and the command thread both use it."""

    def __init__(self, path: Path, today: Callable[[], str] = _today) -> None:
        self._path = path
        self.today = today
        self._lock = threading.Lock()
        loaded = _load(path)
        self._lessons: tuple[Lesson, ...] = loaded or ()
        self.warning: str | None = DAMAGED if loaded is None else None

    def all(self) -> tuple[Lesson, ...]:
        with self._lock:
            return self._lessons

    def find(self, spoken: str) -> Lesson | None:
        return next((item for item in self.all() if _key(item.heard) == _key(spoken)), None)

    def add(self, lesson: Lesson) -> bool:
        """True if it was kept. A lesson for the same words replaces the old one."""
        try:
            lesson = _checked(lesson)
        except ValueError:
            return False
        with self._lock:
            if self.warning:
                return False
            others = tuple(x for x in self._lessons if _key(x.heard) != _key(lesson.heard))
            return self._save((*others, lesson)[-MAX_LESSONS:])

    def remove(self, heard: str) -> bool:
        """False if the file could not be changed."""
        with self._lock:
            if self.warning:
                return False
            return self._save(tuple(x for x in self._lessons if _key(x.heard) != _key(heard)))

    def clear(self) -> None:
        """Also removes a damaged file, since the owner asked to forget all."""
        with self._lock:
            self._path.unlink(missing_ok=True)
            self._lessons, self.warning = (), None

    def _save(self, lessons: tuple[Lesson, ...]) -> bool:
        data = {"version": 1, "lessons": [asdict(lesson) for lesson in lessons]}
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
        self._lessons = lessons
        return True
