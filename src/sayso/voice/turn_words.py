"""What the words so far suggest about whether the sentence is over. Pure.

These rules overrule Smart Turn: on its own it called "open the" finished.
"""

import re
from enum import StrEnum

from sayso.brain.router import RouteContext, command_kind


class WordsKind(StrEnum):
    FIXED = "fixed"  # a whole fixed command with nothing to add
    STRICT = "strict"  # quitting: never run sooner
    UNFINISHED = "unfinished"
    COMPOSING = "composing"  # the owner is making up text
    OTHER = "other"


# A sentence ending in one of these has more to come.
HANGING_WORDS = frozenset(
    "and or but then so to the a an of for with in on at into onto from by about like as than "
    "because if when my your our their his her its is are was be".split()
)
FILLERS = frozenset("um uh er erm hmm".split())
# A sentence ending in one of these is waiting for the words it introduces.
OPEN_ENDS = frozenset("type write compose draft dictate saying say says just subject body".split())
COMPOSING_STARTS = (
    "type", "write", "ask", "tell", "message", "text", "email", "reply", "search", "google",
    "look up", "note down", "dictate",
)  # fmt: skip
_OPENER_ALONE = re.compile(
    r"(?:type|write|search(?: google)?(?: for)?|google|look up|reply(?: to)?)"
    r"|(?:ask|tell|message|text|email) \S+"
)
_COMPOSING = re.compile(rf"(?:{'|'.join(COMPOSING_STARTS)})\b|send \S+ \S+")
_MARKS = re.compile(r"[^\w\s']")


def classify(words: str, context: RouteContext) -> WordsKind:
    kind = command_kind(words, context)
    if kind == "fixed":
        return WordsKind.FIXED  # checked first: an app's name may end in "the"
    if kind == "quit":
        return WordsKind.STRICT
    plain = " ".join(_MARKS.sub(" ", words.casefold()).split()).removeprefix("please ")
    last = plain.rsplit(" ", 1)[-1]
    if not plain or last in HANGING_WORDS | OPEN_ENDS | FILLERS or _OPENER_ALONE.fullmatch(plain):
        return WordsKind.UNFINISHED
    if kind == "literal" or _COMPOSING.match(plain):
        return WordsKind.COMPOSING
    return WordsKind.OTHER
