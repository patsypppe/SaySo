"""Spoken mail (pure: no macOS imports).

"email sam at example dot com subject lunch body see you at one" becomes a Gmail draft opened
from a link, never sent. "subject ..." and "body ..." fill that field of the open draft. Nothing
here sends anything.
"""

import re
from dataclasses import dataclass
from urllib.parse import quote

COMPOSE_URL = "https://mail.google.com/mail/?view=cm&fs=1"
MAIL_HOST = "mail.google.com"
MAX_SUBJECT = 200
MAX_BODY = 1_000
FIELD_NAMES = ("subject", "body", "cc", "bcc")

_ADDRESS = re.compile(r"[a-z0-9._%+-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+")
_FLAGS = re.IGNORECASE | re.DOTALL
_START = re.compile(
    r"^\s*(?:(?:ok|okay|please|now|so|and|can you|could you)\s+)*"
    r"(?:(?:send|write|compose|draft|create|start)\s+)?(?:(?:an?|new|a new)\s+)?"
    r"(?:email|e-mail|mail)\s+(?:(?:to|for)\s+)?(?P<rest>.+)$",
    _FLAGS,
)
_SUBJECT = re.compile(r"\b(?:with\s+)?(?:the\s+)?subject\b[\s:,]*(?:(?:is|as|of)\b[\s:,]*)?", re.I)
_BODY = re.compile(
    r"\b(?:and\s+)?(?:with\s+)?(?:the\s+)?"
    r"(?:message\s+body|body|saying|that\s+says|it\s+says|(?:message|content|text)\s+(?:is|says|should\s+say))\b"
    r"[\s:,]*(?:(?:is|says)\b[\s:,]*)?",
    re.I,
)
_LEAD_IN = (
    r"^\s*(?:(?:ok|okay|now|and|then|please|no|nope|actually|sorry)[\s,]+)*"
    r"(?:(?:set|put|fill\s+in|change|update|let|make)\s+)?(?:the\s+)?"
)
_CONNECTOR = r"(?:(?:be|say|says|should\s+say|should\s+be|is|to|as)\b[\s:,]*)"
_FILL = re.compile(  # "subject ...", "body ...": the field word alone is enough
    rf"{_LEAD_IN}(?P<field>subject|message\s+body|body|cc|bcc)(?:\s+(?:line|field))?\b[\s:,]*"
    rf"{_CONNECTOR}*(?P<text>.+?)\s*$",
    _FLAGS,
)
_FILL_BODY = re.compile(  # "the content is ...": a plain word like "message" needs "is" or "to"
    rf"{_LEAD_IN}(?P<field>content|message|text)\b[\s:,]*{_CONNECTOR}+(?P<text>.+?)\s*$",
    _FLAGS,
)
_DIGITS = dict(zip("zero one two three four five six seven eight nine".split(), "0123456789", strict=True))
_SYMBOLS = {"dot": ".", "underscore": "_", "dash": "-", "hyphen": "-", "plus": "+"}
_LABEL = re.compile(r"[a-z0-9-]+")
MAX_LOCAL_WORDS = 8
_CUT = " ,;:"


@dataclass(frozen=True)
class Draft:
    to: str
    subject: str = ""
    body: str = ""


@dataclass(frozen=True)
class Fill:
    field: str  # subject, body, cc or bcc
    text: str  # as heard


def is_address(text: str) -> bool:
    return _ADDRESS.fullmatch(text.casefold()) is not None


def spoken_address(said: str) -> str | None:
    """"pranav at gmail dot com" or "pranav@gmail.com" as an address; None if it is not one."""
    text = said.strip().rstrip(".,;!?").casefold()
    if "@" not in text:
        text = re.sub(r"\s+dot\s+", ".", f" {text} ").strip()
        parts = re.split(r"\s+at\s+", text)
        if len(parts) < 2:
            return None
        text = f"{''.join(parts[:-1])}@{parts[-1]}"
    text = "".join(text.split())
    return text if is_address(text) else None


