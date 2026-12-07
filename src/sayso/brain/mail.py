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
    r"(?:email|e-mail|mail)\s+(?:to|for)\s+(?P<rest>.+)$",
    _FLAGS,
)
_SUBJECT = re.compile(r"\b(?:with\s+)?(?:the\s+)?subject\b[\s:,]*(?:(?:is|as|of)\b[\s:,]*)?", re.I)
_BODY = re.compile(
    r"\b(?:and\s+)?(?:with\s+)?(?:the\s+)?(?:body|message|saying|that\s+says|it\s+says)\b"
    r"[\s:,]*(?:(?:is|says)\b[\s:,]*)?",
    re.I,
)
_FILL = re.compile(
    r"^\s*(?:(?:ok|okay|now|and|then|please)\s+)*(?:(?:set|put|fill\s+in)\s+)?(?:the\s+)?"
    r"(?P<field>subject|message\s+body|body|cc|bcc)(?:\s+(?:line|field))?\b[\s:,]*"
    r"(?:(?:is|to|as)\b[\s:,]*)?(?P<text>.+?)\s*$",
    _FLAGS,
)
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


def find_draft(text: str) -> Draft | None:
    """A recipient that is really an address is required: anything less goes to the assistant."""
    start = _START.match(text)
    if start is None:
        return None
    rest = start["rest"]
    marks: list[tuple[int, int, str]] = []
    for name, pattern in (("subject", _SUBJECT), ("body", _BODY)):
        if found := pattern.search(rest):
            marks.append((found.start(), found.end(), name))
    marks.sort()
    address = spoken_address(_clean(rest[: marks[0][0]] if marks else rest))
    if address is None:
        return None
    said = {"subject": "", "body": ""}
    for index, (_, end, name) in enumerate(marks):
        stop = marks[index + 1][0] if index + 1 < len(marks) else len(rest)
        said[name] = _clean(rest[end:stop])
    return Draft(address, said["subject"], said["body"])


def find_fill(text: str) -> Fill | None:
    found = _FILL.match(text)
    if found is None:
        return None
    field = "body" if found["field"].casefold().endswith("body") else found["field"].casefold()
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
