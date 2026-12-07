"""The current thing: what the owner is working on, read from the front window (pure).

Only names are kept: never a path, and never what is written in the window.
"""

import re
from dataclasses import dataclass

from sayso.models import AppInfo, FrontDetails
from sayso.policy import is_editor
from sayso.safety import BROWSER_IDS, key_file_reason, sanitize_text
from sayso.storage.config import Folder

MAX_TITLE = 80
_FILE_NAME = re.compile(r"^[^\s/\\]+\.[A-Za-z0-9]{1,10}$")
_PLAIN_FILES = frozenset({"makefile", "dockerfile", "license", "readme"})
_REMOTE = re.compile(r"\s*\[[^\]]*\]\s*$")
_SEPARATORS = (" — ", " - ")


@dataclass(frozen=True)
class Thing:
    app: str = ""  # "Visual Studio Code"
    kind: str = "other"  # "editor", "browser", "finder" or "other": also a log code
    title: str = ""  # the window title, short
    file: str = ""  # "keys.py": a name only, never a path
    project: str = ""  # "SaySo"
    site: str = ""  # browsers: the host only
    folder: str = ""  # the saved folder that holds the open document, by name
    secret: bool = False  # the window shows a key file: nothing more is read from it


def _looks_like_file(text: str) -> bool:
    return bool(_FILE_NAME.match(text)) or text.casefold() in _PLAIN_FILES


def _editor_parts(title: str) -> tuple[str, str]:
    """(file, project) from "● keys.py — SaySo [SSH: box]"."""
    text = _REMOTE.sub("", title.removeprefix("● ").removeprefix("•").strip())
    for separator in _SEPARATORS:
        if separator in text:
            first, *rest = (part.strip() for part in text.split(separator))
            file = first if _looks_like_file(first) else ""
            project = rest[0] if file else first if not rest else rest[0]
            if not file and rest:
                project = rest[0]
            return file, project
    return (text, "") if _looks_like_file(text) else ("", text)


def _kind(app: AppInfo) -> str:
    if is_editor(app):
        return "editor"
    if app.bundle_id in BROWSER_IDS:
        return "browser"
    return "finder" if app.bundle_id == "com.apple.finder" else "other"


def thing_from(
    app: AppInfo | None, details: FrontDetails | None, folders: tuple[Folder, ...]
) -> Thing:
    if app is None or details is None:
        return Thing()
    kind = _kind(app)
    title = sanitize_text(details.title)[:MAX_TITLE]
    file = project = folder = ""
    if kind == "editor":
        file, project = _editor_parts(title)
    if details.document:
        name = details.document.rsplit("/", 1)[-1]
        file = file or name
        folder = next(
            (f.name for f in folders if details.document.startswith(f.path.rstrip("/") + "/")), ""
        )
    head = re.split(r" [—-] ", title.removeprefix("● ").strip(), maxsplit=1)[0]
    secret = bool(key_file_reason(file) or key_file_reason(head))
    return Thing(app.name, kind, title, file, project, "", folder, secret)


def thing_line(thing: Thing) -> str:
    """For the assistant's memory of the command."""
    if not thing.app:
        return ""
    parts = [part for part in (thing.file, thing.project or thing.folder) if part]
    return f"{thing.app} ({', '.join(parts)})" if parts else thing.app
