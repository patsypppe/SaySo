"""Spoken file names reach the right file, or ask, or say how to add a folder."""

import pytest

from sayso.brain.files import ListedFiles
from sayso.brain.router import RouteContext, command_kind, route
from sayso.models import ActionName, AppInfo
from sayso.storage.config import Config, Folder

CODE = AppInfo("Visual Studio Code", "com.microsoft.VSCode", "/Applications/Visual Studio Code.app")
CHROME = AppInfo("Google Chrome", "com.google.Chrome")
NOTES = AppInfo("Notes", "com.apple.Notes")
FOLDER = Folder("SaySo", "/Users/me/SaySo")
PATHS = (
    "/Users/me/SaySo/src/sayso/storage/keys.py",
    "/Users/me/SaySo/tests/keys.py",
    "/Users/me/SaySo/src/sayso/brain/router.py",
    "/Users/me/SaySo/README.md",
)


def context(front: AppInfo | None = CHROME, *, folders=(FOLDER,), prefer="") -> RouteContext:
    return RouteContext(
        (CODE, CHROME, NOTES), Config().aliases, Config().sites, front_app=front,
        folders=folders, files=ListedFiles(folders, PATHS), prefer=lambda: prefer,
    )


def test_open_file_in_vs_code() -> None:
    result = route("open router py in VS Code", context())
    action = result.actions[0]
    assert action.name is ActionName.OPEN_FILE
    assert action.args["path"].endswith("brain/router.py")
    assert action.args["bundle_id"] == CODE.bundle_id
    assert action.args["folder"] == FOLDER.path


def test_open_file_with_editor_in_front_uses_it() -> None:
    result = route("open router dot py", context(CODE))
    assert result.actions[0].args["bundle_id"] == CODE.bundle_id


def test_open_file_with_another_app_in_front_names_no_app() -> None:
    result = route("open router dot py", context(CHROME))
    assert "bundle_id" not in result.actions[0].args


def test_open_file_two_matches_asks() -> None:
    result = route("open keys dot py", context(CODE))
    assert result.status == "ambiguous" and len(result.choices) == 2
    assert all(c.action and c.action.name is ActionName.OPEN_FILE for c in result.choices)


def test_the_current_project_breaks_a_tie() -> None:
    folders = (FOLDER, Folder("Other", "/Users/me/Other"))
    ctx = RouteContext(
        (CODE,), Config().aliases, Config().sites, front_app=CODE, folders=folders,
        files=ListedFiles(folders, (*PATHS, "/Users/me/Other/keys.py")),
        prefer=lambda: "Other",
    )
    assert route("open keys dot py", ctx).actions[0].args["path"] == "/Users/me/Other/keys.py"


def test_open_the_readme_file() -> None:
    result = route("open the readme file", context(CODE))
    assert result.actions[0].args["name"] == "README.md"


def test_open_notes_is_still_the_app() -> None:
    result = route("open notes", context())
    assert result.actions[0].name is ActionName.OPEN_APP


def test_open_file_with_no_saved_folders_says_how_to_add_one() -> None:
    result = route("open keys dot py", context(folders=()))
    assert result.status == "unsupported" and "Settings" in result.reason


def test_no_such_file_is_said_without_the_model() -> None:
    result = route("open nothing dot py", context())
    assert result.status == "unsupported"


def test_command_kind_never_searches_files() -> None:
    class Boom:
        def search(self, spoken: str, prefer: str = ""):
            raise AssertionError("the disk was searched")

    ctx = RouteContext((CODE,), Config().aliases, Config().sites, files=Boom(), folders=(FOLDER,))
    assert command_kind("open keys dot py", ctx) in ("none", "fixed")


@pytest.mark.parametrize("words", ["open notes", "open google chrome", "open the projects folder"])
def test_apps_and_folders_are_not_files(words: str) -> None:
    ctx = context()
    assert route(words, ctx).status != "ambiguous"
