"""Keyboard shortcuts for the tab actions, and the macOS codes for them.

Key codes are the virtual codes of a US (ANSI) keyboard layout.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from sayso.models import Action, ActionName


@dataclass(frozen=True)
class Shortcut:
    key: str
    modifiers: tuple[str, ...] = ()


KEY_CODES: Mapping[str, int] = MappingProxyType(
    {
        "t": 17, "w": 13, "tab": 48,
        "1": 18, "2": 19, "3": 20, "4": 21, "5": 23, "6": 22, "7": 26, "8": 28, "9": 25,
    }  # fmt: skip
)
# CGEventFlags (CGEventTypes.h).
MODIFIER_FLAGS: Mapping[str, int] = MappingProxyType(
    {"command": 0x100000, "control": 0x40000, "shift": 0x20000}
)

_FIXED: Mapping[ActionName, Shortcut] = MappingProxyType(
    {
        ActionName.NEW_TAB: Shortcut("t", ("command",)),
        ActionName.NEXT_TAB: Shortcut("tab", ("control",)),
        ActionName.PREVIOUS_TAB: Shortcut("tab", ("control", "shift")),
        ActionName.LAST_TAB: Shortcut("9", ("command",)),
        ActionName.CLOSE_TAB: Shortcut("w", ("command",)),
        ActionName.REOPEN_TAB: Shortcut("t", ("command", "shift")),
    }
)


def shortcut_for(action: Action) -> Shortcut:
    if action.name is ActionName.SELECT_TAB:
        return Shortcut(action.args["number"], ("command",))
    return _FIXED[action.name]
