"""A question with numbered choices, and the answer to it (pure).

SaySo asks only to choose between readings, never "are you sure?". A question is
good for one answer within a minute; any other words simply run as a command.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from sayso.brain.fuzzy import compact, pick, rank
from sayso.clock import Clock
from sayso.models import Choice

QUESTION_TTL_S = 60.0
OTHER_TTL_S = 120.0
ASK_HINT = "Say a number, or “cancel”."
CANCEL: Literal["cancel"] = "cancel"
_NUMBERS = {
    word: index
    for words in (("one", "two", "three"), ("1", "2", "3"), ("first", "second", "third"),
                  ("1st", "2nd", "3rd"))
    for index, word in enumerate(words)
}  # fmt: skip
_NUMBERED = re.compile(
    rf"(?:(?:the|number|option) )?(?P<number>{'|'.join(_NUMBERS)})(?: one)?"
)
_CANCELLING = frozenset({"none", "neither", "never mind", "nevermind", "cancel", "no"})


@dataclass(frozen=True)
class PendingQuestion:
    asked_at: float
    heard: str  # what the owner had said
    choices: tuple[Choice, ...]


class Questions:
    """Holds at most one open question. Used on the action thread only."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._open: PendingQuestion | None = None
        self._picked: tuple[PendingQuestion, int, float] | None = None

    def picked(self, pending: PendingQuestion, index: int) -> None:
        """The owner chose `index`; "the other one" may follow."""
        self._picked = (pending, index, self._clock.monotonic())

    def other(self) -> tuple[PendingQuestion, int] | None:
        """The choice not taken, when there were exactly two and the pick was recent."""
        taken, self._picked = self._picked, None
        if taken is None:
            return None
        pending, index, at = taken
        if len(pending.choices) != 2 or self._clock.monotonic() - at > OTHER_TTL_S:
            return None
        return pending, 1 - index

    def ask(self, heard: str, choices: Sequence[Choice]) -> None:
        self._open = PendingQuestion(self._clock.monotonic(), heard, tuple(choices))

    def take(self) -> PendingQuestion | None:
        """The open question, which is then closed. None if it is too old."""
        open_question, self._open = self._open, None
        if open_question is None:
            return None
        age = self._clock.monotonic() - open_question.asked_at
        return None if age > QUESTION_TTL_S else open_question


def _name(label: str) -> str:
    return label.split(" (")[0].removesuffix(" folder")


def parse_answer(text: str, choices: Sequence[Choice]) -> int | Literal["cancel"] | None:
    """Which choice, CANCEL, or None when the words are something else."""
    words = " ".join(text.casefold().split()).strip(" .!?,")
    words = words.removesuffix(" please").removeprefix("please ")
    if words in _CANCELLING:
        return CANCEL
    if found := _NUMBERED.fullmatch(words):
        index = _NUMBERS[found["number"]]
        return index if index < len(choices) else None
    names = [(_name(choice.label), index) for index, choice in enumerate(choices)]
    exact = [index for name, index in names if compact(name) == compact(words)]
    if len(exact) == 1:
        return exact[0]
    best = pick(rank(words, names))
    return None if best is None else best.target


def question_text(choices: Sequence[Choice], lead: str = "Which one?") -> str:
    """One line each, so the overlay can show them as a list."""
    numbered = "\n".join(f"{number}. {c.label}" for number, c in enumerate(choices, start=1))
    return f"{lead}\n{numbered}\n{ASK_HINT}"
