"""Short follow-ups that need no model: send it, undo, go back, never mind (pure)."""

import re

from sayso.brain.memory import Turn
from sayso.models import ActionName, AppInfo
from sayso.safety import BROWSER_IDS

_SEND = re.compile(r"(?:send|submit)(?: it| that| this)?|(?:press|hit) (?:enter|return)")
_UNDO = re.compile(r"undo(?: that| it| this)?")
_REDO = re.compile(r"redo(?: that| it| this)?")
_BACK = re.compile(r"(?:go )?back")
_FORWARD = re.compile(r"(?:go )?forward")
_SAVE = re.compile(r"save(?: it| that| this)?")
_NOTHING = (
    r"(?:never ?mind|cancel(?: (?:that|this|it))?|forget (?:it|that)|scratch that|"
    r"stop(?: (?:that|it))?|no don'?t)"
)
_NOTHING_ALONE = re.compile(rf"{_NOTHING}")
_NOTHING_AT_END = re.compile(rf"(?:^|\s){_NOTHING}$")
_OTHER = re.compile(r"(?:no )?(?:the )?other one")
_MARKS = re.compile(r"[^\w\s']")


def _plain(text: str) -> str:
    return " ".join(_MARKS.sub(" ", text.casefold()).split()).removeprefix("please ")


def wants_nothing(text: str) -> bool:
    """Cancel words, alone or at the very end. "cancel the meeting" is not one."""
    plain = _plain(text)
    if plain.startswith(("type ", "now type ", "write ")):
        return False  # dictation: the words are typed, not obeyed
    return bool(_NOTHING_ALONE.fullmatch(plain) or _NOTHING_AT_END.search(plain))


def is_other_one(text: str) -> bool:
    return _OTHER.fullmatch(_plain(text)) is not None


def followup(command: str, front: AppInfo | None, last: Turn | None) -> ActionName | None:
    """The key action a short phrase means in the front app. `command` is lower-cased and
    stripped of "please" and end marks. "send it" only follows typing in the same app."""
    if front is None:
        return None
    if _SEND.fullmatch(command):
        typed_here = last is not None and last.ok and last.typed and last.app_id == front.bundle_id
        return ActionName.SEND if typed_here else None
    simple = (
        (_UNDO, ActionName.UNDO),
        (_REDO, ActionName.REDO),
        (_SAVE, ActionName.SAVE),
    )
    for pattern, name in simple:
        if pattern.fullmatch(command):
            return name
    if front.bundle_id in BROWSER_IDS:
        if _BACK.fullmatch(command):
            return ActionName.GO_BACK
        if _FORWARD.fullmatch(command):
            return ActionName.GO_FORWARD
    return None
