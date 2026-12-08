"""Immutable data passed between the router, safety checks and executor."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import Literal, get_args

RouteStatus = Literal["matched", "no_match", "ambiguous", "unsupported"]
ActionStatus = Literal["verified", "sent_unconfirmed", "blocked", "failed", "cancelled"]


class ActionName(StrEnum):
    OPEN_APP = "open_app"
    SWITCH_APP = "switch_app"
    QUIT_APP = "quit_app"
    OPEN_SITE = "open_site"
    SEARCH_GOOGLE = "search_google"
    NEW_TAB = "new_tab"
    NEXT_TAB = "next_tab"
    PREVIOUS_TAB = "previous_tab"
    SELECT_TAB = "select_tab"
    LAST_TAB = "last_tab"
    CLOSE_TAB = "close_tab"
    REOPEN_TAB = "reopen_tab"
    SCROLL = "scroll"
    TYPE_TEXT = "type_text"
    OPEN_FOLDER = "open_folder"
    OPEN_FILE = "open_file"
    SEND = "send"
    UNDO = "undo"
    REDO = "redo"
    GO_BACK = "go_back"
    GO_FORWARD = "go_forward"
    SAVE = "save"
    COMPOSE_MAIL = "compose_mail"
    FILL_FIELD = "fill_field"
    COPY = "copy"
    CUT = "cut"
    PASTE = "paste"
    SELECT_ALL = "select_all"
    FIND = "find"
    RELOAD = "reload"
    ZOOM_IN = "zoom_in"
    ZOOM_OUT = "zoom_out"
    CLOSE_WINDOW = "close_window"
    NEW_WINDOW = "new_window"
    NEW_LINE = "new_line"
    DELETE_TYPED = "delete_typed"
    PRESS_RETURN = "press_return"  # only in a terminal, only when the owner switched typing on
    ARRANGE_WINDOW = "arrange_window"  # the front window: a half of the screen, fill, full screen
    SWITCH_DESKTOP = "switch_desktop"
    MEDIA_KEY = "media_key"  # play or pause, next, previous, volume, mute
    PASTE_EARLIER = "paste_earlier"  # an earlier copy, from the in-memory clipboard history
    # Files and folders, only inside the owner's saved folders. Nothing is ever deleted for good.
    MAKE_FOLDER = "make_folder"
    MAKE_FILE = "make_file"
    RENAME_ITEM = "rename_item"
    MOVE_ITEM = "move_item"
    DUPLICATE_ITEM = "duplicate_item"
    TRASH_ITEM = "trash_item"
    REVEAL_ITEM = "reveal_item"
    LIST_FOLDER = "list_folder"
    COPY_PATH = "copy_path"
    UNDO_FILE_CHANGE = "undo_file_change"


FILE_ACTIONS = frozenset({
    ActionName.MAKE_FOLDER, ActionName.MAKE_FILE, ActionName.RENAME_ITEM, ActionName.MOVE_ITEM,
    ActionName.DUPLICATE_ITEM, ActionName.TRASH_ITEM, ActionName.REVEAL_ITEM,
    ActionName.LIST_FOLDER, ActionName.COPY_PATH, ActionName.UNDO_FILE_CHANGE,
})  # fmt: skip
# The ones "undo that" can take back.
FILE_CHANGES = FILE_ACTIONS - {ActionName.REVEAL_ITEM, ActionName.LIST_FOLDER, ActionName.COPY_PATH}


def _check_status(status: object, allowed: object) -> None:
    if status not in get_args(allowed):
        raise ValueError(f"unknown status: {status!r}")


@dataclass(frozen=True)
class Action:
    name: ActionName
    args: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.name, ActionName):
            raise TypeError("name must be an ActionName")
        if not isinstance(self.args, Mapping):
            raise TypeError("args must be a mapping")
        args = dict(self.args)
        if not all(isinstance(item, str) for pair in args.items() for item in pair):
            # The values are not included: they may hold the user's text.
            raise TypeError("args keys and values must be text")
        object.__setattr__(self, "args", MappingProxyType(args))


@dataclass(frozen=True)
class Choice:
    """One reading offered to the owner when SaySo is not sure."""

    label: str
    action: Action | None = None  # None: the assistant offered it


@dataclass(frozen=True)
class RouteResult:
    status: RouteStatus
    actions: tuple[Action, ...] = ()
    reason: str = ""
    note: str = ""  # what to add to the result, such as what was really heard
    choices: tuple[Choice, ...] = ()  # only with "ambiguous"
    via: str = ""  # "fuzzy" or "lesson": how a name that did not match exactly was found

    def __post_init__(self) -> None:
        _check_status(self.status, RouteStatus)
        actions = tuple(self.actions)
        if not all(isinstance(action, Action) for action in actions):
            raise TypeError("actions must all be Action")
        if (self.status == "matched") != bool(actions):
            raise ValueError("only a matched result has actions, and it needs them")
        object.__setattr__(self, "actions", actions)


@dataclass(frozen=True)
class ActionResult:
    status: ActionStatus
    reason: str = ""

    def __post_init__(self) -> None:
        _check_status(self.status, ActionStatus)


@dataclass(frozen=True)
class AppInfo:
    name: str
    bundle_id: str
    path: str | None = None


@dataclass(frozen=True)
class FocusedField:
    """The text field that has the cursor. `handle` belongs to the backend."""

    role: str
    subrole: str
    settable: bool
    handle: object = field(default=None, compare=False, repr=False)
    label: str = ""  # the field's accessible name, used to spot terminals
    placeholder: str = ""  # the grey hint shown in an empty box, such as "Write your prompt"
    area: float = 0.0  # on screen, in square points: a message box is bigger than a search box
    in_dialog: bool = False  # inside a dialog or sheet, such as a Save panel: Return confirms it


@dataclass(frozen=True)
class Pane:
    """A scrollable part of the front window, in screen points."""

    x: float
    y: float
    width: float
    height: float

    @property
    def center(self) -> tuple[float, float]:
        return (self.x + self.width / 2, self.y + self.height / 2)

    @property
    def area(self) -> float:
        return self.width * self.height


@dataclass(frozen=True)
class FrontDetails:
    """A little of the front window, to help the assistant understand "this" and "here"."""

    title: str = ""
    field_role: str = ""
    field_label: str = ""
    selection: str = ""
    document: str = ""  # the open file's path. Used to name it; never sent to the model
    controls: tuple["ScreenElement", ...] = ()  # a short outline of the window's controls


@dataclass(frozen=True)
class ScreenElement:
    role: str
    label: str
    value: str
    handle: object = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class Screen:
    title: str
    elements: tuple[ScreenElement, ...]
