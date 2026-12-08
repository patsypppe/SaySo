"""The Settings switch for typing into terminals: off by default, only the owner's own words."""

from dataclasses import replace

import pytest

from sayso.actions.executor import CancelToken, Executor
from sayso.brain.router import RouteContext, route
from sayso.models import Action, ActionName, AppInfo, FocusedField
from sayso.storage.config import Config, load_config
from tests.fakes import FakeBackend, FakeClock
from tests.rig import make_rig
from tests.fakes import RecordingProvider

TERMINAL = AppInfo("Terminal", "com.apple.Terminal")
VSCODE = AppInfo("Code", "com.microsoft.VSCode")
NOTES = AppInfo("Notes", "com.apple.Notes")
ON = Config(allow_terminal_typing=True)
PANE = FocusedField("AXTextArea", "", True, label="Terminal 1, bash")
PASSWORD = FocusedField("AXTextField", "AXSecureTextField", True)
EDITOR_BOX = FocusedField("AXTextArea", "", True, label="Editor")


def context(front: AppInfo, *, on: bool = True) -> RouteContext:
    return RouteContext((TERMINAL, VSCODE, NOTES), {}, (), front_app=front, terminal_typing=on)


def typing(text: str, front: AppInfo, *, spoken: bool = True) -> Action:
    args = {"text": text, "bundle_id": front.bundle_id, "name": front.name}
    return Action(ActionName.TYPE_TEXT, {**args, "spoken": "1"} if spoken else args)


def run(action: Action, backend: FakeBackend, config: Config = ON):  # noqa: ANN201
    return Executor(backend, FakeClock(), config).run(action, CancelToken())


# --- the switch ---


def test_it_is_off_unless_the_owner_turns_it_on(tmp_path) -> None:  # noqa: ANN001
    assert Config().allow_terminal_typing is False
    path = tmp_path / "config.json"
    path.write_text('{"version": 1, "allow_terminal_typing": true}', encoding="utf-8")
    assert load_config(path).config.allow_terminal_typing is True
    path.write_text('{"version": 1}', encoding="utf-8")
    assert load_config(path).config.allow_terminal_typing is False


def test_off_means_a_terminal_is_still_refused() -> None:
    backend = FakeBackend(front=TERMINAL, field=None)
    result = run(typing("ls", TERMINAL), backend, Config())
    assert result.status == "blocked" and backend.calls_to("type_keys") == []


# --- typing: the owner's words only ---


def test_spoken_words_are_typed_into_a_terminal_app() -> None:
    backend = FakeBackend(front=TERMINAL, field=None)
    assert run(typing("ls -la", TERMINAL), backend).status == "sent_unconfirmed"
    assert backend.calls_to("type_keys") == ["ls -la"]
    assert backend.calls_to("press") == []  # no Return


def test_spoken_words_are_typed_into_the_terminal_pane_of_an_editor() -> None:
    backend = FakeBackend(front=VSCODE, field=PANE)
    assert run(typing("git status", VSCODE), backend).status == "sent_unconfirmed"
    assert backend.calls_to("type_keys") == ["git status"]


def test_the_assistant_can_never_type_into_a_terminal() -> None:
    """Its actions carry no "spoken" mark, so the switch does not apply to them."""
    for front, field in ((TERMINAL, None), (VSCODE, PANE)):
        backend = FakeBackend(front=front, field=field)
        result = run(typing("rm -rf x", front, spoken=False), backend)
        assert result.status == "blocked"
        assert backend.calls_to("type_keys") == [] and backend.calls_to("insert_text") == []


def test_a_line_break_in_the_words_is_never_typed() -> None:
    backend = FakeBackend(front=TERMINAL, field=None)
    run(typing("ls\nrm x", TERMINAL), backend)
    assert backend.calls_to("type_keys") == ["ls rm x"]


def test_never_while_a_password_is_asked_for() -> None:
    backend = FakeBackend(front=TERMINAL, field=None, secure=True)
    assert run(typing("hunter2", TERMINAL), backend).status == "blocked"
    assert backend.calls_to("type_keys") == []
    boxed = FakeBackend(front=TERMINAL, field=PASSWORD)
    assert run(typing("hunter2", TERMINAL), boxed).status == "blocked"
    assert boxed.calls_to("type_keys") == []


