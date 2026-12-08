"""Which text box the words go in when the cursor is in none. Pure.

A chat app's window can have a message box and a search box, and the cursor is often on a
button. The box is picked from what each box says it is for and from its size. When that
does not settle it, the caller may ask the model, and otherwise asks the owner to click.
"""

import re
from collections.abc import Sequence

from sayso.models import FocusedField
from sayso.safety import sanitize_text

CLEAR_LEAD = 2.0  # the biggest box wins outright when it is at least twice the next one
MAX_FOR_MODEL = 8  # more boxes than this and even the model would be guessing
MAX_LABEL = 80
_MESSAGE = re.compile(
    r"\b(?:message|messages|prompt|reply|ask|write|chat|compose|comment|question|talk|send|note|body)\b"
)
_SEARCH = re.compile(r"\b(?:search|find|filter|url|address|go to|jump to|look up)\b")


def _words(box: FocusedField) -> str:
    return f"{box.label} {box.placeholder}".casefold()


def for_messages(box: FocusedField) -> bool:
    """The box says it is for writing a message, a prompt or a reply, not for a search."""
    words = _words(box)
    return bool(_MESSAGE.search(words)) and not _SEARCH.search(words)


def pick_box(boxes: Sequence[FocusedField]) -> int | None:
    """The index of the box meant, or None when the boxes alone do not settle it."""
    if len(boxes) <= 1:
        return 0 if boxes else None
    messages = [index for index, box in enumerate(boxes) if for_messages(box)]
    if len(messages) == 1:
        return messages[0]
    pool = messages or [index for index, box in enumerate(boxes) if not _SEARCH.search(_words(box))]
    if len(pool) == 1:
        return pool[0]
    if not pool:
        return None
    ranked = sorted(pool, key=lambda index: boxes[index].area, reverse=True)
    biggest, next_one = boxes[ranked[0]].area, boxes[ranked[1]].area
    return ranked[0] if biggest > 0 and biggest >= CLEAR_LEAD * next_one else None


def describe_box(box: FocusedField) -> str:
    """One line about a box for the model: its name, hint and size. Never what is in it."""
    label = sanitize_text(box.label)[:MAX_LABEL] or "no name"
    hint = sanitize_text(box.placeholder)[:MAX_LABEL]
    shown = f"“{label}”" + (f", hint “{hint}”" if hint else "")
    return f"{shown}, {box.role.removeprefix('AX')}, about {round(box.area):,} square points"
