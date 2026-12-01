"""Turns raw key events into press, release and cancel signals.

Pure logic with no macOS imports. The Quartz event tap (hotkey_tap.py) builds
the KeyEvent values. The key codes and flag bits below are checked on a real Mac
in Milestone 1, Task 7.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

# Modifier bits in a Quartz event's flags (from CGEventTypes.h). Caps Lock and
# Fn are left out on purpose: they may be on without the user "holding" them.
SHIFT_FLAG = 0x20000
CONTROL_FLAG = 0x40000
OPTION_FLAG = 0x80000
COMMAND_FLAG = 0x100000
OTHER_MODIFIERS = SHIFT_FLAG | CONTROL_FLAG | COMMAND_FLAG


class HotkeySignal(StrEnum):
    PRESS = "press"
    RELEASE = "release"
    CANCEL = "cancel"


@dataclass(frozen=True)
class KeyEvent:
    """kind: "flags" is a modifier change; "key_down" is any normal key press."""

    kind: Literal["flags", "key_down", "tap_disabled", "sleep"]
    keycode: int
    flags: int
    own: bool = False  # posted by SaySo itself


@dataclass(frozen=True)
class HotkeySpec:
    keycode: int
    device_mask: int  # which physical key (left or right) is down
    family_mask: int  # the modifier family, such as Option


HOTKEYS = {
    "right_option": HotkeySpec(keycode=61, device_mask=0x40, family_mask=OPTION_FLAG),
}


def lookup_hotkey(name: str) -> HotkeySpec:
    try:
        return HOTKEYS[name]
    except KeyError:
        allowed = ", ".join(sorted(HOTKEYS))
        raise ValueError(f"unknown hotkey; use one of: {allowed}") from None


class HotkeyTranslator:
    """Idle -> held -> idle, or held -> cancelled -> idle (when the key is released)."""

    def __init__(self, spec: HotkeySpec) -> None:
        self._spec = spec
        self._state: Literal["idle", "held", "cancelled"] = "idle"

    def feed(self, event: KeyEvent) -> HotkeySignal | None:
        if event.own:
            return None
        if self._state == "idle":
            return self._feed_idle(event)
        if event.kind == "flags" and event.keycode == self._spec.keycode:
            return self._feed_hotkey_change(event)
        if self._state == "cancelled":
            return None
        self._state = "cancelled"
        return HotkeySignal.CANCEL

    def _is_down(self, event: KeyEvent) -> bool:
        return bool(event.flags & self._spec.device_mask) and bool(
            event.flags & self._spec.family_mask
        )

    def _feed_idle(self, event: KeyEvent) -> HotkeySignal | None:
        if event.kind != "flags" or event.keycode != self._spec.keycode:
            return None
        if self._is_down(event) and not event.flags & OTHER_MODIFIERS:
            self._state = "held"
            return HotkeySignal.PRESS
        return None

    def _feed_hotkey_change(self, event: KeyEvent) -> HotkeySignal | None:
        if self._is_down(event):
            return None  # a second press without a release
        was_held = self._state == "held"
        self._state = "idle"
        return HotkeySignal.RELEASE if was_held else None
