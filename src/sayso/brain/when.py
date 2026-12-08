"""Finding the time in spoken words: "tomorrow at 3", "friday 1 to 2pm", "in 20 minutes".

Pure. The hard part, reading dates in any phrasing, is done by a `FindTime` the caller gives
(Apple's date reader on a Mac, a stand-in in tests). This module adds what that reader misses:
"in 2 hours", a bare "at 7", "for 45 minutes", and meal words it takes as times.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sayso.brain.reminders import AMOUNT, amount_seconds


@dataclass(frozen=True)
class Found:
    start: datetime
    seconds: float  # a length the words gave ("1 to 2pm"), 0 when none
    span: tuple[int, int]  # where the time words are


FindTime = Callable[[str], "Found | None"]


@dataclass(frozen=True)
class When:
    start: datetime
    end: datetime | None  # None when no length was said
    timed: bool  # False for a day with no time, such as "tomorrow"
    rest: str  # the words with the time and length taken out


_TIME_HINT = re.compile(r"\d|noon|midnight|morning|afternoon|evening|tonight|night")
_MEALS = frozenset({"dinner", "lunch", "breakfast", "brunch"})
_RELATIVE = re.compile(rf"\b(?:in|after) {AMOUNT}\b", re.I)
_LENGTH = re.compile(rf"\bfor (?:about )?{AMOUNT}\b", re.I)
_LENGTH_WORDS = re.compile(r"\bfor (?:an|one|1) hour\b|\bfor half an hour\b", re.I)
_BARE_AT = re.compile(r"\bat \d{1,2}(?::\d{2})?\b", re.I)


def _cut(text: str, span: tuple[int, int]) -> str:
    return " ".join(f"{text[: span[0]]} {text[span[1]:]}".split())


def _take_length(text: str) -> tuple[float, str]:
    """"for 2 hours" is a length, never a time."""
    if found := _LENGTH_WORDS.search(text):
        seconds = 1800.0 if "half" in found.group().casefold() else 3600.0
        return seconds, _cut(text, found.span())
    if (found := _LENGTH.search(text)) and (seconds := amount_seconds(found)):
        return float(seconds), _cut(text, found.span())
    return 0.0, text


def _find(text: str, find: FindTime) -> tuple[Found, str] | None:
    """The reader's answer and the text it was given, trying "today at 7" for a bare "at 7"."""
    if found := find(text):
        return found, text
    if bare := _BARE_AT.search(text):
        today = f"{text[: bare.start()]}today {text[bare.start():]}"
        if found := find(today):
            return found, today
    return None


def _skip_meal(text: str, span: tuple[int, int]) -> tuple[int, int]:
    """In "dinner today at 7" the reader takes "dinner" as part of the time; it is the name."""
    first = text[span[0] : span[1]].split(" ", 1)[0]
    if first.casefold() in _MEALS and span[1] - span[0] > len(first):
        return span[0] + len(first) + 1, span[1]
    return span


def read_when(text: str, find: FindTime, now: datetime) -> When | None:
    length, text = _take_length(text)
    if (relative := _RELATIVE.search(text)) and (seconds := amount_seconds(relative)):
        start = now + timedelta(seconds=seconds)
        end = start + timedelta(seconds=length) if length else None
        return When(start, end, True, _cut(text, relative.span()))
    answer = _find(text, find)
    if answer is None:
        return None
    found, text = answer
    span = _skip_meal(text, found.span)
    timed = bool(_TIME_HINT.search(text[span[0] : span[1]].casefold()))
    seconds = found.seconds or length
    end = found.start + timedelta(seconds=seconds) if seconds else None
    return When(found.start, end, timed, _cut(text, span))
