"""The project open in a code editor, worked out from its front window. Pure.

VS Code shows the project's folder by name in the window title ("clarify.py — SaySo") and
gives the open file's path, so the project is the nearest folder above that file whose name
the title shows. Nothing is guessed: with no file open, or a title that names no such folder
(a workspace, a "Welcome" page), there is no project.
"""

import os
import re

_PARTS = re.compile(r"\s+[—–-]\s+")
_MARKS = "●• "


def project_root(document: str, title: str) -> str:
    """The project folder's path, or "" when the window does not show one."""
    if not document or not os.path.isabs(document) or not title:
        return ""
    names = {part.strip().strip(_MARKS) for part in _PARTS.split(title)}
    names.discard(os.path.basename(document))  # the file's own name
    names.discard("")
    above: list[str] = []
    folder = os.path.dirname(os.path.normpath(document))
    while folder != os.path.dirname(folder):
        above.append(folder)
        folder = os.path.dirname(folder)
    # The outermost folder with exactly the title's name: "SaySo" holds the package "sayso",
    # and a package named like its project ("app/app") sits inside the project.
    exact = [folder for folder in above if os.path.basename(folder) in names]
    if exact:
        return exact[-1]
    folded = {name.casefold() for name in names}
    loose = [folder for folder in above if os.path.basename(folder).casefold() in folded]
    return loose[-1] if loose else ""


def within(path: str, root: str) -> bool:
    """`path` is `root` or inside it, by name: links are checked again when anything changes."""
    try:
        return os.path.commonpath([os.path.normpath(path), os.path.normpath(root)]) == os.path.normpath(root)
    except ValueError:
        return False
