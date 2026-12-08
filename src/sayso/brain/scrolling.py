"""What a spoken scroll means: which way and how far. Pure words, no macOS.

Only a whole command made of known words counts. Anything that names a place ("down to the
pricing section", "in the sidebar") or does more than scroll is left to the assistant.
"""

import re
from dataclasses import dataclass

AMOUNTS = ("page", "little", "more", "edge")


@dataclass(frozen=True)
class Scroll:
    direction: str  # "up" or "down"
    amount: str  # one of AMOUNTS


_LEAD = re.compile(
    r"^(?:(?:no|nope|okay|ok|so|now|then|and|actually|just|can you|could you|would you|will you|"
    r"i meant|i mean|i said|i want you to|i want to|let's|lets|you can)\s+)+"
)
_HEAD = re.compile(
    r"^(?P<head>keep scrolling|scroll(?:ing)?|(?:go|jump|move|take me)(?: all the way)?|page)\b"
)
# Longest phrases first. Each is removed once found and adds its meaning.
_WORDS: tuple[tuple[re.Pattern[str], frozenset[str]], ...] = tuple(
    (re.compile(rf"\b(?:{pattern})\b"), frozenset(tags.split()))
    for pattern, tags in (
        (r"(?:to )?(?:the )?(?:very )?(?:bottom|end)(?: of the page)?", "edge down"),
        (r"(?:to )?(?:the )?(?:very )?(?:top|beginning|start)(?: of the page)?", "edge up"),
        (r"all the way", "edge"),
        (r"fully|completely|totally|entirely", "edge"),
        (r"a little bit|a tiny bit|a little|a bit|slightly|little|bit", "little"),
        (r"a lot more|a lot|much more|more|further", "more"),
        (r"downwards?|down", "down"),
        (r"back up|upwards?|up", "up"),
        (r"of the page|the page|this page|the window|the screen|again|please|now|just", ""),
    )
)


def parse_scroll(text: str) -> Scroll | None:
    words = " ".join(re.sub(r"[.,!?]", " ", text.casefold()).split())
    words = _LEAD.sub("", words)
    head = _HEAD.match(words)
    if head is None:
        return None
    rest = words[head.end():]
    tags = {"more"} if head["head"] == "keep scrolling" else set()
    for pattern, meaning in _WORDS:
        rest, count = pattern.subn(" ", rest)
        if count:
            tags |= meaning
    if rest.strip() or {"up", "down"} <= tags:
        return None
    kind = head["head"]
    if kind == "page":
        valid = bool(tags) and tags <= {"up", "down"}  # "page down", nothing else
    elif kind.startswith(("scroll", "keep")):
        valid = bool(tags)  # "scroll" alone says nothing
    else:
        valid = "edge" in tags  # "go to the bottom"; "go down" alone is not a scroll
    if not valid:
        return None
    amount = next((a for a in ("edge", "little", "more") if a in tags), "page")
    return Scroll("up" if "up" in tags else "down", amount)
