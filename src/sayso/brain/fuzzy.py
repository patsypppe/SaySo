"""Names that were nearly heard right (pure).

Only ever picks among names already known on this Mac. Callers never use it for
quitting, and a near miss that is close to two things is asked about.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import groupby

SUGGEST, ACCEPT, MARGIN, SOUND_ALIKE = 0.60, 0.80, 0.15, 0.92
MIN_CHARS, MAX_WORDS, MAX_CHOICES = 3, 3, 3
MIN_SOUND = 2
_SENTENCE = (" and ", " then ", " in ")
_NOT_A_NAME = frozenset({"a", "an", "new", "another", "this", "that"})
_NUMBER_WORDS = {
    word: str(number)
    for number, word in enumerate(
        ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"), start=1
    )
}
_SPELLINGS = (
    (r"ph", "f"), (r"ght", "t"), (r"gh", "g"), (r"ck", "k"), (r"wh", "w"), (r"sch", "sk"),
    (r"[sc]h", "X"), (r"th", "0"), (r"qu", "kw"), (r"dg", "j"), (r"^kn", "n"), (r"^wr", "r"),
    (r"c(?=[eiy])", "s"), (r"c", "k"), (r"g(?=[eiy])", "j"), (r"q", "k"), (r"x", "ks"),
    (r"z", "s"), (r"v", "f"), (r"d", "t"), (r"y", "i"),
)  # fmt: skip
_QUIET = re.compile(r"(?<=.)[aeiouhw]")


@dataclass(frozen=True)
class Candidate[T]:
    name: str
    score: float
    target: T


def compact(text: str) -> str:
    """Letters and digits only: "the One Password app" is "1password"."""
    words = [_NUMBER_WORDS.get(word, word) for word in text.casefold().split()]
    if len(words) > 1 and words[0] in ("the", "my"):
        words = words[1:]
    if len(words) > 1 and words[-1] in ("app", "folder"):
        words = words[:-1]
    return "".join(char for char in "".join(words) if char.isalnum())


def sound_key(text: str) -> str:
    """Roughly how it sounds, so "cloud" and "Claude" are alike."""
    key = compact(text)
    for spelling, sound in _SPELLINGS:
        key = re.sub(spelling, sound, key)
    return "".join(letter for letter, _ in groupby(_QUIET.sub("", key)))


def _distance(first: str, second: str) -> int:
    row = list(range(len(second) + 1))
    for i, a in enumerate(first, start=1):
        previous, row[0] = row[0], i
        for j, b in enumerate(second, start=1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (a != b))
    return row[-1]


def similarity(spoken: str, name: str) -> float:
    first, second = compact(spoken), compact(name)
    if not first or not second:
        return 0.0
    # Spelling alone is trusted only from the same first letter: "code" is not "Xcode".
    spelled = 0.0
    if first[0] == second[0]:
        spelled = 1 - _distance(first, second) / max(len(first), len(second))
    key = sound_key(spoken)
    alike = len(key) >= MIN_SOUND and key == sound_key(name)
    return max(spelled, SOUND_ALIKE if alike else 0.0)


def _is_a_name(spoken: str) -> bool:
    """Short enough to be a name, and not the start of a sentence such as "a new window"."""
    words = spoken.casefold().split()
    if not words or len(words) > MAX_WORDS or words[0] in _NOT_A_NAME:
        return False
    padded = f" {' '.join(words)} "
    return not any(joiner in padded for joiner in _SENTENCE) and len(compact(spoken)) >= MIN_CHARS


def rank[T](spoken: str, names: Sequence[tuple[str, T]]) -> tuple[Candidate[T], ...]:
    """The likeliest targets, best first, one per target."""
    if not _is_a_name(spoken):
        return ()
    scored = sorted(
        (Candidate(name, similarity(spoken, name), target) for name, target in names),
        key=lambda candidate: -candidate.score,
    )
    found: list[Candidate[T]] = []
    for candidate in scored:
        if candidate.score < SUGGEST or len(found) == MAX_CHOICES:
            break
        if all(other.target != candidate.target for other in found):
            found.append(candidate)
    return tuple(found)


def pick[T](ranked: Sequence[Candidate[T]]) -> Candidate[T] | None:
    """A clear winner, or None."""
    if not ranked or ranked[0].score < ACCEPT:
        return None
    if len(ranked) > 1 and ranked[0].score - ranked[1].score < MARGIN:
        return None
    return ranked[0]