def _clean(text: str) -> str:
    return " ".join(text.split()).strip(_CUT)


def _local_part(words: list[str]) -> str | None:
    if not words or len(words) > MAX_LOCAL_WORDS:
        return None
    local = "".join(_SYMBOLS.get(w, _DIGITS.get(w, w)) for w in (w.casefold() for w in words))
    return local if re.fullmatch(r"[a-z0-9._%+-]+", local) else None


def _domain(words: list[str], start: int) -> tuple[str, int] | None:
    """The domain after "at": labels joined by "dot", ending where the next word is not "dot"."""
    labels: list[str] = []
    index = start
    while index < len(words) and words[index].casefold() == "at":
        index += 1  # a doubled "at" is one
    while index < len(words):
        label = words[index].casefold().strip(".,;!?")
        if not label or not all(_LABEL.fullmatch(part) for part in label.split(".")):
            break
        labels.extend(label.split("."))
        index += 1
        if index + 1 < len(words) and words[index].casefold() == "dot":
            index += 1
            continue
        break
    if len(labels) < 2 or not re.fullmatch(r"[a-z]{2,24}", labels[-1]):
        return None
    return ".".join(labels), index


def take_address(text: str) -> tuple[str, str] | None:
    """The address at the start of `text`, and what follows it. None if it does not start with one."""
    words = text.split()
    for index, word in enumerate(words[:MAX_LOCAL_WORDS + 1]):
        cleaned = word.strip(".,;!?").casefold()
        if "@" in cleaned:
            local = _local_part(words[:index]) if cleaned.startswith("@") else ""
            joined = f"{local}{cleaned}" if cleaned.startswith("@") and local else cleaned
            return (joined, " ".join(words[index + 1:])) if is_address(joined) else None
        if cleaned == "at" and index:
            local, domain = _local_part(words[:index]), _domain(words, index + 1)
            if local is None or domain is None:
                return None
            address = f"{local}@{domain[0]}"
            return (address, " ".join(words[domain[1]:])) if is_address(address) else None
    return None


def find_draft(text: str) -> Draft | None:
    """A recipient that is really an address is required: anything less goes to the assistant."""
    start = _START.match(text)
    if start is None:
        return None
    taken = take_address(start["rest"])
    if taken is None:
        return None
    address, rest = taken
    if re.match(r"about\b", rest, re.IGNORECASE):
        rest = f"subject {rest[5:]}"  # "about lunch" names the subject
    marks: list[tuple[int, int, str]] = []
    for name, pattern in (("subject", _SUBJECT), ("body", _BODY)):
        if found := pattern.search(rest):
            marks.append((found.start(), found.end(), name))
    marks.sort()
    said = {"subject": "", "body": ""}
    for index, (_, end, name) in enumerate(marks):
        stop = marks[index + 1][0] if index + 1 < len(marks) else len(rest)
        said[name] = _clean(rest[end:stop])
    return Draft(address, said["subject"], said["body"])


def find_fill(text: str) -> Fill | None:
    found = _FILL.match(text) or _FILL_BODY.match(text)
    if found is None:
        return None
    name = found["field"].casefold()
    field = "body" if name in ("content", "message", "text") or name.endswith("body") else name
    return Fill(field, _clean(found["text"]))


def _one_line(text: str, limit: int) -> str:
    return " ".join(text.split())[:limit]


def compose_url(draft: Draft) -> str:
    """A Gmail draft with the fields filled in. The address must have been checked already."""
    parts = [f"to={quote(draft.to, safe='')}"]
    if draft.subject:
        parts.append(f"su={quote(_one_line(draft.subject, MAX_SUBJECT), safe='')}")
    if draft.body:
        parts.append(f"body={quote(_one_line(draft.body, MAX_BODY), safe='')}")
    return f"{COMPOSE_URL}&{'&'.join(parts)}"
