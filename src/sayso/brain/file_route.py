"""Fixed commands that open a file by name: "open keys dot py in VS Code" (pure).

Only words that sound like a file are handled here; "open notes" stays an app. The
search is limited to the owner's saved folders and nothing is opened by this module.
"""

import re
from collections.abc import Mapping, Sequence

from sayso.brain.apps import find_apps
from sayso.brain.files import FileHit, FileSearch, looks_like_file
from sayso.models import Action, ActionName, AppInfo, Choice, RouteResult
from sayso.policy import is_editor
from sayso.storage.config import Folder

ADD_A_FOLDER = "No saved folder has that file. Add its folder in Settings, Folders."
_OPEN = re.compile(r"open (?P<what>.+)")
_IN_APP = re.compile(r"(?P<what>.+) in (?P<app>.+)")
MAX_CHOICES = 3


def _app_args(app: AppInfo) -> dict[str, str]:
    args = {"bundle_id": app.bundle_id, "app_name": app.name}
    return args if app.path is None else {**args, "app_path": app.path}


def _action(hit: FileHit, folders: Sequence[Folder], app: AppInfo | None) -> Action | None:
    folder = next((f for f in folders if f.name == hit.folder), None)
    if folder is None:
        return None
    args = {"name": hit.name, "path": hit.path, "folder": folder.path}
    return Action(ActionName.OPEN_FILE, args | ({} if app is None else _app_args(app)))


def file_route(
    command: str,
    *,
    apps: Sequence[AppInfo],
    aliases: Mapping[str, str],
    folders: Sequence[Folder],
    front_app: AppInfo | None,
    files: FileSearch | None,
    prefer: str = "",
) -> RouteResult | None:
    if files is None or not (found := _OPEN.fullmatch(command)):
        return None
    what, app = found["what"], None
    if split := _IN_APP.fullmatch(what):
        named = find_apps(split["app"], apps, aliases)
        if len(named) == 1:
            what, app = split["what"], named[0]
    if not looks_like_file(what):
        return None
    if not folders:
        return RouteResult("unsupported", reason=ADD_A_FOLDER)
    if app is None and front_app is not None and is_editor(front_app):
        app = front_app
    hits = files.search(what, prefer)
    if not hits:
        return RouteResult("unsupported", reason=f'No saved folder has a file called "{what}".')
    actions = [action for hit in hits if (action := _action(hit, folders, app))]
    if len(actions) == 1:
        return RouteResult("matched", (actions[0],))
    choices = tuple(
        Choice(f"{hit.name} ({hit.rel.rsplit('/', 1)[0] if '/' in hit.rel else hit.folder})", action)
        for hit, action in zip(hits, actions, strict=False)
    )[:MAX_CHOICES]
    return RouteResult("ambiguous", reason=f'More than one file is called "{what}".', choices=choices)
