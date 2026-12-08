"""Finding a file by what was said, inside the owner's saved folders only (spec section 5).

Nothing here opens anything. Paths are checked with real paths, so a link or "..".
cannot lead out of a saved folder.
"""

import os
import re
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from sayso.brain.fuzzy import compact, similarity
from sayso.clock import Clock
from sayso.storage.config import Folder

SPOKEN_EXTENSIONS: dict[str, str] = {
    "py": "py", "pie": "py", "python": "py", "js": "js", "javascript": "js", "ts": "ts",
    "typescript": "ts", "json": "json", "jason": "json", "md": "md", "markdown": "md",
    "txt": "txt", "html": "html", "css": "css", "swift": "swift", "java": "java", "go": "go",
    "rs": "rs", "rust": "rs", "yaml": "yaml", "yml": "yml", "toml": "toml", "sh": "sh",
    "cpp": "cpp", "jsx": "jsx", "tsx": "tsx", "ipynb": "ipynb", "notebook": "ipynb",
}  # fmt: skip
SKIPPED_FOLDERS = frozenset(
    "node_modules __pycache__ venv dist build target DerivedData Pods".split()
)
MAX_ENTRIES = 20_000
MAX_DEPTH = 10
MAX_SECONDS = 0.5
MAX_CHOICES = 3
CLEAR_MARGIN = 0.15
MIN_FUZZY = 0.8
_DOT_EXT = re.compile(r"^(?P<stem>.+)\.(?P<ext>[a-z0-9]{1,10})$")


@dataclass(frozen=True)
class FileHit:
    name: str  # "keys.py"
    path: str  # absolute
    folder: str  # the saved folder's name
    rel: str  # "src/sayso/storage/keys.py"


class FileSearch(Protocol):
    def search(self, spoken: str, prefer: str = "") -> tuple[FileHit, ...]: ...


def spoken_file_name(spoken: str) -> tuple[str, str]:
    """("keys", "py") from "keys dot py", "keys.py" or "keys pie". The extension may be empty."""
    text = " ".join(spoken.casefold().replace(" dot ", ".").replace(" slash ", "/").split())
    words = text.split()
    while words and words[0] in ("the", "my"):
        words = words[1:]
    if words and words[-1] == "file":
        words = words[:-1]
    text = " ".join(words)
    if found := _DOT_EXT.match(text):
        return found["stem"].strip(), SPOKEN_EXTENSIONS.get(found["ext"], found["ext"])
    if len(words) > 1 and words[-1] in SPOKEN_EXTENSIONS:
        return " ".join(words[:-1]), SPOKEN_EXTENSIONS[words[-1]]
    return text, ""


def looks_like_file(spoken: str) -> bool:
    """A file name was said: an extension, "dot", or the word "file". "open notes" is an app."""
    words = spoken.casefold().split()
    if "file" in words:
        return True
    if _DOT_EXT.match(" ".join(words)) or "dot" in words:
        return True
    return len(words) > 1 and words[-1] in SPOKEN_EXTENSIONS


def _score(stem: str, ext: str, hit: FileHit) -> float:
    path = Path(hit.name)
    hit_ext = path.suffix.removeprefix(".").casefold()
    if "/" in stem:  # a path end: "storage slash keys py"
        wanted = f"{stem}.{ext}" if ext else stem
        return 1.0 if hit.rel.casefold().endswith(wanted) else 0.0
    want, have = compact(stem), compact(path.stem)
    if not want:
        return 0.0
    if ext and ext != hit_ext:
        return 0.0 if want != have else 0.5  # right name, other kind of file: a weak maybe
    if want == have:
        return 1.0 if ext else 0.9
    similar = similarity(stem, path.stem)
    return similar * 0.9 if similar >= MIN_FUZZY else 0.0


def file_score(spoken: str, hit: FileHit) -> float:
    """How well the words name this file: 1.0 for exactly, 0 for not at all."""
    stem, ext = spoken_file_name(spoken)
    return _score(stem, ext, hit)


def rank_files(spoken: str, hits: Sequence[FileHit], prefer: str = "") -> tuple[FileHit, ...]:
    """Best first. One when there is a clear winner; up to three when they are close."""
    stem, ext = spoken_file_name(spoken)
    scored = sorted(((_score(stem, ext, hit), hit) for hit in hits), key=lambda pair: -pair[0])
    scored = [(score, hit) for score, hit in scored if score > 0]
    if not scored:
        return ()
    best = scored[0][0]
    close = [hit for score, hit in scored if best - score < CLEAR_MARGIN]
    if len(close) > 1 and prefer:
        wanted = prefer.casefold()
        here = [hit for hit in close if wanted in {p.casefold() for p in Path(hit.path).parts}]
        if len(here) == 1:
            return (here[0],)
    return tuple(close[:MAX_CHOICES])


def inside(path: str, folder: str) -> bool:
    """The file really lies in the folder: no "..", and no link that leaves it."""
    try:
        real, root = os.path.realpath(path), os.path.realpath(folder)
        return os.path.commonpath([real, root]) == root and real != root
    except (OSError, ValueError):
        return False


def _hits(folder: Folder, files: Sequence[tuple[str, str]]) -> list[FileHit]:
    return [FileHit(name, path, folder.name, os.path.relpath(path, folder.path)) for name, path in files]


class DiskFiles:
    """Walks the saved folders breadth first, within limits, never following links."""

    def __init__(
        self,
        folders: Callable[[], tuple[Folder, ...]],
        clock: Clock,
        *,
        max_entries: int = MAX_ENTRIES,
        max_seconds: float = MAX_SECONDS,
    ) -> None:
        self._folders = folders
        self._clock = clock
        self._max_entries = max_entries
        self._max_seconds = max_seconds

    def search(self, spoken: str, prefer: str = "") -> tuple[FileHit, ...]:
        found: list[FileHit] = []
        for folder in self._folders():
            found.extend(self._walk(folder))
        return rank_files(spoken, found, prefer)

    def _walk(self, folder: Folder) -> list[FileHit]:
        started, seen = self._clock.monotonic(), 0
        queue: deque[tuple[str, int]] = deque([(folder.path, 0)])
        files: list[tuple[str, str]] = []
        while queue:
            directory, depth = queue.popleft()
            try:
                entries = list(os.scandir(directory))
            except OSError:
                continue
            for entry in entries:
                seen += 1
                if seen > self._max_entries or self._clock.monotonic() - started > self._max_seconds:
                    return _hits(folder, files)
                if entry.name.startswith("."):
                    continue
                try:
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        if depth < MAX_DEPTH and entry.name not in SKIPPED_FOLDERS:
                            queue.append((entry.path, depth + 1))
                    elif entry.is_file(follow_symlinks=False):
                        files.append((entry.name, entry.path))
                except OSError:
                    continue
        return _hits(folder, files)


class ListedFiles:
    """A fixed list of paths, for tests and evals."""

    def __init__(self, folders: tuple[Folder, ...], paths: tuple[str, ...]) -> None:
        self._folders = folders
        self._paths = paths

    def search(self, spoken: str, prefer: str = "") -> tuple[FileHit, ...]:
        found: list[FileHit] = []
        for folder in self._folders:
            prefix = folder.path.rstrip("/") + "/"
            found += _hits(
                folder,
                [(Path(p).name, p) for p in self._paths if p.startswith(prefix)],
            )
        return rank_files(spoken, found, prefer)
