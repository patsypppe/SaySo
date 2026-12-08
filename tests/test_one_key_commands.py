"""Everyday one-key commands are understood without the assistant, and obey the key rules."""

import pytest

from sayso.actions.executor import CancelToken, Executor
from sayso.brain.router import RouteContext, route
from sayso.models import Action, ActionName, AppInfo, FocusedField
from sayso.storage.config import Config
from tests.fakes import FakeBackend, FakeClock

NOTES = AppInfo("Notes", "com.apple.Notes")
CHROME = AppInfo("Google Chrome", "com.google.Chrome")
COMET = AppInfo("Comet", "ai.perplexity.comet")
TERMINAL = AppInfo("Terminal", "com.apple.Terminal")
TEXT = FocusedField("AXTextArea", "", True)


def names(said: str, front: AppInfo = NOTES) -> list[ActionName]:
    context = RouteContext((NOTES, CHROME, COMET), Config().aliases, Config().sites, front_app=front)
    return [a.name for a in route(said, context).actions]


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("copy", ActionName.COPY),
        ("copy that", ActionName.COPY),
        ("cut it", ActionName.CUT),
        ("paste", ActionName.PASTE),
        ("paste it here", ActionName.PASTE),
        ("select all", ActionName.SELECT_ALL),
        ("select everything", ActionName.SELECT_ALL),
        ("find on this page", ActionName.FIND),
        ("zoom in", ActionName.ZOOM_IN),
        ("zoom out", ActionName.ZOOM_OUT),
        ("close the window", ActionName.CLOSE_WINDOW),
        ("close window", ActionName.CLOSE_WINDOW),
        ("new window", ActionName.NEW_WINDOW),
        ("new line", ActionName.NEW_LINE),
        ("next line", ActionName.NEW_LINE),
    ],
)
def test_these_phrases_are_one_key_commands(said: str, expected: ActionName) -> None:
    assert names(said) == [expected]


@pytest.mark.parametrize("said", ["refresh", "reload the page", "reload", "refresh this page"])
def test_reload_is_a_browser_command_only(said: str) -> None:
    assert names(said, CHROME) == [ActionName.RELOAD]
    assert names(said, COMET) == [ActionName.RELOAD]
    assert names(said, NOTES) == []


def test_without_a_front_app_nothing_is_guessed() -> None:
    context = RouteContext((NOTES,), Config().aliases, Config().sites, front_app=None)
    assert route("copy", context).status == "no_match"


@pytest.mark.parametrize(
    ("said", "times"),
    [("undo", None), ("undo undo", "2"), ("undo twice", "2"), ("undo three times", "3"),
     ("undo 4 times", "4"), ("undo the whole thing", None), ("undo what you did", None)],
)
def test_undo_can_be_repeated(said: str, times: str | None) -> None:
    context = RouteContext((NOTES,), Config().aliases, Config().sites, front_app=NOTES)
    result = route(said, context)
    assert [a.name for a in result.actions] == [ActionName.UNDO]
    assert result.actions[0].args.get("times") == times


def press(backend: FakeBackend, name: ActionName, app: AppInfo, **args: str) -> str:
    action = Action(name, {"bundle_id": app.bundle_id, "name": app.name, **args})
    return Executor(backend, FakeClock(), Config()).run(action, CancelToken()).status


@pytest.mark.parametrize(
    ("name", "key", "mods"),
    [
        (ActionName.COPY, "c", {"command"}),
        (ActionName.PASTE, "v", {"command"}),
        (ActionName.SELECT_ALL, "a", {"command"}),
        (ActionName.NEW_LINE, "return", {"shift"}),
        (ActionName.ZOOM_IN, "=", {"command"}),
        (ActionName.NEW_WINDOW, "n", {"command"}),
    ],
)
def test_each_command_presses_its_key(name: ActionName, key: str, mods: set[str]) -> None:
    backend = FakeBackend(front=NOTES, field=TEXT)
    assert press(backend, name, NOTES) == "sent_unconfirmed"
    (pressed,) = backend.calls_to("press")
    assert pressed.key == key and set(pressed.modifiers) == mods


def test_a_new_line_is_shift_return_so_it_can_never_send() -> None:
    backend = FakeBackend(front=NOTES, field=TEXT)
    press(backend, ActionName.NEW_LINE, NOTES)
    (pressed,) = backend.calls_to("press")
    assert pressed.modifiers == ("shift",)


def test_close_window_in_a_browser_keeps_the_other_tabs() -> None:
    backend = FakeBackend(front=CHROME, field=TEXT)
    press(backend, ActionName.CLOSE_WINDOW, CHROME)
    (pressed,) = backend.calls_to("press")
    assert (pressed.key, set(pressed.modifiers)) == ("w", {"command", "shift"})


def test_close_window_elsewhere_is_command_w() -> None:
    backend = FakeBackend(front=NOTES, field=TEXT)
    press(backend, ActionName.CLOSE_WINDOW, NOTES)
    (pressed,) = backend.calls_to("press")
    assert (pressed.key, set(pressed.modifiers)) == ("w", {"command"})


@pytest.mark.parametrize("name", [ActionName.PASTE, ActionName.COPY, ActionName.NEW_LINE])
def test_the_key_rules_still_apply(name: ActionName) -> None:
    terminal = FakeBackend(front=TERMINAL, field=TEXT)
    secure = FakeBackend(front=NOTES, field=TEXT, secure=True)
    assert press(terminal, name, TERMINAL) == "blocked"
    assert press(secure, name, NOTES) == "blocked"
    assert terminal.calls_to("press") == [] and secure.calls_to("press") == []


def test_undo_presses_command_z_that_many_times_up_to_five() -> None:
    three, many = FakeBackend(front=NOTES, field=TEXT), FakeBackend(front=NOTES, field=TEXT)
    press(three, ActionName.UNDO, NOTES, times="3")
    press(many, ActionName.UNDO, NOTES, times="40")
    assert len(three.calls_to("press")) == 3 and len(many.calls_to("press")) == 5


def test_a_bad_count_is_one_undo() -> None:
    backend = FakeBackend(front=NOTES, field=TEXT)
    press(backend, ActionName.UNDO, NOTES, times="lots")
    assert len(backend.calls_to("press")) == 1


def test_the_other_browsers_count_as_browsers() -> None:
    from sayso.safety import BROWSER_IDS

    for bundle_id in ("ai.perplexity.comet", "company.thebrowser.Browser", "com.brave.Browser"):
        assert bundle_id in BROWSER_IDS
