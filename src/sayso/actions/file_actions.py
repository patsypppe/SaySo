"""Making, renaming, moving, copying and trashing files and folders (spec section 7).

Every path is checked again here, at the moment of the change, against the folders saved in
Settings now: the router's choice may be old. Nothing is ever deleted for good: "trash" uses
the Trash, and "undo that" puts things back. Nothing replaces an item that is already there.
No names are logged.
"""

import errno
import os
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from sayso.actions.backend_base import ActionBackend, BackendError
from sayso.actions.cancel import CancelToken, _change
from sayso.brain.file_words import valid_name
from sayso.clock import Clock
from sayso.models import Action, ActionName, ActionResult, AppInfo
from sayso.safety import key_file_reason
from sayso.storage.config import Config

FINDER_ID = "com.apple.finder"
KEEP_S = 10 * 60.0  # how long a change can be taken back with "undo that"
MAX_CHANGES = 20
MAX_COPY_ITEMS = 2_000
MAX_COPY_BYTES = 1_000_000_000
LISTED = 8  # names shown by "what's in"
NOT_SAVED = "That is not inside a folder saved in SaySo Settings."
GONE = "It is no longer there."


@dataclass(frozen=True)
class Change:
    kind: Literal["made", "moved", "copied", "trashed"]  # a rename is a move
    now: str
    before: str = ""
    at: float = 0.0


def _do[T](token: CancelToken, call: Callable[[], T]) -> T:
    """Like _change, and gives back what the call returned."""
    returned: list[T] = []
    _change(token, lambda: returned.append(call()))
    return returned[0]


def _q(name: str) -> str:
    return f"“{name}”"


def _base(path: str) -> str:
    return os.path.basename(path.rstrip("/"))


def _size(path: str) -> tuple[int, int]:
    """(items, bytes) in a folder, counting no further than the copy limits."""
    items = size = 0
    for root, dirs, files in os.walk(path):
        items += len(dirs) + len(files)
        size += sum(os.lstat(os.path.join(root, name)).st_size for name in files)
        if items > MAX_COPY_ITEMS or size > MAX_COPY_BYTES:
            break
    return items, size


def _copy_name(path: str) -> str:
    """Finder's way: "report copy.pdf", then "report copy 2.pdf"."""
    folder, name = os.path.split(path)
    stem, ext = (name, "") if os.path.isdir(path) else os.path.splitext(name)
    for number in range(1, 100):
        label = " copy" if number == 1 else f" copy {number}"
        candidate = os.path.join(folder, f"{stem}{label}{ext}")
        if not os.path.lexists(candidate):
            return candidate
    raise FileExistsError(path)


