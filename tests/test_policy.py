"""The owner's access switches are enforced in code, whatever the model asks for."""

import pytest

from sayso.actions.agent_actions import AgentActions
from sayso.actions.executor import CancelToken, Executor
from sayso.models import Action, ActionName, AppInfo, FocusedField, Screen, ScreenElement
from sayso.storage.config import Config, Site
from sayso.storage.live import LiveConfig
from tests.fakes import FakeBackend, FakeClock
from tests.rig import FINDER, NOTES

CODE = AppInfo("Visual Studio Code", "com.microsoft.VSCode")
OWN = AppInfo("SaySo", "local.sayso.app")
SHORTCUTS = AppInfo("Shortcuts", "com.apple.shortcuts")
TEXT = FocusedField("AXTextArea", "", True)
NO_NOTES = Config(blocked_apps=(NOTES.bundle_id,))


def agent(front: AppInfo, config: Config | None = None, **options: object):
    backend = FakeBackend(front=front, running=(front,), field=TEXT, **options)
    executor = Executor(backend, FakeClock(), config or Config())
    actions = AgentActions(backend, executor, (NOTES, CODE, FINDER, OWN, SHORTCUTS))
    actions.begin(CancelToken())
    return actions, backend


EVERY_TOOL = [
    ("press_keys", {"keys": "return"}),
    ("type_text", {"text": "hello"}),
    ("list_menu", {}),
    ("choose_menu_item", {"path": "File > New"}),
    ("read_screen", {}),
    ("scroll", {"direction": "down"}),
]


@pytest.mark.parametrize(("tool", "args"), EVERY_TOOL)
@pytest.mark.parametrize("front", [NOTES, OWN])
def test_a_switched_off_app_and_saysos_own_window_are_never_touched(
    front: AppInfo, tool: str, args: dict[str, str]
) -> None:
    actions, backend = agent(front, NO_NOTES, menus=[("File", "New")])
    assert not actions.run(tool, args).ok
    assert backend.changes() == []


@pytest.mark.parametrize("tool", ["open_app", "quit_app"])
def test_a_switched_off_app_is_not_opened_or_quit(tool: str) -> None:
    actions, backend = agent(CODE, NO_NOTES)
    step = actions.run(tool, {"name": "Notes"})
    assert not step.ok and "Notes" in step.text
    assert backend.changes() == []


@pytest.mark.parametrize(
    "action",
    [
        Action(ActionName.OPEN_APP, {"name": "Notes", "bundle_id": NOTES.bundle_id}),
        Action(ActionName.TYPE_TEXT, {"text": "hi", "name": "Notes", "bundle_id": NOTES.bundle_id}),
        Action(ActionName.SCROLL, {"direction": "down"}),
    ],
)
def test_fixed_commands_obey_the_switches_too(action: Action) -> None:
    backend = FakeBackend(front=NOTES, running=(NOTES,), field=TEXT)
    result = Executor(backend, FakeClock(), NO_NOTES).run(action, CancelToken())
    assert result.status == "blocked" and backend.changes() == []


def test_switching_an_app_off_applies_at_once() -> None:
    live = LiveConfig(Config())
    actions, backend = agent(NOTES, live)
    assert actions.run("press_keys", {"keys": "tab"}).ok
    live.current = NO_NOTES
    assert not actions.run("press_keys", {"keys": "tab"}).ok
    assert backend.changes() == ["press"]


@pytest.mark.parametrize(
    ("front", "keys"),
    [
        (FINDER, "cmd+shift+delete"),
        (FINDER, "cmd+option+shift+delete"),
        (FINDER, "cmd+option+delete"),
        (NOTES, "cmd+shift+delete"),
    ],
)
def test_permanent_delete_keys_are_blocked_until_the_owner_allows_them(
    front: AppInfo, keys: str
) -> None:
    actions, backend = agent(front)
    assert not actions.run("press_keys", {"keys": keys}).ok and backend.changes() == []
    actions, backend = agent(front, Config(block_permanent_delete=False))
    assert actions.run("press_keys", {"keys": keys}).ok


@pytest.mark.parametrize("item", ["Empty Trash…", "Empty Bin", "Delete Immediately…"])
def test_permanent_delete_menu_items_are_blocked(item: str) -> None:
    actions, backend = agent(FINDER, menus=[("Finder", item)])
    assert not actions.run("choose_menu_item", {"path": f"Finder > {item}"}).ok
    assert backend.changes() == []


def test_a_permanent_delete_button_is_not_clicked() -> None:
    screen = Screen("Trash", (ScreenElement("AXButton", "Empty Trash", ""),))
    actions, backend = agent(FINDER, screen=screen)
    actions.run("read_screen", {})
    assert not actions.run("click_element", {"id": 1}).ok
    assert backend.changes() == []


@pytest.mark.parametrize(
    "keys", ["f5", "cmd+shift+p", "cmd+p", "f1", "cmd+shift+b", "ctrl+option+n"]
)
def test_code_cannot_be_run_from_an_editor(keys: str) -> None:
    actions, backend = agent(CODE)
    step = actions.run("press_keys", {"keys": keys})
    assert not step.ok and backend.changes() == []


def test_ordinary_editor_keys_still_work() -> None:
    actions, _ = agent(CODE)
    assert actions.run("press_keys", {"keys": "cmd+s"}).ok


@pytest.mark.parametrize(
    "path",
    ["Run > Run Without Debugging", "Terminal > New Terminal", "View > Command Palette...",
     "View > Terminal"],
)
def test_run_menus_in_editors_are_blocked(path: str) -> None:
    menu = tuple(part.strip() for part in path.split(">"))
    actions, backend = agent(CODE, menus=[menu])
    assert not actions.run("choose_menu_item", {"path": path}).ok
    assert backend.changes() == []


def test_script_apps_are_off_while_code_running_is_blocked() -> None:
    actions, backend = agent(SHORTCUTS)
    assert not actions.run("press_keys", {"keys": "return"}).ok and backend.changes() == []
    actions, _ = agent(SHORTCUTS, Config(block_code_run=False))
    assert actions.run("press_keys", {"keys": "return"}).ok


def test_screen_reading_can_be_switched_off() -> None:
    actions, _ = agent(NOTES, Config(screen_reading=False))
    step = actions.run("read_screen", {})
    assert not step.ok and "switched off" in step.text


SAVED_ONLY = Config(saved_sites_only=True, sites=(Site("gh", ("github",), "https://github.com"),))


@pytest.mark.parametrize(
    ("url", "allowed"),
    [
        ("https://github.com/issues", True),
        ("https://www.google.com/search?q=weather", True),
        ("https://www.google.com/url?q=https://evil.example", False),
        ("https://evil.example/?d=secret", False),
        ("https://github.com.evil.example/", False),
    ],
)
def test_the_agent_can_be_limited_to_saved_websites(url: str, allowed: bool) -> None:
    actions, backend = agent(NOTES, SAVED_ONLY)
    assert actions.run("open_url", {"url": url}).ok is allowed
    assert ("open_url" in backend.changes()) is allowed


def test_a_switched_off_browser_gets_no_links() -> None:
    config = Config(blocked_apps=(NOTES.bundle_id,))
    actions, backend = agent(CODE, config, default_browser=NOTES)
    assert not actions.run("open_url", {"url": "https://github.com"}).ok
    assert backend.changes() == []
