"""The words for working with files and folders (pure).

"make a new folder called test in personal projects", "rename test to demo", "move notes dot md
to archive", "move old draft to the trash", "what's in projects", "undo the last file change".
Only the words are read here; which file or folder they mean is found later, inside the
owner's saved folders only.
"""

import re
from dataclasses import dataclass
from typing import Literal

from sayso.brain.files import SPOKEN_EXTENSIONS
from sayso.safety import key_file_reason, sanitize_text

Kind = Literal[
    "make_folder", "make_file", "rename", "move", "duplicate", "trash", "reveal", "list",
    "copy_path", "undo",
]
MAX_NAME = 100
PRONOUNS = frozenset({"it", "that", "this", "this folder", "that folder", "this file", "that file"})
# Words that mean the screen, not a file: "move the cursor to the end", "delete the last word".
_NOT_FILES = frozenset(
    "window windows cursor line lines tab tabs mouse pointer selection text word words sentence "
    "paragraph page screen desktop space song track music typed wrote volume".split()
)


@dataclass(frozen=True)
class FileAsk:
    kind: Kind
    name: str = ""  # the item named, or the name for a new one
    place: str = ""  # the folder it goes in, or the folder to list
    new_name: str = ""  # for a rename


_POLITE = re.compile(r"^(?:(?:please|hey|can you|could you|would you|will you)[ ,]+)+", re.I)
_THE = r"(?:the |my )?"
_NEW = r"(?:make|create|add) (?:me )?(?:a |an )?(?:new |empty )?"
_CALLED = r"(?:called|named)"
_IN = r"(?:in|inside|on|under|into)"
_PATTERNS: tuple[tuple[Kind, re.Pattern[str]], ...] = tuple(
    (kind, re.compile(pattern, re.I))
    for kind, pattern in (
        ("make", rf"{_NEW}(?P<what>folder|directory|file) {_CALLED} (?P<name>.+) {_IN} {_THE}(?P<place>.+)"),
        ("make", rf"{_NEW}(?P<what>folder|directory|file) {_IN} {_THE}(?P<place>.+?) {_CALLED} (?P<name>.+)"),
        ("make", rf"{_NEW}(?P<what>folder|directory|file) {_CALLED} (?P<name>.+)"),
        ("undo", r"undo (?:the |my )?(?:last )?(?:file|folder) (?:change|move|rename)"),
        ("trash", rf"(?:move|put|send|throw) {_THE}(?P<name>.+) (?:to|in|into) the (?:trash|bin|rubbish bin|recycle bin)"),
        ("trash", rf"(?:trash|bin) {_THE}(?P<name>.+)"),
        ("delete", rf"delete {_THE}(?P<name>.+)"),
        ("rename", rf"rename {_THE}(?P<name>.+) (?:to|as) (?P<new>.+)"),
        ("move", rf"move {_THE}(?P<name>.+) (?:to|into) {_THE}(?P<place>.+)"),
        ("duplicate", rf"(?:duplicate|make a copy of) {_THE}(?P<name>.+)"),
        ("list", rf"(?:what(?:'s| is) in(?:side)?|list|show me what(?:'s| is) in) {_THE}(?P<place>.+)"),
        ("reveal", rf"where(?:'s| is) {_THE}(?P<name>.+)"),
        ("reveal", rf"(?:show|reveal|find) (?:me )?{_THE}(?P<name>.+) in (?:the )?finder"),
        ("copy_path", rf"copy {_THE}(?:path|location) (?:of|to|for) {_THE}(?P<name>.+)"),
    )
)


def _clean(text: str) -> str:
    text = " ".join(text.split()).strip(" .!?,")
    text = _POLITE.sub("", text)
    return re.sub(r"[ ,]+please$", "", text, flags=re.I)


def _place(text: str) -> str:
    return re.sub(r" folder$", "", text.strip(" “”\"'"), flags=re.I).strip()


def _item(text: str) -> str:
    return text.strip(" “”\"'")


def _looks_like_a_file(name: str) -> bool:
    words = name.casefold().split()
    return "." in name or "dot" in words or "file" in words or "folder" in words or (
        len(words) > 1 and words[-1] in SPOKEN_EXTENSIONS
    )


def _about_the_screen(name: str) -> bool:
    return not _looks_like_a_file(name) and bool(_NOT_FILES & set(name.casefold().split()))


def _ask(kind: str, found: re.Match[str]) -> FileAsk | None:
    groups = found.groupdict()
    name = _item(groups.get("name") or "")
    place = _place(groups.get("place") or "")
    if kind == "make":
        what = found["what"].casefold()
        return FileAsk("make_file" if what == "file" else "make_folder", name, place)
    if kind == "undo":
        return FileAsk("undo")
    if kind == "list":
        return None if _about_the_screen(place) or place.casefold() in PRONOUNS else FileAsk("list", place=place)
    if _about_the_screen(name):
        return None
    if kind == "delete":
        # "delete that" right after typing must never reach a file: only a name counts here.
        return None if name.casefold() in PRONOUNS else FileAsk("trash", name)
    if kind == "rename":
        return FileAsk("rename", name, new_name=_item(found["new"]))
    if kind == "move":
        return None if _about_the_screen(place) else FileAsk("move", name, place)
    return FileAsk(kind, name)  # type: ignore[arg-type]


# In a code editor's project only: "make a folder utils", "create a file helpers dot py in src".
_LOOSE_MAKE = re.compile(
    rf"{_NEW}(?P<what>folder|directory|file) "
    r"(?!(?:called|named|in|inside|on|under|into|for|with|here|now|there|that|this|it)\b)"
    rf"(?P<name>.+?)(?: {_IN} {_THE}(?P<place>.+))?",
    re.I,
)


def parse_file_words(text: str, *, in_project: bool = False) -> FileAsk | None:
    """`text` as heard, with its capitals, so new names keep them. None for other words.

    `in_project`: a code editor's project is in front, so a new name needs no "called"."""
    command = _clean(text)
    for kind, pattern in _PATTERNS:
        if found := pattern.fullmatch(command):
            return _ask(kind, found)
    if in_project and (found := _LOOSE_MAKE.fullmatch(command)):
        return _ask("make", found)
    return None


def valid_name(name: str) -> str | None:
    """Why a new name cannot be used, or None when it is fine."""
    name = name.strip()
    if not name:
        return "Say a name for it."
    if len(name) > MAX_NAME:
        return "That name is too long."
    if "/" in name or ":" in name:
        return "A name can't contain / or :."
    if name.startswith("."):
        return "SaySo does not make hidden files or folders."
    if sanitize_text(name) != name:
        return "That name has characters SaySo can't use."
    if key_file_reason(name):
        return "SaySo does not touch files that hold keys or passwords."
    return None


def new_file_name(spoken: str) -> str:
    """"notes dot md" -> "notes.md"; a name with no kind becomes a text file."""
    text = " ".join(re.sub(r" dot ", ".", f" {spoken} ", flags=re.I).split())
    words = text.split()
    if "." not in text and len(words) > 1 and words[-1].casefold() in SPOKEN_EXTENSIONS:
        return f"{' '.join(words[:-1])}.{SPOKEN_EXTENSIONS[words[-1].casefold()]}"
    return text if "." in text.strip(".") else f"{text}.txt"
