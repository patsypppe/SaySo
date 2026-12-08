"""How one message is laid out on the overlay card (pure: no macOS imports).

The rest of SaySo speaks in plain sentences. Here they are split so the card reads at a glance:
a short title, a quieter detail line, a numbered list for choices and a small corner note for
the token count.
"""

import re
from dataclasses import dataclass

LONG_TITLE = 64  # characters; a longer single line is split after its first sentence
_TOKENS = re.compile(r"\s*\((?P<count>\d[\d,]*) tokens?\)\s*$")
_HEARD = re.compile(r'\s*\(heard "(?P<words>[^"]*)"\)')
_REFUSED = re.compile(r'"(?P<words>[^"\n]{1,300})": (?P<reason>.+)', re.S)  # '"open x": Not found.'
_CHOICE = re.compile(r"(?P<number>\d{1,2})\. (?P<label>.+)")
_SENTENCE_END = re.compile(r"(?<=[.!?])[”\"]?\s+(?=[A-Z“\"])")


@dataclass(frozen=True)
class Card:
    title: str
    detail: str = ""
    meta: str = ""
    choices: tuple[str, ...] = ()


def _split_long(title: str) -> tuple[str, str]:
    if len(title) <= LONG_TITLE:
        return title, ""
    found = _SENTENCE_END.search(title)
    if found is None or found.start() < 8:
        return title, ""
    return title[: found.start()].rstrip(), title[found.end():].strip()


def card(text: str) -> Card:
    meta = ""
    if found := _TOKENS.search(text):
        meta = f"{found['count']} tokens"
        text = text[: found.start()]
    heard = ""
    if found := _HEARD.search(text):
        heard = f"Heard “{found['words']}”"
        text = text[: found.start()] + text[found.end():]
    if found := _REFUSED.fullmatch(text.strip()):
        text = found["reason"]
        heard = heard or f"You said “{found['words']}”"
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    title = lines[0] if lines else ""
    choices = tuple(m["label"] for line in lines[1:] if (m := _CHOICE.fullmatch(line)))
    rest = [line for line in lines[1:] if not _CHOICE.fullmatch(line)]
    if not rest and not choices:
        title, more = _split_long(title)
        rest = [more] if more else []
    detail = " ".join([*rest, heard]).strip()
    return Card(title, detail, meta, choices)
