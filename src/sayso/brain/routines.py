"""Spoken requests to save or forget a routine (pure). Running one is the router's job."""

import re

_END_MARKS = " .!?,"
_THE_SETUP = r"(?:(?:this|these|my|the|current|open|all|everything)\s+)*(?:setup|workspace|layout|apps|windows|desktop)"
_SAVE = re.compile(
    rf"(?:please\s+)?(?:save|remember|store)\s+{_THE_SETUP}\s+as\s+(?:(?:my|the)\s+)?(?P<name>.+)"
)
_FORGET = re.compile(
    r"(?:please\s+)?(?:forget|delete|remove)\s+(?:(?:my|the)\s+)?(?P<name>.+?)\s+"
    r"(?:routine|setup|workspace)"
)


def _plain(text: str) -> str:
    return " ".join(text.split()).casefold().strip(_END_MARKS)


def parse_save(text: str) -> str | None:
    """The name in "save this setup as work setup". "save as report" is a file, not a setup."""
    found = _SAVE.fullmatch(_plain(text))
    return found["name"].strip(_END_MARKS) if found else None


def parse_forget(text: str) -> str | None:
    """The name in "forget the work setup routine"."""
    found = _FORGET.fullmatch(_plain(text))
    return found["name"] if found else None
