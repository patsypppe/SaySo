"""Keyboard shortcuts for the tab actions, and the macOS codes for them.

Key codes are the virtual codes of a US (ANSI) keyboard layout.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from sayso.models import Action, ActionName
from sayso.safety import BROWSER_IDS


@dataclass(frozen=True)
class Shortcut:
    key: str
    modifiers: tuple[str, ...] = ()


KEY_CODES: Mapping[str, int] = MappingProxyType(
    {
        "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9,
        "b": 11, "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "o": 31, "u": 32,
        "i": 34, "p": 35, "l": 37, "j": 38, "k": 40, "n": 45, "m": 46,
        "1": 18, "2": 19, "3": 20, "4": 21, "5": 23, "6": 22, "7": 26, "8": 28, "9": 25,
        "0": 29, "=": 24, "-": 27, "]": 30, "[": 33, "'": 39, ";": 41, "\\": 42, ",": 43,
        "/": 44, ".": 47, "`": 50,
        "return": 36, "tab": 48, "space": 49, "delete": 51, "escape": 53,
        "forwarddelete": 117, "home": 115, "end": 119, "pageup": 116, "pagedown": 121,
        "left": 123, "right": 124, "down": 125, "up": 126,
        "f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97, "f7": 98,
        "f8": 100, "f9": 101, "f10": 109, "f11": 103, "f12": 111,
    }  # fmt: skip
)
# CGEventFlags (CGEventTypes.h).
MODIFIER_FLAGS: Mapping[str, int] = MappingProxyType(
    {"command": 0x100000, "control": 0x40000, "shift": 0x20000, "option": 0x80000}
)
_MODIFIER_NAMES = {
    "cmd": "command", "command": "command", "ctrl": "control", "control": "control",
    "shift": "shift", "option": "option", "opt": "option", "alt": "option",
}  # fmt: skip
_KEY_NAMES = {
    "enter": "return", "esc": "escape", "plus": "=", "minus": "-", "backspace": "delete",
    "spacebar": "space", "comma": ",", "period": ".", "slash": "/",
}  # fmt: skip


def parse_keys(text: str) -> Shortcut | None:
    """Turn "cmd+shift+p" into a Shortcut, or None if it is not exactly one key with modifiers."""
    parts = [part.strip() for part in text.casefold().split("+")]
    *modifiers, key = parts
    key = _KEY_NAMES.get(key, key)
    if key not in KEY_CODES or any(name not in _MODIFIER_NAMES for name in modifiers):
        return None
    return Shortcut(key, tuple(_MODIFIER_NAMES[name] for name in modifiers))


_FIXED: Mapping[ActionName, Shortcut] = MappingProxyType(
    {
        ActionName.NEW_TAB: Shortcut("t", ("command",)),
        ActionName.NEXT_TAB: Shortcut("tab", ("control",)),
        ActionName.PREVIOUS_TAB: Shortcut("tab", ("control", "shift")),
        ActionName.LAST_TAB: Shortcut("9", ("command",)),
        ActionName.CLOSE_TAB: Shortcut("w", ("command",)),
        ActionName.REOPEN_TAB: Shortcut("t", ("command", "shift")),
        ActionName.SEND: Shortcut("return"),
        ActionName.UNDO: Shortcut("z", ("command",)),
        ActionName.REDO: Shortcut("z", ("command", "shift")),
        ActionName.GO_BACK: Shortcut("[", ("command",)),
        ActionName.GO_FORWARD: Shortcut("]", ("command",)),
        ActionName.SAVE: Shortcut("s", ("command",)),
        ActionName.COPY: Shortcut("c", ("command",)),
        ActionName.CUT: Shortcut("x", ("command",)),
        ActionName.PASTE: Shortcut("v", ("command",)),
        ActionName.SELECT_ALL: Shortcut("a", ("command",)),
        ActionName.FIND: Shortcut("f", ("command",)),
        ActionName.RELOAD: Shortcut("r", ("command",)),
        ActionName.ZOOM_IN: Shortcut("=", ("command",)),
        ActionName.ZOOM_OUT: Shortcut("-", ("command",)),
        ActionName.CLOSE_WINDOW: Shortcut("w", ("command",)),
        ActionName.NEW_WINDOW: Shortcut("n", ("command",)),
        ActionName.NEW_LINE: Shortcut("return", ("shift",)),  # never sends, in a chat or anywhere
    }
)


def shortcut_for(action: Action) -> Shortcut:
    if action.name is ActionName.SELECT_TAB:
        return Shortcut(action.args["number"], ("command",))
    return _FIXED[action.name]


_COMMAND_RETURN = Shortcut("return", ("command",))
_SEND_KEYS: Mapping[str, Shortcut] = MappingProxyType(
    {"com.apple.mail": Shortcut("d", ("command", "shift")), "com.microsoft.Outlook": _COMMAND_RETURN}
)


# Every app's own send key, as (key, modifiers), so a key press can be told from a send.
SEND_KEYS = frozenset((s.key, frozenset(s.modifiers)) for s in _SEND_KEYS.values())


def send_shortcut(bundle_id: str, title: str) -> Shortcut:
    """The key that sends in the front app. Plain Return only adds a line in most mail apps."""
    if bundle_id in _SEND_KEYS:
        return _SEND_KEYS[bundle_id]
    if bundle_id in BROWSER_IDS and any(web in title.casefold() for web in ("gmail", "outlook")):
        return _COMMAND_RETURN
    return _FIXED[ActionName.SEND]


CHUNK_UNITS = 20  # what one keyboard event reliably carries


def text_chunks(text: str) -> list[str]:
    """Split text into pieces of at most CHUNK_UNITS UTF-16 units, keeping characters whole."""
    chunks: list[str] = []
    piece, units = "", 0
    for char in text:
        size = 2 if ord(char) > 0xFFFF else 1
        if units + size > CHUNK_UNITS:
            chunks.append(piece)
            piece, units = "", 0
        piece, units = piece + char, units + size
    return [*chunks, piece] if piece else chunks


def utf16_units(text: str) -> int:
    """How many UTF-16 units macOS counts in `text`: two for a character beyond U+FFFF.
    Counted by hand, not with the "utf-16" codec, which Python loads from the app bundle the
    first time it is used: if the bundle was rebuilt while SaySo was open, that load fails."""
    return sum(2 if ord(char) > 0xFFFF else 1 for char in text)