class FileActions:
    def __init__(
        self,
        backend: ActionBackend,
        clock: Clock,
        config: Callable[[], Config],
    ) -> None:
        self._backend = backend
        self._clock = clock
        self._config = config
        self._changes: list[Change] = []
        self._latest = ""

    @property
    def latest(self) -> str:
        """The item the last file command acted on, for "move it to the trash"."""
        return self._latest

    def run(self, action: Action, token: CancelToken) -> ActionResult:
        handlers: dict[ActionName, Callable[[dict[str, str], CancelToken], ActionResult]] = {
            ActionName.MAKE_FOLDER: self._make,
            ActionName.MAKE_FILE: self._make,
            ActionName.RENAME_ITEM: self._rename,
            ActionName.MOVE_ITEM: self._move,
            ActionName.DUPLICATE_ITEM: self._duplicate,
            ActionName.TRASH_ITEM: self._trash,
            ActionName.REVEAL_ITEM: self._reveal,
            ActionName.LIST_FOLDER: self._list,
            ActionName.COPY_PATH: self._copy_path,
            ActionName.UNDO_FILE_CHANGE: self._undo,
        }
        args = dict(action.args)
        if action.name is ActionName.MAKE_FILE:
            args["kind"] = "file"
        try:
            return handlers[action.name](args, token)
        except FileExistsError:
            return ActionResult("blocked", "Something with that name is already there.")
        except OSError as error:
            if error.errno == errno.EXDEV:
                return ActionResult("failed", "SaySo moves things only within one disk.")
            return ActionResult("failed", f"macOS did not allow that ({error.strerror or 'error'}).")

    # --- checks, made again at the moment of the change ---

    def _roots(self) -> list[str]:
        return [os.path.realpath(folder.path) for folder in self._config().folders]

    def _saved(self, path: str, *, root_ok: bool) -> bool:
        try:
            real = os.path.realpath(path)
            return any(
                os.path.commonpath([real, root]) == root and (root_ok or real != root)
                for root in self._roots()
            )
        except (OSError, ValueError):
            return False

    def _folder_refusal(self, path: str) -> ActionResult | None:
        if not self._saved(path, root_ok=True):
            return ActionResult("blocked", NOT_SAVED)
        if os.path.islink(path) or not os.path.isdir(path):
            return ActionResult("failed", "That folder is no longer there.")
        if self._backend.file_facts(path).package:
            return ActionResult("blocked", "SaySo does not put things inside apps and packages.")
        return None

    def _item_refusal(self, path: str, *, changing: bool = True) -> ActionResult | None:
        if not os.path.lexists(path):
            return ActionResult("failed", GONE)
        if not self._saved(path, root_ok=False):
            in_root = self._saved(path, root_ok=True)
            return ActionResult("blocked", "SaySo leaves folders saved in Settings where they are." if in_root else NOT_SAVED)
        if os.path.islink(path):
            return ActionResult("blocked", "SaySo does not change links.")
        if changing and _base(path).startswith("."):
            return ActionResult("blocked", "SaySo does not change hidden files or folders.")
        if changing and key_file_reason(_base(path)):
            return ActionResult("blocked", "SaySo does not touch files that hold keys or passwords.")
        if changing and self._backend.file_facts(path).package:
            return ActionResult("blocked", "SaySo does not move or change apps and packages.")
        return None

    def _remember(self, change: Change) -> None:
        self._changes = [*self._changes, change][-MAX_CHANGES:]
        self._latest = change.now if change.kind != "trashed" else ""

    def _show(self, path: str) -> None:
        """Select it in Finder, unless Finder is switched off in Settings."""
        if FINDER_ID not in self._config().blocked_apps:
            self._backend.reveal(path)

    # --- one method per action ---

    def _make(self, args: dict[str, str], token: CancelToken) -> ActionResult:
        name, folder = args["name"], args["folder"]
        if (why := valid_name(name)) is not None:
            return ActionResult("blocked", why)
        if (refused := self._folder_refusal(folder)) is not None:
            return refused
        target = os.path.join(folder, name)
        where = args.get("where") or _base(folder)
        if os.path.lexists(target):
            return ActionResult("blocked", f"There is already something called {_q(name)} in {where}.")
        is_file = args.get("kind") == "file"

        def make() -> None:
            if is_file:
                with open(target, "x", encoding="utf-8"):
                    pass
            else:
                os.mkdir(target)

        _change(token, make)
        self._remember(Change("made", target, at=self._clock.monotonic()))
        kind = "file" if is_file else "folder"
        made = f"Made the {kind} {_q(name)} in {where}."
        editor = args.get("editor")
        if not editor:
            self._show(target)
            return ActionResult("verified", made)
        # Made from a code editor: its file list shows the new item by itself. A new file
        # is opened there too, never in Finder, so the editor stays in front.
        if is_file:
            try:
                self._backend.open_file(target, AppInfo(args.get("editor_name") or "the editor", editor))
            except BackendError:
                return ActionResult("verified", f"{made}\nOpen it from the file list.")
            return ActionResult("verified", f"{made}\nIt is open in {args.get('editor_name') or 'the editor'}.")
        return ActionResult("verified", f"{made}\nSay “make a file called … inside it” to add to it.")

    def _rename(self, args: dict[str, str], token: CancelToken) -> ActionResult:
        path, new_name = args["path"], args["new_name"]
        if (refused := self._item_refusal(path)) is not None:
            return refused
        if (why := valid_name(new_name)) is not None:
            return ActionResult("blocked", why)
        old_name = _base(path)
        if new_name == old_name:
            return ActionResult("blocked", f"It is already called {_q(new_name)}.")
        target = os.path.join(os.path.dirname(path), new_name)
        # Only a change of capitals may land on the same name on a Mac disk.
        if os.path.lexists(target) and new_name.casefold() != old_name.casefold():
            return ActionResult("blocked", f"There is already something called {_q(new_name)} there.")
        _change(token, lambda: os.rename(path, target))
        self._remember(Change("moved", target, path, self._clock.monotonic()))
        self._show(target)
        return ActionResult("verified", f"Renamed {_q(old_name)} to {_q(new_name)}.")

    def _move(self, args: dict[str, str], token: CancelToken) -> ActionResult:
        path, folder = args["path"], args["folder"]
        if (refused := self._item_refusal(path) or self._folder_refusal(folder)) is not None:
            return refused
        name, where = _base(path), args.get("where") or _base(folder)
        real, into = os.path.realpath(path), os.path.realpath(folder)
        if os.path.dirname(real) == into:
            return ActionResult("blocked", f"{_q(name)} is already in {where}.")
        if os.path.commonpath([real, into]) == real:
            return ActionResult("blocked", "A folder can't go inside itself.")
        target = os.path.join(folder, name)
        if os.path.lexists(target):
            return ActionResult("blocked", f"There is already something called {_q(name)} in {where}.")
        _change(token, lambda: os.rename(path, target))
        self._remember(Change("moved", target, path, self._clock.monotonic()))
        self._show(target)
        return ActionResult("verified", f"Moved {_q(name)} to {where}.")

    def _duplicate(self, args: dict[str, str], token: CancelToken) -> ActionResult:
        path = args["path"]
        if (refused := self._item_refusal(path)) is not None:
            return refused
        is_folder = os.path.isdir(path)
        items, size = _size(path) if is_folder else (1, os.lstat(path).st_size)
        if items > MAX_COPY_ITEMS or size > MAX_COPY_BYTES:
            return ActionResult("blocked", "That is too big for SaySo to copy. Use Finder for it.")
        target = _copy_name(path)

        def copy() -> None:
            if is_folder:
                shutil.copytree(path, target, symlinks=True)
            else:
                shutil.copy2(path, target, follow_symlinks=False)

        _change(token, copy)
        self._remember(Change("copied", target, path, self._clock.monotonic()))
        self._show(target)
        return ActionResult("verified", f"Made a copy: {_q(_base(target))}.")

    def _trash(self, args: dict[str, str], token: CancelToken) -> ActionResult:
        path = args["path"]
        if (refused := self._item_refusal(path)) is not None:
            return refused
        trashed = _do(token, lambda: self._backend.trash(path))
        self._remember(Change("trashed", trashed, path, self._clock.monotonic()))
        return ActionResult("verified", f"Moved {_q(_base(path))} to the Trash.\nSay “undo that” to bring it back.")

    def _reveal(self, args: dict[str, str], token: CancelToken) -> ActionResult:
        path = args["path"]
        if (refused := self._item_refusal(path, changing=False)) is not None:
            return refused
        if FINDER_ID in self._config().blocked_apps:
            return ActionResult("blocked", "Finder is switched off in SaySo Settings.")
        _change(token, lambda: self._backend.reveal(path))
        self._latest = path
        return ActionResult("verified", f"Showing {_q(_base(path))} in Finder.")

    def _copy_path(self, args: dict[str, str], token: CancelToken) -> ActionResult:
        path = args["path"]
        if (refused := self._item_refusal(path, changing=False)) is not None:
            return refused
        _change(token, lambda: self._backend.set_clipboard(path))
        self._latest = path
        return ActionResult("verified", f"Copied the path of {_q(_base(path))}.")

    def _list(self, args: dict[str, str], token: CancelToken) -> ActionResult:
        folder = args["folder"]
        if (refused := self._folder_refusal(folder)) is not None:
            return refused
        where = args.get("where") or _base(folder)
        entries = [entry for entry in os.scandir(folder) if not entry.name.startswith(".")]
        if not entries:
            return ActionResult("verified", f"{where} is empty.")
        entries.sort(key=lambda entry: (not entry.is_dir(follow_symlinks=False), entry.name.casefold()))
        names = [entry.name for entry in entries[:LISTED]]
        more = f", and {len(entries) - LISTED} more" if len(entries) > LISTED else ""
        count = f"{len(entries)} item{'s' if len(entries) != 1 else ''}"
        return ActionResult("verified", f"{where} has {count}.\n{', '.join(names)}{more}")

    def _undo(self, args: dict[str, str], token: CancelToken) -> ActionResult:
        now = self._clock.monotonic()
        recent = [change for change in self._changes if now - change.at <= KEEP_S]
        if not recent:
            return ActionResult("blocked", "There is no file change to undo.")
        change = recent[-1]
        self._changes = [item for item in self._changes if item is not change]
        if change.kind in ("made", "copied"):
            return self._take_back_new(change, token)
        return self._put_back(change, token)

    def _take_back_new(self, change: Change, token: CancelToken) -> ActionResult:
        """A new item goes to the Trash, and only while nothing was put in it."""
        path, name = change.now, _q(_base(change.now))
        if (refused := self._item_refusal(path)) is not None:
            return refused
        if change.kind == "made" and (os.listdir(path) if os.path.isdir(path) else os.path.getsize(path)):
            return ActionResult("blocked", f"{name} has something in it now, so SaySo left it.")
        _change(token, lambda: self._backend.trash(path))
        self._latest = ""
        what = "the copy" if change.kind == "copied" else name
        return ActionResult("verified", f"Took back {what}. It is in the Trash.")

    def _put_back(self, change: Change, token: CancelToken) -> ActionResult:
        """A move, rename or trash, reversed: only to where it was, and only if that is free."""
        name = _q(_base(change.before))
        if not os.path.lexists(change.now):
            return ActionResult("failed", f"{name} is no longer where SaySo put it.")
        if change.kind != "trashed" and (refused := self._item_refusal(change.now)) is not None:
            return refused
        if not self._saved(change.before, root_ok=False):
            return ActionResult("blocked", NOT_SAVED)
        if os.path.lexists(change.before):
            return ActionResult("blocked", f"Something else is now called {name} there.")
        _change(token, lambda: os.rename(change.now, change.before))
        self._latest = change.before
        self._show(change.before)
        if change.kind == "trashed":
            return ActionResult("verified", f"Brought {name} back from the Trash.")
        return ActionResult("verified", f"Put {name} back.")
