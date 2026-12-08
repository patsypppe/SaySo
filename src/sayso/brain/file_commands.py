"""Turning file words into actions: which file or folder was meant, inside the saved folders.

Pure apart from the search it is given. A name that matches nothing is left to the rest of
the router when the words could be about something else ("move the cursor to the end"), and
answered plainly when they could only be about a file.
"""

import os
import re
from collections.abc import Callable
from typing import TYPE_CHECKING

from sayso.brain.file_words import PRONOUNS, FileAsk, new_file_name, parse_file_words, valid_name
from sayso.brain.places import Place
from sayso.brain.project import within
from sayso.models import Action, ActionName, Choice, RouteResult

if TYPE_CHECKING:
    from sayso.brain.router import RouteContext

ADD_A_FOLDER = (
    "SaySo works with files only inside folders saved in Settings. Add one under Folders first."
)
SAY_WHERE = "Say where it goes, such as “… in Desktop”."
SAVED_STAYS = "SaySo leaves folders saved in Settings where they are."
PROJECT_NOT_SAVED = (
    "This project is not inside a folder saved in SaySo Settings. Add it under Folders first."
)
SAY_WHICH_FOLDER = "Say which folder it goes in, such as “… in src”."
# Words for the top of the project open in the editor: "make a folder called docs here".
_HERE = frozenset({"", "here", "the project", "this project", "project", "the root", "root", "the project folder"})
_MAKE_WORDS = re.compile(r"\b(?:make|create|add)\b.*\b(?:folder|directory|file)\b")
_PLAIN_UNDO = re.compile(r"undo(?: that| it| this)?")
_DOT = re.compile(r" dot ", re.I)
_ITEM_ACTIONS = {
    "rename": ActionName.RENAME_ITEM,
    "move": ActionName.MOVE_ITEM,
    "duplicate": ActionName.DUPLICATE_ITEM,
    "trash": ActionName.TRASH_ITEM,
    "reveal": ActionName.REVEAL_ITEM,
    "copy_path": ActionName.COPY_PATH,
}
# These verbs can only be about a file, so "not found" is said; the others may mean the screen.
_ONLY_FILES = frozenset({"rename", "duplicate", "trash", "copy_path"})


def _refuse(reason: str) -> RouteResult:
    return RouteResult("unsupported", reason=reason)


def _matched(name: ActionName, args: dict[str, str]) -> RouteResult:
    return RouteResult("matched", (Action(name, args),))


def _q(name: str) -> str:
    return f"“{name}”"


def _looks_like_a_file(spoken: str) -> bool:
    words = spoken.casefold().split()
    return "." in spoken or bool({"dot", "file", "folder"} & set(words))


def _items(ask: FileAsk, context: "RouteContext") -> tuple[Place, ...] | RouteResult | None:
    """The items the name could mean; a refusal; or None to leave the words alone."""
    if ask.name.casefold() in PRONOUNS:
        if not context.last_item:
            return _refuse("Say the name of the file or folder.")
        path = context.last_item
        return (Place(os.path.basename(path), path, os.path.isdir(path), os.path.dirname(path)),)
    assert context.places is not None
    found = tuple(place for place in context.places.find(ask.name) if not place.saved)
    if found:
        return found
    if not (ask.kind in _ONLY_FILES or _looks_like_a_file(ask.name)):
        return None
    if any(place.saved for place in context.places.find(ask.name, folders_only=True)):
        return _refuse(SAVED_STAYS)
    return _refuse(f"No file or folder called {_q(ask.name)} in your saved folders.")


def _folder(spoken: str, context: "RouteContext") -> tuple[Place, ...]:
    assert context.places is not None
    return context.places.find(spoken, folders_only=True)


def _choices(places: tuple[Place, ...], build: Callable[[Place], Action]) -> RouteResult:
    return RouteResult(
        "ambiguous",
        reason="More than one matches.",
        choices=tuple(Choice(place.label, build(place)) for place in places),
    )


def _one_or_ask(places: tuple[Place, ...], build: Callable[[Place], Action]) -> RouteResult:
    return RouteResult("matched", (build(places[0]),)) if len(places) == 1 else _choices(places, build)


def _spoken_dots(name: str) -> str:
    return " ".join(_DOT.sub(".", f" {name} ").split())


