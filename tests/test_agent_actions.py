"""The agent's tools: every rule in spec section 7, with a pretend Mac."""

import pytest

from sayso.actions.agent_actions import AgentActions
from sayso.actions.executor import CancelToken, Executor
from sayso.actions.keys import Shortcut, parse_keys
from sayso.models import AppInfo, FocusedField, Screen, ScreenElement
from sayso.storage.config import Config
from tests.fakes import FakeBackend, FakeClock

NOTES = AppInfo("Notes", "com.apple.Notes")
CODE = AppInfo("Visual Studio Code", "com.microsoft.VSCode")
TERMINAL = AppInfo("Terminal", "com.apple.Terminal")
FINDER = AppInfo("Finder", "com.apple.finder")
APPS = (NOTES, CODE, TERMINAL, FINDER)
TEXT = FocusedField("AXTextArea", "", True)
SECRET = FocusedField("AXTextField", "AXSecureTextField", True)


def make_actions(apps: tuple[AppInfo, ...]) -> tuple[AgentActions, FakeBackend]:
    backend = FakeBackend(front=NOTES)
    actions = AgentActions(backend, Executor(backend, FakeClock(), Config()), apps)
    actions.begin(CancelToken())
    return actions, backend


def make(backend: FakeBackend, token: CancelToken | None = None) -> AgentActions:
    config = Config()
    actions = AgentActions(backend, Executor(backend, FakeClock(), config), APPS)
    actions.begin(token or CancelToken())
    return actions


@pytest.mark.parametrize(
    ("text", "shortcut"),
    [
        ("cmd+s", Shortcut("s", ("command",))),
        ("Command+Shift+P", Shortcut("p", ("command", "shift"))),
        ("ctrl+option+left", Shortcut("left", ("control", "option"))),
        ("return", Shortcut("return")),
        ("enter", Shortcut("return")),
        ("cmd+plus", Shortcut("=", ("command",))),
        ("cmd+[", Shortcut("[", ("command",))),
        ("esc", Shortcut("escape")),
        ("f5", Shortcut("f5")),
    ],
)
def test_parse_keys(text: str, shortcut: Shortcut) -> None:
    assert parse_keys(text) == shortcut


@pytest.mark.parametrize("text", ["", "cmd", "cmd+", "hyper+a", "cmd+ab", "a+b", "cmd+s+q"])
def test_parse_keys_rejects_nonsense(text: str) -> None:
    assert parse_keys(text) is None


def test_press_keys_sends_the_shortcut() -> None:
    backend = FakeBackend(front=NOTES)
    step = make(backend).run("press_keys", {"keys": "cmd+s"})
    assert step.ok and backend.calls_to("press") == [Shortcut("s", ("command",))]


@pytest.mark.parametrize(
    ("backend", "keys"),
    [
        (FakeBackend(front=TERMINAL), "return"),
        (FakeBackend(front=NOTES, secure=True), "a"),
        (FakeBackend(front=NOTES, field=SECRET), "return"),
        (FakeBackend(front=CODE, field=FocusedField("AXTextArea", "", True, label="Terminal 1, zsh")), "return"),
        (FakeBackend(front=FINDER), "cmd+q"),
        (FakeBackend(front=NOTES), "cmd+option+escape"),
        (FakeBackend(front=NOTES), "cmd+shift+q"),
        (FakeBackend(front=NOTES), "cmd+control+q"),
        (FakeBackend(front=NOTES, control=False), "cmd+s"),
    ],
    ids=["terminal", "secure-input", "secure-field", "editor-terminal", "quit-finder",
         "force-quit", "log-out", "lock", "no-accessibility"],
)
def test_press_keys_blocked(backend: FakeBackend, keys: str) -> None:
    step = make(backend).run("press_keys", {"keys": keys})
    assert not step.ok and backend.calls_to("press") == []


def test_front_app_change_stops_the_command() -> None:
    backend = FakeBackend(front=NOTES)
    actions = make(backend)
    backend.front = CODE
    step = actions.run("press_keys", {"keys": "cmd+s"})
    assert not step.ok and step.stop and backend.calls_to("press") == []


def test_open_app_then_keys_go_to_that_app() -> None:
    backend = FakeBackend(front=NOTES)
    actions = make(backend)
    assert actions.run("open_app", {"name": "visual studio code"}).ok
    assert actions.run("press_keys", {"keys": "cmd+n"}).ok


@pytest.mark.parametrize("tool", ["open_app", "quit_app"])
def test_only_known_apps(tool: str) -> None:
    backend = FakeBackend(front=NOTES)
    assert not make(backend).run(tool, {"name": "/bin/sh"}).ok
    assert backend.changes() == []


