"""Short follow-ups that need no model: send it, undo, go back, never mind (pure)."""

import re

from sayso.brain.literal import is_literal
from sayso.brain.memory import Turn
from sayso.models import ActionName, AppInfo
from sayso.safety import BROWSER_IDS

_SEND = re.compile(r"(?:send|submit)(?: it| that| this)?|(?:press|hit) (?:enter|return)")
_UNDO_ALL = re.compile(r"undo (?:everything|the whole thing|all (?:of )?that|all of it|what you did)")
_DELETE_TYPED = re.compile(
    r"(?:(?:delete|remove|erase|clear|undo) (?:what (?:you|i) (?:just )?(?:typed|wrote|dictated)|"
    r"(?:the|that|this) (?:text|words)(?: (?:you|i) (?:just )?(?:typed|wrote|dictated))?)|"
    r"undo the typing|take back (?:what you typed|the typing))"
)
_UNDO = re.compile(
    r"undo(?: that| it| this)?"
    r"(?: (?P<count>\d+|once|twice|two|three|four|five)(?: times?)?)?"
)
_UNDO_UNDO = re.compile(r"(?:undo[ ,]*){2,5}")
_COUNTS = {"once": 1, "twice": 2, "two": 2, "three": 3, "four": 4, "five": 5}
_ONE_KEY = tuple(
    (re.compile(pattern), name)
    for pattern, name in (
        (r"copy(?: it| that| this)?", ActionName.COPY),
        (r"cut(?: it| that| this)?", ActionName.CUT),
        (r"paste(?: it| that| this)?(?: here)?", ActionName.PASTE),
        (r"select (?:all|everything)", ActionName.SELECT_ALL),
        (r"find(?: (?:on|in))?(?: (?:this|the))?(?: page)?", ActionName.FIND),
        (r"zoom in", ActionName.ZOOM_IN),
        (r"zoom out", ActionName.ZOOM_OUT),
        (r"close (?:the |this )?window", ActionName.CLOSE_WINDOW),
        (r"(?:open )?(?:a )?new window", ActionName.NEW_WINDOW),
        (r"(?:a )?(?:new|next) line|line break", ActionName.NEW_LINE),
    )
)
_RELOAD = re.compile(r"(?:re)?load(?: the| this)?(?: page)?|refresh(?: the| this)?(?: page)?")
_REDO = re.compile(r"redo(?: that| it| this)?")
_BACK = re.compile(r"(?:go )?back")
_FORWARD = re.compile(r"(?:go )?forward")
# "save", "save it", "save the file", "save my changes", "save the test.py file": the front
# document is saved, which is safe to do whichever file was named.
_SAVE = re.compile(
    r"save(?: it| that| this| (?:the|this|my|that) (?:file|document|doc|note|changes|work|page)"
    r"| (?:the |this |my )?[\w.-]+(?: dot \w+)? file)?(?: now)?"
)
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
    if plain.startswith(("write ",)) or is_literal(text):
        return False  # dictation: the words are typed, not obeyed
    return bool(_NOTHING_ALONE.fullmatch(plain) or _NOTHING_AT_END.search(plain))


def is_other_one(text: str) -> bool:
    return _OTHER.fullmatch(_plain(text)) is not None


def _undo_times(command: str) -> str | None:
    """How many times to undo, as text, or None when it is not an undo at all."""
    if repeated := _UNDO_UNDO.fullmatch(command):
        return str(len(repeated[0].split()))
    if (found := _UNDO.fullmatch(command)) is None:
        return None
    count = found["count"]
    return "1" if count is None else str(_COUNTS.get(count) or count)


def followup(
    command: str, front: AppInfo | None, last: Turn | None
) -> tuple[ActionName, dict[str, str]] | None:
    """The key action a short phrase means in the front app. `command` is lower-cased and
    stripped of "please" and end marks. "send it" only follows typing in the same app."""
    if front is None:
        return None
    if _SEND.fullmatch(command):
        typed_here = last is not None and last.ok and last.typed and last.app_id == front.bundle_id
        return (ActionName.SEND, {}) if typed_here else None
    if _UNDO_ALL.fullmatch(command):
        many = last is not None and last.ok and last.edits > 1
        return ActionName.UNDO, ({"times": str(last.edits)} if many and last else {})
    if _DELETE_TYPED.fullmatch(command):
        typed_here = last is not None and last.ok and last.typed_text and last.app_id == front.bundle_id
        return (ActionName.DELETE_TYPED, {"text": last.typed_text}) if typed_here and last else None
    if (times := _undo_times(command)) is not None:
        return ActionName.UNDO, ({} if times == "1" else {"times": times})
    simple = (
        (_REDO, ActionName.REDO),
        (_SAVE, ActionName.SAVE),
        *_ONE_KEY,
    )
    for pattern, name in simple:
        if pattern.fullmatch(command):
            return name, {}
    if front.bundle_id in BROWSER_IDS:
        for pattern, name in (
            (_BACK, ActionName.GO_BACK), (_FORWARD, ActionName.GO_FORWARD),
            (_RELOAD, ActionName.RELOAD),
        ):
            if pattern.fullmatch(command):
                return name, {}
    return None
