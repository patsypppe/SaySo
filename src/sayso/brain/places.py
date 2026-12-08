"""Finding a file or folder by what was said, inside the owner's saved folders only.

Like files.py, but folders count too, and a saved folder itself can be named ("desktop").
Nothing here changes anything. Links are never followed, so nothing outside a saved folder
can be reached through one.
"""

import os
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from sayso.brain.files import (
    CLEAR_MARGIN,
    MAX_DEPTH,
    MAX_ENTRIES,
    MAX_SECONDS,
    MIN_FUZZY,
    SKIPPED_FOLDERS,
    FileHit,
    file_score,
)
from sayso.brain.fuzzy import compact, similarity
from sayso.clock import Clock
from sayso.storage.config import Folder

MAX_CHOICES = 3
# Folders that are really one thing, such as an app: never looked inside.
PACKAGE_SUFFIXES = (
    ".app", ".bundle", ".framework", ".pkg", ".plugin", ".kext", ".photoslibrary",
    ".xcodeproj", ".xcworkspace", ".playground", ".rtfd", ".scptd", ".pages", ".numbers", ".key",
)  # fmt: skip


@dataclass(frozen=True)
class Place:
    name: str  # "Personal Projects"
    path: str  # absolute
    is_folder: bool
    where: str  # the folder it is in, for a choice: "Desktop/Personal Projects"; "" for a saved folder

    @property
    def saved(self) -> bool:
        """It is one of the folders saved in Settings."""
        return not self.where

    @property
    def label(self) -> str:
        return f"{self.name} (in {self.where})" if self.where else f"{self.name} (saved folder)"


class Places(Protocol):
    def find(self, spoken: str, *, folders_only: bool = False) -> tuple[Place, ...]: ...
    def find_in(self, root: str, spoken: str) -> tuple[Place, ...]:
        """Folders inside `root` only, such as the project open in a code editor."""
        ...


def _score(spoken: str, place: Place) -> float:
    if not place.is_folder:
        return file_score(spoken, FileHit(place.name, place.path, "", place.name))
    want, have = compact(spoken), compact(place.name)
    if not want or not have:
        return 0.0
    if want == have:
        return 1.0
    close = similarity(spoken, place.name)
    return close * 0.9 if close >= MIN_FUZZY else 0.0


def rank_places(spoken: str, places: list[Place]) -> tuple[Place, ...]:
    """Best first: one when it clearly wins, up to three when they are close."""
    scored = sorted(
        ((score, place) for place in places if (score := _score(spoken, place)) > 0),
        key=lambda pair: (-pair[0], pair[1].where.count("/"), pair[1].path),
    )
    if not scored:
        return ()
    best = scored[0][0]
    return tuple(place for score, place in scored if best - score < CLEAR_MARGIN)[:MAX_CHOICES]


def _is_package(name: str) -> bool:
    return name.casefold().endswith(PACKAGE_SUFFIXES)


class DiskPlaces:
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

    def find(self, spoken: str, *, folders_only: bool = False) -> tuple[Place, ...]:
        found: list[Place] = []
        for folder in self._folders():
            found.append(Place(folder.name, folder.path, True, ""))
            found.extend(self._walk(folder))
        if folders_only:
            found = [place for place in found if place.is_folder]
        return rank_places(spoken, found)

    def find_in(self, root: str, spoken: str) -> tuple[Place, ...]:
        found = self._walk(Folder(os.path.basename(root), root))
        return rank_places(spoken, [place for place in found if place.is_folder])

    def _walk(self, folder: Folder) -> list[Place]:
        started, seen = self._clock.monotonic(), 0
        queue: deque[tuple[str, str, int]] = deque([(folder.path, folder.name, 0)])
        found: list[Place] = []
        while queue:
            directory, where, depth = queue.popleft()
            try:
                entries = sorted(os.scandir(directory), key=lambda entry: entry.name)
            except OSError:
                continue
            for entry in entries:
                seen += 1
                if seen > self._max_entries or self._clock.monotonic() - started > self._max_seconds:
                    return found
                if entry.name.startswith("."):
                    continue
                try:
                    if entry.is_symlink():
                        continue
                    folder_like = entry.is_dir(follow_symlinks=False)
                except OSError:
                    continue
                is_folder = folder_like and not _is_package(entry.name)
                found.append(Place(entry.name, entry.path, is_folder, where))
                if is_folder and depth < MAX_DEPTH and entry.name not in SKIPPED_FOLDERS:
                    queue.append((entry.path, f"{where}/{entry.name}", depth + 1))
        return found