def test_quit_finder_is_refused() -> None:
    backend = FakeBackend(front=NOTES, running=[FINDER])
    assert not make(backend).run("quit_app", {"name": "Finder"}).ok
    assert backend.calls_to("quit") == []


def test_type_text_uses_the_typing_rules() -> None:
    backend = FakeBackend(front=NOTES, field=TEXT)
    assert make(backend).run("type_text", {"text": "a\nb"}).ok
    assert backend.calls_to("paste_text") == ["a\nb"]  # several lines keep their line breaks
    for blocked in (
        FakeBackend(front=NOTES, field=SECRET),
        FakeBackend(front=TERMINAL, field=TEXT),
        FakeBackend(front=CODE, field=FocusedField("AXTextArea", "", True, label="Terminal 2")),
    ):
        assert not make(blocked).run("type_text", {"text": "ls"}).ok
        assert blocked.calls_to("insert_text") == []


def test_step_names_never_hold_typed_text() -> None:
    backend = FakeBackend(front=NOTES, field=TEXT)
    step = make(backend).run("type_text", {"text": "SENTINEL"})
    assert "SENTINEL" not in step.phrase


@pytest.mark.parametrize("url", ["file:///etc/passwd", "http://x.org", "javascript:1"])
def test_only_https_links(url: str) -> None:
    backend = FakeBackend(front=NOTES)
    assert not make(backend).run("open_url", {"url": url}).ok
    assert backend.calls_to("open_url") == []


def test_menu_is_listed_and_chosen_from_the_real_list() -> None:
    backend = FakeBackend(front=CODE, menus=[("File", "New File…"), ("File", "Save")])
    actions = make(backend)
    listed = actions.run("list_menu", {})
    assert listed.ok and "File > New File…" in listed.text
    assert actions.run("choose_menu_item", {"path": "File > New File"}).ok
    assert backend.calls_to("choose_menu") == [("File", "New File…")]
    missing = actions.run("choose_menu_item", {"path": "File > New Folder"})
    assert not missing.ok and len(backend.calls_to("choose_menu")) == 1


@pytest.mark.parametrize(
    "path", ["Apple > Shut Down…", "Apple > Force Quit…", "Finder > Quit Finder"]
)
def test_dangerous_menu_items_are_refused(path: str) -> None:
    items = [tuple(part.strip() for part in path.split(">"))]
    backend = FakeBackend(front=FINDER, menus=items)
    assert not make(backend).run("choose_menu_item", {"path": path}).ok
    assert backend.calls_to("choose_menu") == []


SCREEN = Screen(
    "Untitled",
    (
        ScreenElement("AXButton", "New Folder", "", handle="button"),
        ScreenElement("AXTextField", "Name", "notes", handle="field"),
    ),
)


def test_read_screen_numbers_elements_and_click_uses_them() -> None:
    backend = FakeBackend(front=CODE, screen=SCREEN)
    actions = make(backend)
    seen = actions.run("read_screen", {})
    assert "1 AXButton 'New Folder'" in seen.text and "Untitled" in seen.text
    assert actions.run("click_element", {"id": 1}).ok
    assert backend.calls_to("press_element") == ["button"]


@pytest.mark.parametrize("element_id", [0, 3, "1", None])
def test_click_needs_an_id_from_the_latest_read(element_id: object) -> None:
    backend = FakeBackend(front=CODE, screen=SCREEN)
    actions = make(backend)
    actions.run("read_screen", {})
    assert not actions.run("click_element", {"id": element_id}).ok
    assert backend.calls_to("press_element") == []


def test_click_before_reading_is_refused() -> None:
    backend = FakeBackend(front=CODE, screen=SCREEN)
    assert not make(backend).run("click_element", {"id": 1}).ok


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("run_shell", {"command": "ls"}),
        ("press_keys", {}),
        ("press_keys", {"keys": 5}),
        ("type_text", {"text": ["a"]}),
        ("scroll", {"direction": "sideways"}),
        ("open_app", "Notes"),
    ],
)
def test_unknown_tools_and_bad_arguments_run_nothing(tool: str, args: object) -> None:
    backend = FakeBackend(front=NOTES, field=TEXT)
    assert not make(backend).run(tool, args).ok
    assert backend.changes() == []