def test_a_cancel_types_nothing() -> None:
    backend = FakeBackend(front=TERMINAL, field=None)
    token = CancelToken()
    token.cancel()
    assert Executor(backend, FakeClock(), ON).run(typing("ls", TERMINAL), token).status == "cancelled"
    assert backend.calls_to("type_keys") == []


def test_the_front_app_changing_stops_it() -> None:
    backend = FakeBackend(front=NOTES, field=EDITOR_BOX)
    action = typing("ls", TERMINAL)  # meant for Terminal, but Notes is in front
    assert run(action, backend).status == "blocked"
    assert backend.calls_to("type_keys") == [] and backend.calls_to("insert_text") == []


def test_an_ordinary_app_is_typed_into_as_before() -> None:
    backend = FakeBackend(front=NOTES, field=EDITOR_BOX)
    assert run(typing("hello", NOTES), backend).status == "verified"
    assert backend.calls_to("insert_text") == ["hello"]


# --- the words: what the router turns into typing ---


def test_the_router_refuses_a_terminal_when_the_switch_is_off() -> None:
    result = route("type ls in the terminal", context(VSCODE, on=False))
    assert result.status == "unsupported"


def test_the_router_types_what_was_said_without_the_place() -> None:
    result = route("type git status in the terminal", context(VSCODE))
    assert result.status == "matched"
    (action,) = result.actions
    assert action.name is ActionName.TYPE_TEXT
    assert action.args["text"] == "git status" and action.args["spoken"] == "1"


def test_asking_to_run_it_in_the_same_breath_types_nothing() -> None:
    result = route("type ls in the terminal and run it", context(VSCODE))
    assert result.status == "unsupported" and "press enter" in result.reason


def test_nothing_after_removing_the_place_is_not_typed() -> None:
    assert route("type in the terminal", context(VSCODE)).status in ("no_match", "unsupported")


# --- Return: its own words, a terminal only ---


@pytest.mark.parametrize("said", ["press enter", "hit return", "press the enter key", "run it"])
def test_press_enter_in_a_terminal(said: str) -> None:
    result = route(said, context(TERMINAL))
    assert [a.name for a in result.actions] == [ActionName.PRESS_RETURN]


def test_press_enter_is_left_alone_with_the_switch_off_or_in_other_apps() -> None:
    assert route("press enter", context(TERMINAL, on=False)).status == "no_match"
    assert route("press enter", context(NOTES)).status == "no_match"


def press_return(front: AppInfo) -> Action:
    return Action(ActionName.PRESS_RETURN, {"bundle_id": front.bundle_id, "name": front.name})


def test_return_is_pressed_in_a_terminal() -> None:
    backend = FakeBackend(front=TERMINAL, field=None)
    assert run(press_return(TERMINAL), backend).status == "sent_unconfirmed"
    assert [k.key for k in backend.calls_to("press")] == ["return"]


def test_return_is_pressed_in_the_terminal_pane_only() -> None:
    pane = FakeBackend(front=VSCODE, field=PANE)
    assert run(press_return(VSCODE), pane).status == "sent_unconfirmed"
    editor = FakeBackend(front=VSCODE, field=EDITOR_BOX)
    result = run(press_return(VSCODE), editor)
    assert result.status == "blocked" and editor.calls_to("press") == []


def test_return_is_refused_with_the_switch_off_and_in_a_password() -> None:
    off = FakeBackend(front=TERMINAL, field=None)
    assert run(press_return(TERMINAL), off, Config()).status == "blocked"
    assert off.calls_to("press") == []
    secure = FakeBackend(front=TERMINAL, field=None, secure=True)
    assert run(press_return(TERMINAL), secure).status == "blocked"
    box = FakeBackend(front=TERMINAL, field=PASSWORD)
    assert run(press_return(TERMINAL), box).status == "blocked"
    assert secure.calls_to("press") == [] and box.calls_to("press") == []


# --- end to end ---


def test_end_to_end_words_are_typed_and_never_logged(tmp_path) -> None:  # noqa: ANN001
    backend = FakeBackend(front=TERMINAL, running=(TERMINAL,), field=None)
    rig = make_rig(
        tmp_path, provider=RecordingProvider("type sentinelwords"), backend=backend,
        config=replace(ON, listen_mode="hold"),
    )
    rig.hold(1.0)
    rig.background.run_pending()
    rig.actions.run_pending()
    assert backend.calls_to("type_keys") == ["sentinelwords"]
    assert "sentinelwords" not in rig.log_path.read_text(encoding="utf-8")
