"""What a spoken scroll means: which way and how far. Pure words, no macOS.

Only a whole command made of known words counts. Anything that names a place ("down to the
pricing section", "in the sidebar") or does more than scroll is left to the assistant.
"""

import re
from dataclasses import dataclass

AMOUNTS = ("page", "little", "more", "edge")
PANES = ("sidebar", "left", "right", "main", "top", "bottom")


@dataclass(frozen=True)
class Scroll:
    direction: str  # "up" or "down"
    amount: str  # one of AMOUNTS
    pane: str = ""  # a named part of the window, such as "sidebar"; empty means under the pointer


_LEAD = re.compile(
    r"^(?:(?:no|nope|okay|ok|so|now|then|and|actually|just|can you|could you|would you|will you|"
    r"i meant|i mean|i said|i want you to|i want to|let's|lets|you can)\s+)+"
)
_HEAD = re.compile(
    r"^(?P<head>keep scrolling|scroll(?:ing)?|(?:go|jump|move|take me)(?: all the way)?|page)\b"
)
_IN = r"(?:(?:in|on|inside|of) )?(?:the )?"
# Longest phrases first. Each is removed once found and adds its meaning.
_WORDS: tuple[tuple[re.Pattern[str], frozenset[str]], ...] = tuple(
    (re.compile(rf"\b(?:{pattern})\b"), frozenset(tags.split()))
    for pattern, tags in (
        (_IN + r"(?:side ?bar|side (?:pane|panel))", "pane_sidebar"),
        (_IN + r"left (?:pane|panel|side|column|sidebar)", "pane_left"),
        (_IN + r"right (?:pane|panel|side|column|sidebar)", "pane_right"),
        (_IN + r"(?:main|centre|center|middle) (?:area|pane|panel|window|content|part|section)"
         r"|" + _IN + r"content(?: area| pane)?", "pane_main"),
        (_IN + r"(?:top|upper) (?:pane|panel|half|section)", "pane_top"),
        (_IN + r"(?:bottom|lower) (?:pane|panel|half|section)", "pane_bottom"),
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
    panes = [tag.removeprefix("pane_") for tag in tags if tag.startswith("pane_")]
    if rest.strip() or {"up", "down"} <= tags or len(panes) > 1:
        return None
    if panes and not tags & {"up", "down"}:
        return None  # "scroll the sidebar" does not say which way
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
    return Scroll("up" if "up" in tags else "down", amount, panes[0] if panes else "")