def test_nothing_runs_after_cancel() -> None:
    backend = FakeBackend(front=NOTES, field=TEXT, screen=SCREEN, menus=[("File", "Save")])
    token = CancelToken()
    actions = make(backend, token)
    token.cancel()
    for tool, args in (
        ("press_keys", {"keys": "cmd+s"}),
        ("type_text", {"text": "x"}),
        ("choose_menu_item", {"path": "File > Save"}),
        ("open_url", {"url": "https://a.org"}),
        ("open_app", {"name": "Notes"}),
    ):
        step = actions.run(tool, args)
        assert not step.ok and step.stop
    assert backend.changes() == []


@pytest.mark.parametrize("keys", ["ctrl+`", "ctrl+shift+`"])
def test_shortcuts_that_open_an_editor_terminal_are_refused(keys: str) -> None:
    backend = FakeBackend(front=CODE)
    assert not make(backend).run("press_keys", {"keys": keys}).ok
    assert backend.calls_to("press") == []


def test_terminal_menu_is_refused() -> None:
    backend = FakeBackend(front=CODE, menus=[("Terminal", "New Terminal")])
    assert not make(backend).run("choose_menu_item", {"path": "Terminal > New Terminal"}).ok
    assert backend.calls_to("choose_menu") == []


def test_a_terminal_window_is_never_read() -> None:
    screen = Screen("zsh", (ScreenElement("AXTextArea", "", "SECRET"),))
    step = make(FakeBackend(front=TERMINAL, screen=screen)).run("read_screen", {})
    assert not step.ok and "SECRET" not in step.text


@pytest.mark.parametrize("tool", ["read_screen", "list_menu"])
def test_looking_does_not_follow_an_app_the_owner_switched_to(tool: str) -> None:
    backend = FakeBackend(front=NOTES)
    actions = make(backend)
    backend.front = CODE
    step = actions.run(tool, {})
    assert not step.ok and step.stop


def test_looking_follows_a_switch_the_agent_itself_caused() -> None:
    backend = FakeBackend(front=NOTES)
    actions = make(backend)
    assert actions.run("press_keys", {"keys": "cmd+tab"}).ok
    backend.front = CODE
    assert actions.run("read_screen", {}).ok
    assert actions.run("press_keys", {"keys": "cmd+s"}).ok


def test_the_assistant_may_give_a_near_name_and_is_told_which_app_it_was() -> None:
    claude = AppInfo("Claude", "com.anthropic.claudefordesktop")
    actions, backend = make_actions(apps=(claude, NOTES))
    step = actions.run("open_app", {"name": "cloud"})
    assert step.ok and step.text == "Claude is in front."
    assert backend.calls_to("activate") == [claude]


def test_close_names_are_listed_for_the_assistant_instead_of_guessed() -> None:
    actions, backend = make_actions(apps=(AppInfo("Claude", "a"), AppInfo("Clawed", "b")))
    step = actions.run("open_app", {"name": "cloud"})
    assert not step.ok and step.text.startswith("No app has that name. Close names: ")
    assert "Claude" in step.text and "Clawed" in step.text
    assert backend.calls == []


def test_the_assistant_cannot_quit_by_a_near_name() -> None:
    actions, backend = make_actions(apps=(AppInfo("Claude", "a"),))
    assert not actions.run("quit_app", {"name": "cloud"}).ok
    assert backend.calls == []


def test_preloaded_ids_can_be_clicked_without_read_screen() -> None:
    backend = FakeBackend(front=NOTES)
    controls = (ScreenElement("AXButton", "Explorer", "", handle="h1"),)
    actions = AgentActions(
        backend, Executor(backend, FakeClock(), Config()), APPS,
        preloaded=controls, preloaded_app_id=NOTES.bundle_id,
    )
    actions.begin(CancelToken())
    assert actions.run("click_element", {"id": 1}).ok
    assert backend.calls_to("press_element") == ["h1"]


def test_preloaded_ids_are_dropped_when_the_front_app_differs() -> None:
    backend = FakeBackend(front=NOTES)
    controls = (ScreenElement("AXButton", "Explorer", "", handle="h1"),)
    actions = AgentActions(
        backend, Executor(backend, FakeClock(), Config()), APPS,
        preloaded=controls, preloaded_app_id=CODE.bundle_id,
    )
    actions.begin(CancelToken())
    assert not actions.run("click_element", {"id": 1}).ok
    assert backend.calls_to("press_element") == []


def test_read_screen_is_refused_on_a_secret_window() -> None:
    backend = FakeBackend(front=NOTES)
    actions = AgentActions(
        backend, Executor(backend, FakeClock(), Config()), APPS, secret_window=True
    )
    actions.begin(CancelToken())
    step = actions.run("read_screen", {})
    assert not step.ok and "key files" in step.text
