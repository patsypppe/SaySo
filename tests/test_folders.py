"""Folders the owner added can be opened by name. No other path can."""

from pathlib import Path

import pytest

from sayso.actions.agent_actions import AgentActions
from sayso.actions.executor import CancelToken, Executor
from sayso.brain.router import RouteContext, route
from sayso.models import Action, ActionName, AppInfo
from sayso.storage.config import Config, Folder, load_config, save_config
from tests.fakes import FakeBackend, FakeClock
from tests.rig import NOTES

CODE = AppInfo("Visual Studio Code", "com.microsoft.VSCode", "/Applications/Code.app")
PROJECTS = Folder("Projects", "/Users/someone/Projects")
CONFIG = Config(folders=(PROJECTS, Folder("Notes", "/Users/someone/Notes")))
CONTEXT = RouteContext(
    (CODE, NOTES), {"vs code": "Visual Studio Code"}, CONFIG.sites, folders=CONFIG.folders
)


@pytest.mark.parametrize(
    "said",
    ["open projects", "Open the projects folder.", "open my projects folder", "please open Projects"],
)
def test_a_saved_folder_opens_by_name(said: str) -> None:
    result = route(said, CONTEXT)
    assert result.status == "matched"
    assert result.actions[0].name is ActionName.OPEN_FOLDER
    assert result.actions[0].args["path"] == PROJECTS.path


def test_a_folder_can_be_opened_in_an_app() -> None:
    result = route("open projects in vs code", CONTEXT)
    assert result.actions[0].args["bundle_id"] == CODE.bundle_id


def test_an_app_wins_over_a_folder_with_the_same_name_unless_folder_is_said() -> None:
    assert route("open notes", CONTEXT).actions[0].name is ActionName.OPEN_APP
    assert route("open notes folder", CONTEXT).actions[0].name is ActionName.OPEN_FOLDER


def test_an_unknown_folder_is_left_to_the_agent() -> None:
    assert route("open the taxes folder", CONTEXT).status == "no_match"


def execute(backend: FakeBackend, config: Config, **args: str) -> str:
    action = Action(ActionName.OPEN_FOLDER, {"name": "Projects", "path": PROJECTS.path, **args})
    return Executor(backend, FakeClock(), config).run(action, CancelToken()).status


def test_opening_a_saved_folder() -> None:
    backend = FakeBackend()
    assert execute(backend, CONFIG) == "sent_unconfirmed"
    assert backend.calls_to("open_folder") == [(PROJECTS.path, None)]


def test_a_folder_removed_in_settings_is_not_opened() -> None:
    backend = FakeBackend()
    assert execute(backend, Config()) == "blocked" and backend.changes() == []


@pytest.mark.parametrize("bundle_id", ["com.apple.Terminal", "com.microsoft.VSCode"])
def test_a_folder_is_not_opened_in_a_terminal_or_a_switched_off_app(bundle_id: str) -> None:
    config = Config(folders=(PROJECTS,), blocked_apps=("com.microsoft.VSCode",))
    backend = FakeBackend()
    assert execute(backend, config, bundle_id=bundle_id, app_name="x") == "blocked"
    assert backend.changes() == []


def test_the_agent_opens_only_saved_folders() -> None:
    backend = FakeBackend(front=NOTES)
    actions = AgentActions(backend, Executor(backend, FakeClock(), CONFIG), (NOTES,))
    actions.begin(CancelToken())
    assert actions.run("open_folder", {"name": "projects"}).ok
    assert not actions.run("open_folder", {"name": "/etc"}).ok
    assert backend.calls_to("open_folder") == [(PROJECTS.path, None)]


def test_new_settings_survive_saving_and_loading(tmp_path: Path) -> None:
    config = Config(
        folders=(PROJECTS,),
        blocked_apps=("com.apple.Notes",),
        agent_enabled=False,
        saved_sites_only=True,
        overlay_position="top",
        result_linger_s=6.0,
    )
    save_config(config, tmp_path / "config.json")
    assert load_config(tmp_path / "config.json").config == config


@pytest.mark.parametrize(
    "bad",
    [
        {"folders": [{"name": "x", "path": "relative"}]},
        {"folders": [{"name": "a", "path": "/a"}, {"name": "A", "path": "/b"}]},
        {"blocked_apps": "com.apple.Notes"},
        {"agent_enabled": "yes"},
        {"overlay_position": "left"},
    ],
)
def test_bad_new_settings_are_refused(tmp_path: Path, bad: dict[str, object]) -> None:
    import json

    (tmp_path / "config.json").write_text(json.dumps(bad), encoding="utf-8")
    result = load_config(tmp_path / "config.json")
    assert result.warning is not None and result.config == Config()
