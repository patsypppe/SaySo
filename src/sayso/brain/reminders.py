"""Timers and reminders: "remind me in 20 minutes to stretch", "set a timer for 5 minutes".

The words are parsed here (pure). Reminders live in memory only: they are lost when SaySo
quits, and the text is never logged or sent to the model.
"""

import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from sayso.safety import sanitize_text

MAX_SECONDS = 24 * 60 * 60
MAX_REMINDERS = 20
MAX_TEXT = 120
_UNITS = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600}
_WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty five": 45,
    "forty": 40, "sixty": 60, "ninety": 90,
}  # fmt: skip
_NUMBER = r"(?P<n>\d{1,4}(?:\.\d)?|" + "|".join(sorted(_WORDS, key=len, reverse=True)) + r"|half an?)"
_AMOUNT = _NUMBER + r" ?(?P<unit>seconds?|secs?|minutes?|mins?|hours?|hrs?)"
_IN = rf"(?:in|after) {_AMOUNT}"
_REMIND = (
    re.compile(rf"remind me {_IN}(?: to| that| about)? (?P<text>.+)"),
    re.compile(rf"remind me (?:to |that |about )?(?P<text>.+?) {_IN}"),
)
_TIMERS = (
    re.compile(rf"(?:set (?:a |an )?|start (?:a |an )?)?timer (?:for )?{_AMOUNT}"),
    re.compile(rf"(?:set |start )?(?:a |an )?{_AMOUNT} timer"),
)
_CANCEL = re.compile(r"(?:cancel|stop|clear|delete) (?:all )?(?:my |the )?(?:reminders?|timers?)")
_LIST = re.compile(r"(?:what|which) (?:reminders|timers) (?:do i have|are (?:set|there))|(?:list|show) (?:my |the )?(?:reminders|timers)")


@dataclass(frozen=True)
class Ask:
    kind: str  # "set", "cancel" or "list"
    seconds: int = 0
    text: str = ""  # empty for a timer


AMOUNT = _AMOUNT  # "20 minutes", "half an hour": groups n and unit


def _seconds(found: re.Match[str]) -> int | None:
    number, unit = found["n"], found["unit"]
    if number.startswith("half"):
        amount = 0.5
    elif number in _WORDS:
        amount = float(_WORDS[number])
    else:
        amount = float(number)
    size = next(value for key, value in _UNITS.items() if unit.startswith(key))
    seconds = int(amount * size)
    return seconds if 0 < seconds <= MAX_SECONDS else None


def amount_seconds(found: re.Match[str]) -> int | None:
    """The seconds in a match of AMOUNT, or None when it is zero or longer than a day."""
    return _seconds(found)


def parse_reminder(command: str) -> Ask | None:
    """`command` is lower case and trimmed. None if it is not about reminders."""
    if _CANCEL.fullmatch(command):
        return Ask("cancel")
    if _LIST.fullmatch(command):
        return Ask("list")
    for timer in _TIMERS:
        if found := timer.fullmatch(command):
            seconds = _seconds(found)
            return Ask("set", seconds) if seconds else None
    for pattern in _REMIND:
        if found := pattern.fullmatch(command):
            seconds = _seconds(found)
            text = sanitize_text(found["text"]).strip()[:MAX_TEXT]
            return Ask("set", seconds, text) if seconds and text else None
    return None


def spoken_length(seconds: int) -> str:
    if seconds % 3600 == 0:
        hours = seconds // 3600
        return f"{hours} hour{'s' if hours > 1 else ''}"
    if seconds >= 60 and seconds % 60 == 0:
        minutes = seconds // 60
        return f"{minutes} minute{'s' if minutes > 1 else ''}"
    if seconds > 60:
        return f"{seconds // 60} min {seconds % 60} s"
    return f"{seconds} second{'s' if seconds > 1 else ''}"


Starter = Callable[[float, Callable[[], None]], Callable[[], None]]  # returns a cancel


def _thread_timer(seconds: float, call: Callable[[], None]) -> Callable[[], None]:
    timer = threading.Timer(seconds, call)
    timer.daemon = True
    timer.start()
    return timer.cancel


class Reminders:
    """`notify(text)` is called on a timer thread when one is due."""

    def __init__(
        self,
        notify: Callable[[str], None],
        *,
        start: Starter = _thread_timer,
        now: Callable[[], float] = time.time,
    ) -> None:
        self._notify = notify
        self._start = start
        self._now = now
        self._lock = threading.Lock()
        self._pending: dict[int, tuple[float, str, Callable[[], None]]] = {}
        self._next = 0

    def add(self, seconds: int, text: str) -> bool:
        """False when there are already too many."""
        with self._lock:
            if len(self._pending) >= MAX_REMINDERS:
                return False
            number, self._next = self._next, self._next + 1
            due = self._now() + seconds

        def fire() -> None:
            with self._lock:
                if self._pending.pop(number, None) is None:
                    return  # cancelled
            self._notify(text)

        cancel = self._start(float(seconds), fire)
        with self._lock:
            self._pending[number] = (due, text, cancel)
        return True

    def cancel_all(self) -> int:
        with self._lock:
            pending, self._pending = list(self._pending.values()), {}
        for _, _, cancel in pending:
            cancel()
        return len(pending)

    def upcoming(self) -> list[tuple[float, str]]:
        """(seconds left, text), soonest first."""
        now = self._now()
        with self._lock:
            items = [(due - now, text) for due, text, _ in self._pending.values()]
        return sorted(items)
