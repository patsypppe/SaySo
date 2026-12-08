"""Making files and folders in the project open in VS Code: straight on disk, never by
clicking the editor's file list, on a real temporary folder saved as "Desktop"."""

from pathlib import Path

import pytest

from sayso.brain.file_commands import PROJECT_NOT_SAVED, SAY_WHICH_FOLDER
from sayso.brain.places import DiskPlaces
from sayso.brain.project import project_root, within
from sayso.brain.router import RouteContext, route
from sayso.command import project_reader
from sayso.models import Action, ActionName, AppInfo, FrontDetails
from sayso.storage.config import Config, Folder
from tests.fakes import FakeBackend, FakeClock
from tests.test_file_commands import run

VSCODE = AppInfo("Visual Studio Code", "com.microsoft.VSCode")


@pytest.fixture
def desk(tmp_path: Path) -> Path:
    root = tmp_path / "Desktop"
    (root / "Personal Projects" / "SaySo" / "src" / "sayso").mkdir(parents=True)
    (root / "Personal Projects" / "SaySo" / "tests").mkdir()
    (root / "Archive").mkdir()
    return root


def project(desk: Path) -> Path:
    return desk / "Personal Projects" / "SaySo"


def context(desk: Path, root: Path | None, *, saved: Path | None = None, **changes: object) -> RouteContext:
    config = Config(folders=(Folder("Desktop", str(saved or desk)),))
    return RouteContext(
        (VSCODE,), {}, (), front_app=VSCODE, folders=config.folders,
        places=DiskPlaces(lambda: config.folders, FakeClock()),
        project=lambda: "" if root is None else str(root), **changes,  # type: ignore[arg-type]
    )


def made(said: str, ctx: RouteContext) -> dict[str, str]:
    result = route(said, ctx)
    assert result.status == "matched", result.reason
    (action,) = result.actions
    assert action.name in (ActionName.MAKE_FILE, ActionName.MAKE_FOLDER)
    return dict(action.args)


# --- which project is open ---


def test_the_project_is_the_folder_the_title_names() -> None:
    document = "/Users/me/Desktop/Personal Projects/SaySo/src/sayso/brain/clarify.py"
    assert project_root(document, "clarify.py — SaySo — Modified") == "/Users/me/Desktop/Personal Projects/SaySo"
    assert project_root(document, "● clarify.py - SaySo - Visual Studio Code") == "/Users/me/Desktop/Personal Projects/SaySo"


def test_a_package_named_like_its_project_is_not_the_project() -> None:
    assert project_root("/code/app/app/main.py", "main.py — app") == "/code/app"


@pytest.mark.parametrize(
    ("document", "title"),
    [("", "Welcome"), ("/a/b/c.py", "c.py — My Workspace (Workspace)"), ("relative/c.py", "c.py — relative"), ("/a/b/c.py", "")],
)
def test_no_project_is_guessed(document: str, title: str) -> None:
    assert project_root(document, title) == ""


def test_within_is_by_whole_folder_names() -> None:
    assert within("/a/SaySo/src", "/a/SaySo") and within("/a/SaySo", "/a/SaySo")
    assert not within("/a/SaySo2/src", "/a/SaySo")


def test_the_project_is_read_once_from_the_window() -> None:
    details = FrontDetails("clarify.py — SaySo", document="/x/SaySo/src/clarify.py")
    backend = FakeBackend(front=VSCODE, details=details)
    read = project_reader(backend, VSCODE)
    assert read() == read() == "/x/SaySo"
    assert backend.details_reads == 1


# --- where new things go ---


def test_a_folder_with_no_place_goes_at_the_top_of_the_project(desk: Path) -> None:
    args = made("make a new folder called utils", context(desk, project(desk)))
    assert args["folder"] == str(project(desk)) and args["name"] == "utils"
    assert args["where"] == "SaySo" and args["editor"] == VSCODE.bundle_id


@pytest.mark.parametrize("said", ["create a folder utils", "make a new folder utils here", "add a folder called utils in the project"])
def test_called_can_be_left_out_in_a_project(desk: Path, said: str) -> None:
    assert made(said, context(desk, project(desk)))["folder"] == str(project(desk))


def test_a_folder_in_the_project_is_found_by_name(desk: Path) -> None:
    args = made("make a file called helpers dot py inside src", context(desk, project(desk)))
    assert args["folder"] == str(project(desk) / "src") and args["name"] == "helpers.py"
    assert args["where"] == "SaySo/src"


def test_inside_it_means_the_folder_just_made(desk: Path) -> None:
    utils = project(desk) / "utils"
    utils.mkdir()
    args = made("make a file called helpers dot py inside it", context(desk, project(desk), last_item=str(utils)))
    assert args["folder"] == str(utils)


def test_inside_it_with_nothing_just_made_asks_which_folder(desk: Path) -> None:
    result = route("make a file called helpers dot py inside it", context(desk, project(desk)))
    assert result.status == "unsupported" and result.reason == SAY_WHICH_FOLDER


def test_a_project_outside_the_saved_folders_is_explained(desk: Path) -> None:
    result = route("make a folder called utils", context(desk, project(desk), saved=desk / "Archive"))
    assert result.status == "unsupported" and result.reason == PROJECT_NOT_SAVED


def test_a_saved_folder_can_still_be_named(desk: Path) -> None:
    args = made("make a folder called old in archive", context(desk, project(desk)))
    assert args["folder"] == str(desk / "Archive") and "editor" not in args


def test_without_a_project_called_is_still_needed(desk: Path) -> None:
    assert route("create a folder utils", context(desk, None)).status == "no_match"
    result = route("make a new folder called utils", context(desk, None))
    assert result.status == "unsupported" and "Say where" in (result.reason or "")


# --- making it ---


def test_a_new_file_opens_in_the_editor_not_finder(desk: Path) -> None:
    ctx = context(desk, project(desk))
    args = made("make a file called helpers dot py inside src", ctx)
    backend = FakeBackend(front=VSCODE)
    config = Config(folders=ctx.folders)
    result = run(Action(ActionName.MAKE_FILE, args), backend, config)
    assert result.status == "verified" and "It is open in Visual Studio Code" in result.reason
    assert (project(desk) / "src" / "helpers.py").is_file()
    [(path, app)] = backend.calls_to("open_file")
    assert path == str(project(desk) / "src" / "helpers.py") and app.bundle_id == VSCODE.bundle_id
    assert backend.calls_to("reveal") == []


def test_a_new_folder_stays_in_the_editor(desk: Path) -> None:
    ctx = context(desk, project(desk))
    args = made("make a folder called utils", ctx)
    backend = FakeBackend(front=VSCODE)
    result = run(Action(ActionName.MAKE_FOLDER, args), backend, Config(folders=ctx.folders))
    assert result.status == "verified" and result.reason.startswith("Made the folder “utils” in SaySo.")
    assert (project(desk) / "utils").is_dir()
    assert backend.calls_to("reveal") == [] and backend.calls_to("open_file") == []
