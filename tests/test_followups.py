"""Short follow-ups run at once, with no model: send it, undo, go back, never mind."""

import pytest

from sayso.actions.executor import CancelToken, Executor
from sayso.brain.followups import is_other_one, wants_nothing
from sayso.brain.memory import Turn
from sayso.brain.router import RouteContext, route
from sayso.models import Action, ActionName, AppInfo, FocusedField
from sayso.storage.config import Config
from tests.fakes import FakeBackend, FakeClock

CLAUDE = AppInfo("Claude", "com.anthropic.claudefordesktop")
CHROME = AppInfo("Google Chrome", "com.google.Chrome")
NOTES = AppInfo("Notes", "com.apple.Notes")
VSCODE = AppInfo("Visual Studio Code", "com.microsoft.VSCode")
TERMINAL = AppInfo("Terminal", "com.apple.Terminal")
TEXT = FocusedField("AXTextArea", "", True)


def turn(app: AppInfo = CLAUDE, *, typed: bool = True, ok: bool = True, at: float = 0.0) -> Turn:
    return Turn("type hello", app.name, ("typing",), ok, at, app_id=app.bundle_id, typed=typed)


def context(front: AppInfo | None, last: Turn | None = None) -> RouteContext:
    return RouteContext(
        (CLAUDE, CHROME, NOTES, VSCODE), Config().aliases, Config().sites, front_app=front, last=last
    )


def names(words: str, front: AppInfo | None, last: Turn | None = None) -> list[ActionName]:
    return [a.name for a in route(words, context(front, last)).actions]


@pytest.mark.parametrize("words", ["send it", "Send that.", "send", "press enter", "hit return", "submit"])
def test_send_it_presses_return_in_the_app_that_was_typed_in(words: str) -> None:
    result = route(words, context(CLAUDE, turn()))
    assert [a.name for a in result.actions] == [ActionName.SEND]
    assert result.actions[0].args["bundle_id"] == CLAUDE.bundle_id


def test_send_it_with_another_app_in_front_goes_to_the_assistant() -> None:
    assert route("send it", context(CHROME, turn(CLAUDE))).status == "no_match"


def test_send_it_without_earlier_typing_goes_to_the_assistant() -> None:
    assert route("send it", context(CLAUDE, turn(typed=False))).status == "no_match"
    assert route("send it", context(CLAUDE, None)).status == "no_match"


def test_send_it_after_a_failed_typing_goes_to_the_assistant() -> None:
    assert route("send it", context(CLAUDE, turn(ok=False))).status == "no_match"


def test_undo_and_redo_use_the_front_app() -> None:
    assert names("undo that", NOTES) == [ActionName.UNDO]
    assert names("redo", NOTES) == [ActionName.REDO]
    assert route("undo", context(None)).status == "no_match"


def test_go_back_only_in_a_browser() -> None:
    assert names("go back", CHROME) == [ActionName.GO_BACK]
    assert names("forward", CHROME) == [ActionName.GO_FORWARD]
    assert route("go back", context(VSCODE)).status == "no_match"


def test_save_in_the_front_app() -> None:
    assert names("save it", NOTES) == [ActionName.SAVE]


@pytest.mark.parametrize(
    "words",
    ["never mind", "Cancel.", "forget it", "scratch that",
     "Let's open the file as gmail.ca U No Cancel cancel this", "stop"],
)
def test_cancel_alone_and_at_the_end_does_nothing(words: str) -> None:
    assert wants_nothing(words)


@pytest.mark.parametrize("words", ["type cancel the meeting", "open notes", "cancel the subscription page"])
def test_cancel_in_the_middle_is_not_cancel(words: str) -> None:
    assert not wants_nothing(words)


@pytest.mark.parametrize("words", ["the other one", "no the other one", "The other one."])
def test_the_other_one(words: str) -> None:
    assert is_other_one(words)


def executor(front: AppInfo, field: FocusedField | None = TEXT) -> tuple[Executor, FakeBackend]:
    backend = FakeBackend(front=front, field=field)
    return Executor(backend, FakeClock(), Config()), backend


def action(name: ActionName, app: AppInfo) -> Action:
    return Action(name, {"bundle_id": app.bundle_id, "name": app.name})


def test_front_keys_press_the_shortcut() -> None:
    run, backend = executor(CLAUDE)
    assert run.run(action(ActionName.SEND, CLAUDE), CancelToken()).status == "sent_unconfirmed"
    assert backend.calls_to("press")[0].key == "return"
    run, backend = executor(NOTES)
    run.run(action(ActionName.UNDO, NOTES), CancelToken())
    assert (backend.calls_to("press")[0].key, backend.calls_to("press")[0].modifiers) == ("z", ("command",))


def test_front_keys_refused_in_terminal() -> None:
    run, backend = executor(TERMINAL)
    assert run.run(action(ActionName.SEND, TERMINAL), CancelToken()).status == "blocked"
    assert backend.calls_to("press") == []


def test_front_keys_refused_in_secure_field() -> None:
    secret = FocusedField("AXTextField", "AXSecureTextField", True)
    run, backend = executor(CLAUDE, secret)
    assert run.run(action(ActionName.SEND, CLAUDE), CancelToken()).status == "blocked"
    assert backend.calls_to("press") == []


def test_front_keys_refused_when_front_changed() -> None:
    run, backend = executor(CHROME)
    assert run.run(action(ActionName.SEND, CLAUDE), CancelToken()).status == "blocked"
    assert backend.calls_to("press") == []
    assert backend.calls_to("activate") == []


def test_front_keys_respect_cancel() -> None:
    run, backend = executor(CLAUDE)
    token = CancelToken()
    token.cancel()
    assert run.run(action(ActionName.SEND, CLAUDE), token).status == "cancelled"
    assert backend.calls_to("press") == []


def test_front_keys_respect_the_owners_switch() -> None:
    backend = FakeBackend(front=CLAUDE, field=TEXT)
    run = Executor(backend, FakeClock(), Config(blocked_apps=(CLAUDE.bundle_id,)))
    assert run.run(action(ActionName.SEND, CLAUDE), CancelToken()).status == "blocked"
