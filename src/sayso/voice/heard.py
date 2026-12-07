"""What speech recognition gave for one command.

`text` is the transcript. The rest are clues for when it may be wrong: other
hearings of the whole sentence, how sure Apple was, and where the speaker paused.
`marked` is only for deciding what was meant; it is never typed.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

UNSURE_BELOW, PAUSE_AS_COMMA_S = 0.5, 0.35
MAX_ALTERNATIVES, MAX_UNSURE, MAX_INSTEAD = 2, 5, 2


@dataclass(frozen=True)
class Segment:
    """One word with its timing. A confidence of 0 means Apple gave none."""

    word: str
    start: float
    duration: float
    confidence: float = 0.0
    instead: tuple[str, ...] = ()


@dataclass(frozen=True)
class Stretch:
    """The speech between two of Apple's own breaks. `others` are other whole hearings of it."""

    text: str
    segments: tuple[Segment, ...] = ()
    others: tuple[str, ...] = ()


@dataclass(frozen=True)
class Unsure:
    word: str
    confidence: float
    instead: tuple[str, ...] = ()


@dataclass(frozen=True)
class Heard:
    text: str
    alternatives: tuple[str, ...] = ()
    confidence: float | None = None  # the least sure word; None if Apple gave none
    unsure: tuple[Unsure, ...] = ()
    marked: str | None = None  # the text with ", " where the speaker paused
    tuned: bool = False  # the experimental custom model was used for this hearing

    def clues(self) -> dict[str, object]:
        """For the owner's test records: only what is known."""
        found: dict[str, object] = {}
        if self.alternatives:
            found["alternatives"] = list(self.alternatives)
        if self.confidence is not None:
            found["confidence"] = round(self.confidence, 2)
        if self.unsure:
            found["unsure"] = [item.word for item in self.unsure]
        if self.marked is not None:
            found["marked"] = self.marked
        return found


def _letters(text: str) -> str:
    return "".join(text.split())


def _mark_pauses(stretch: Stretch) -> str:
    """Commas after words followed by a gap, if the timed words really are this text."""
    text, segments = stretch.text, stretch.segments
    spoken = "".join(_letters(segment.word) for segment in segments)
    if spoken.casefold() != _letters(text).casefold():
        return text
    parts: list[str] = []
    done = position = 0
    for current, following in pairwise(segments):
        needed = len(_letters(current.word))
        while needed and position < len(text):
            needed -= not text[position].isspace()
            position += 1
        if following.start - (current.start + current.duration) >= PAUSE_AS_COMMA_S:
            parts.append(text[done:position] + ",")
            done = position
    return "".join((*parts, text[done:]))


def marked_text(stretches: Sequence[Stretch]) -> str | None:
    """None when no pause is known."""
    spoken = [stretch for stretch in stretches if stretch.text]
    marked = ", ".join(_mark_pauses(stretch) for stretch in spoken)
    return None if marked == " ".join(stretch.text for stretch in spoken) else marked


def _alternatives(text: str, stretches: Sequence[Stretch]) -> tuple[str, ...]:
    """Other hearings of the last stretch, after what came before it."""
    if not stretches:
        return ()
    *earlier, last = stretches
    before = " ".join(stretch.text for stretch in earlier)
    seen = {text.casefold()}
    found: list[str] = []
    for other in last.others:
        sentence = " ".join(part for part in (before, other) if part).strip()
        if sentence and sentence.casefold() not in seen:
            seen.add(sentence.casefold())
            found.append(sentence)
    return tuple(found[:MAX_ALTERNATIVES])


def heard_from(text: str, stretches: Sequence[Stretch]) -> Heard:
    spoken = [stretch for stretch in stretches if stretch.text]
    rated = [s for stretch in spoken for s in stretch.segments if s.confidence > 0]
    return Heard(
        text,
        alternatives=_alternatives(text, spoken),
        confidence=min((s.confidence for s in rated), default=None),
        unsure=tuple(
            Unsure(s.word, s.confidence, s.instead[:MAX_INSTEAD])
            for s in rated
            if s.confidence < UNSURE_BELOW
        )[:MAX_UNSURE],
        marked=marked_text(spoken),
    )
