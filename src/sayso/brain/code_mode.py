"""Code mode: an on/off switch the owner controls. Pure words, no macOS imports.

It is never switched on by itself: only "code mode on", the menu bar item, or the Code Mode
switch in Settings. While it is on, every request goes to the assistant with a brief on
working in a code editor (see code_brief.py), instead of SaySo's fixed phrases.
"""

import re
import threading

_ON = re.compile(
    r"(?:code mode(?: on)?|(?:switch|turn|put) (?:on|into) code mode|(?:start|enter|enable|begin) code mode"
    r"|(?:switch|turn) code mode on)"
)
_OFF = re.compile(
    r"(?:code mode off|(?:switch|turn) off code mode|(?:switch|turn) code mode off"
    r"|(?:stop|exit|leave|end|disable|quit|close) code mode)"
)


def parse_toggle(command: str) -> bool | None:
    """True for "code mode on", False for "code mode off", None for anything else."""
    if _OFF.fullmatch(command):
        return False
    return True if _ON.fullmatch(command) else None


class CodeMode:
    """The owner's choice in this session: None follows the Settings switch."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state: bool | None = None

    def set(self, on: bool) -> None:
        with self._lock:
            self._state = on

    @property
    def state(self) -> bool | None:
        with self._lock:
            return self._state

    def is_on(self, setting: bool) -> bool:
        """On by the owner's say-so in this session, else by the Settings switch. Never by itself."""
        state = self.state
        return setting if state is None else state
