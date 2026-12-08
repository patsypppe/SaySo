"""Snippets: say "type my address" and SaySo types the text saved under that name.

Kept on this Mac only, in a file only the owner can read, replaced in one step. A damaged
file is never overwritten: snippets are off until it is fixed or forgotten. The text is
never logged and never sent to the model.
"""

import json
import os
import tempfile
import threading
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from types import MappingProxyType

from sayso.storage.config import clean_text

MAX_SNIPPETS, MAX_NAME_CHARS, MAX_NAME_WORDS, MAX_TEXT_CHARS = 50, 40, 4, 1000
MAX_FILE_BYTES = 200_000
DAMAGED = "snippets.json could not be read, so snippets are off."


class SnippetError(ValueError):
    """A sentence that is safe to show the owner."""


@dataclass(frozen=True)
class Snippet:
    name: str
    text: str


def default_snippets_path() -> Path:
    return Path.home() / "Library" / "Application Support" / "SaySo" / "snippets.json"


def key_of(name: str) -> str:
    return " ".join(name.split()).casefold()


def checked(snippet: Snippet) -> Snippet:
    try:
        name = clean_text(snippet.name).casefold()
        # Lines are joined: SaySo types one line and never presses Return.
        text = clean_text(" ".join(snippet.text.splitlines()))
    except ValueError:
        raise SnippetError("Use ordinary words, with no hidden characters.") from None
    name = " ".join(name.removeprefix("my ").split())
    if not name or len(name) > MAX_NAME_CHARS or len(name.split()) > MAX_NAME_WORDS:
        raise SnippetError("A snippet name is one to four short words.")
    if not text.strip() or len(text) > MAX_TEXT_CHARS:
        raise SnippetError(f"A snippet is between 1 and {MAX_TEXT_CHARS} characters.")
    return Snippet(name, text)


def _load(path: Path) -> tuple[Snippet, ...] | None:
    try:
        with path.open("rb") as file:
            data = json.loads(file.read(MAX_FILE_BYTES))
        if data["version"] != 1:
            return None
        return tuple(checked(Snippet(item["name"], item["text"])) for item in data["snippets"])[:MAX_SNIPPETS]
    except FileNotFoundError:
        return ()
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return None


class SnippetStore:
    """Thread-safe: the settings window and the command thread both use it."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        loaded = _load(path)
        self._snippets: tuple[Snippet, ...] = loaded or ()
        self.warning: str | None = DAMAGED if loaded is None else None

    def all(self) -> tuple[Snippet, ...]:
        with self._lock:
            return self._snippets

    def by_name(self) -> Mapping[str, str]:
        return MappingProxyType({key_of(s.name): s.text for s in self.all()})

    def add(self, snippet: Snippet) -> None:
        """Raises SnippetError with a sentence for the owner."""
        snippet = checked(snippet)
        with self._lock:
            if self.warning:
                raise SnippetError(self.warning)
            others = tuple(s for s in self._snippets if key_of(s.name) != key_of(snippet.name))
            if len(others) >= MAX_SNIPPETS:
                raise SnippetError(f"There can be at most {MAX_SNIPPETS} snippets.")
            if not self._save((*others, snippet)):
                raise SnippetError("The snippet could not be saved.")

    def remove(self, name: str) -> bool:
        with self._lock:
            if self.warning:
                return False
            return self._save(tuple(s for s in self._snippets if key_of(s.name) != key_of(name)))

    def clear(self) -> None:
        with self._lock:
            self._path.unlink(missing_ok=True)
            self._snippets, self.warning = (), None

    def _save(self, snippets: tuple[Snippet, ...]) -> bool:
        data = {"version": 1, "snippets": [asdict(s) for s in snippets]}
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
        self._snippets = snippets
        return True