def _project_places(ask: FileAsk, context: "RouteContext") -> tuple[Place, ...] | RouteResult | None:
    """Where a new item goes in the project open in the code editor in front. None when no
    project is open, or the folder said is not in it: then the saved folders are searched."""
    root = context.project()
    if not root:
        return None
    spoken = ask.place.casefold()
    name = os.path.basename(root)
    if spoken in _HERE or spoken == name.casefold():
        places: tuple[Place, ...] = (Place(name, root, True, ""),)
    elif spoken in PRONOUNS:
        last = context.last_item
        if not (last and os.path.isdir(last) and within(last, root)):
            return _refuse(SAY_WHICH_FOLDER)
        places = (Place(os.path.basename(last), last, True, os.path.relpath(os.path.dirname(last), os.path.dirname(root))),)
    else:
        assert context.places is not None
        places = context.places.find_in(root, ask.place)
        if not places:
            return None
    if not any(within(os.path.realpath(root), os.path.realpath(folder.path)) for folder in context.folders):
        return _refuse(PROJECT_NOT_SAVED)
    return places


def _in_project_label(place: Place, root: str) -> str:
    return os.path.relpath(place.path, os.path.dirname(root))


def _make(ask: FileAsk, context: "RouteContext") -> RouteResult:
    making_file = ask.kind == "make_file"
    name = new_file_name(ask.name) if making_file else _spoken_dots(ask.name)
    if (why := valid_name(name)) is not None:
        return _refuse(why)
    action = ActionName.MAKE_FILE if making_file else ActionName.MAKE_FOLDER
    in_project = _project_places(ask, context)
    if isinstance(in_project, RouteResult):
        return in_project
    if in_project:
        root, editor = context.project(), context.front_app
        shown = {"editor": editor.bundle_id, "editor_name": editor.name} if editor else {}
        return _one_or_ask(
            in_project,
            lambda place: Action(
                action, {"name": name, "folder": place.path, "where": _in_project_label(place, root), **shown}
            ),
        )
    if not ask.place:
        return _refuse(SAY_WHERE)
    places = _folder(ask.place, context)
    if not places:
        return _refuse(f"No folder called {_q(ask.place)} in your saved folders.")
    return _one_or_ask(
        places, lambda place: Action(action, {"name": name, "folder": place.path, "where": place.name})
    )


def _new_name(ask: FileAsk, item: Place) -> str:
    """A file keeps its kind unless a new one is said: "report dot pdf" to "final" is final.pdf."""
    said = _spoken_dots(ask.new_name)
    if item.is_folder or "." in said:
        return said
    return f"{said}{os.path.splitext(item.name)[1]}"


def _on_item(ask: FileAsk, context: "RouteContext") -> RouteResult | None:
    found = _items(ask, context)
    if found is None or isinstance(found, RouteResult):
        return found
    extra: dict[str, str] = {}
    if ask.kind == "move":
        places = _folder(ask.place, context)
        if not places:
            return _refuse(f"No folder called {_q(ask.place)} in your saved folders.")
        if len(places) > 1:
            return _refuse(f"More than one folder is called {_q(ask.place)}. Say the folder it is in too, or add it under Folders.")
        extra = {"folder": places[0].path, "where": places[0].name}
    if ask.kind == "rename" and (why := valid_name(_new_name(ask, found[0]))) is not None:
        return _refuse(why)

    def build(item: Place) -> Action:
        args = {"path": item.path, "name": item.name, **extra}
        if ask.kind == "rename":
            args["new_name"] = _new_name(ask, item)
        return Action(_ITEM_ACTIONS[ask.kind], args)

    return _one_or_ask(found, build)


def _list(ask: FileAsk, context: "RouteContext", *, said_folder: bool) -> RouteResult | None:
    places = _folder(ask.place, context)
    if not places:
        # "what's in the news" is a question for the assistant, not a missing folder.
        return _refuse(f"No folder called {_q(ask.place)} in your saved folders.") if said_folder else None
    return _one_or_ask(
        places, lambda place: Action(ActionName.LIST_FOLDER, {"folder": place.path, "where": place.name})
    )


def file_route(text: str, command: str, context: "RouteContext") -> RouteResult | None:
    """`text` as heard and `command` lower-cased. None when the words are not about files."""
    if context.file_undo and _PLAIN_UNDO.fullmatch(command):
        return _matched(ActionName.UNDO_FILE_CHANGE, {})  # "undo that" right after a file change
    ask = parse_file_words(text)
    if ask is None and _MAKE_WORDS.search(command) and context.project():
        ask = parse_file_words(text, in_project=True)  # the editor's project: "make a folder utils"
    if ask is None:
        return None
    if ask.kind == "undo":
        return _matched(ActionName.UNDO_FILE_CHANGE, {})
    if context.places is None or not context.folders:
        sure = ask.kind in ("make_folder", "make_file") or _looks_like_a_file(ask.name) or "folder" in command.split()
        return _refuse(ADD_A_FOLDER) if sure else None
    if ask.kind in ("make_folder", "make_file"):
        return _make(ask, context)
    if ask.kind == "list":
        return _list(ask, context, said_folder="folder" in command.split())
    return _on_item(ask, context)
