from collections.abc import Mapping

import pytest

from sayso.actions.backend_base import BackendError
from sayso.actions.describe import describe, phrase
from sayso.actions.executor import CancelToken, Executor
from sayso.actions.keys import Shortcut, shortcut_for
from sayso.models import Action, ActionName, ActionResult, AppInfo, FocusedField
from sayso.storage.config import Config
from tests.fakes import FakeBackend, FakeClock

CHROME = AppInfo("Google Chrome", "com.google.Chrome")
NOTES = AppInfo("Notes", "com.apple.Notes")
TERMINAL = AppInfo("Terminal", "com.apple.Terminal")
FIELD = FocusedField("AXTextArea", "", True)


def action(kind: ActionName, app: AppInfo | None = None, **extra: str) -> Action:
    args = {} if app is None else {"bundle_id": app.bundle_id, "name": app.name}
    return Action(kind, {**args, **extra})


def run(
    backend: FakeBackend,
    act: Action,
    *,
    clock: FakeClock | None = None,
    token: CancelToken | None = None,
) -> ActionResult:
    return Executor(backend, clock or FakeClock(), Config()).run(act, token or CancelToken())


# --- open and switch ---


@pytest.mark.parametrize("name", [ActionName.OPEN_APP, ActionName.SWITCH_APP])
def test_open_is_verified_once_the_app_is_in_front(name: ActionName) -> None:
    backend = FakeBackend(front=NOTES, polls_to_front=3)
    assert run(backend, action(name, CHROME)) == ActionResult("verified")
    assert backend.changes() == ["activate", "show_window"]


def test_force_front_used_when_activate_is_not_enough() -> None:
    backend = FakeBackend(front=NOTES, running=[CHROME], activate_works=False)
    clock = FakeClock()
    assert run(backend, action(ActionName.OPEN_APP, CHROME), clock=clock).status == "verified"
    assert backend.changes() == ["activate", "force_front", "show_window"]
    assert 1.0 <= clock.monotonic() < 1.2


def test_open_fails_after_the_timeout() -> None:
    backend = FakeBackend(front=NOTES, activate_works=False, force_works=False, dock_shows=False)
    clock = FakeClock()
    result = run(backend, action(ActionName.OPEN_APP, CHROME), clock=clock)
    assert (result.status, result.reason) == ("failed", "Google Chrome did not come to the front.")
    assert 10.0 <= clock.monotonic() < 10.2


# --- quit ---


def test_quit_is_verified_when_the_app_is_gone() -> None:
    backend = FakeBackend(running=[NOTES])
    assert run(backend, action(ActionName.QUIT_APP, NOTES)) == ActionResult("verified")
    assert backend.changes() == ["quit"]


def test_quit_of_an_app_that_stays_is_unconfirmed() -> None:
    backend = FakeBackend(running=[NOTES], quits=False)
    clock = FakeClock()
    result = run(backend, action(ActionName.QUIT_APP, NOTES), clock=clock)
    assert result.status == "sent_unconfirmed"
    assert "unsaved work" in result.reason
    assert 5.0 <= clock.monotonic() < 5.2


def test_quit_of_an_app_that_is_not_running() -> None:
    backend = FakeBackend()
    result = run(backend, action(ActionName.QUIT_APP, NOTES))
    assert (result.status, result.reason) == ("failed", "Notes is not running.")
    assert backend.changes() == []


def test_quit_refuses_finder() -> None:
    finder = AppInfo("Finder", "com.apple.finder")
    backend = FakeBackend(running=[finder])
    assert run(backend, action(ActionName.QUIT_APP, finder)).status == "blocked"
    assert backend.changes() == []


# --- sites and search ---


def test_site_is_opened_and_unconfirmed() -> None:
    backend = FakeBackend()
    act = action(ActionName.OPEN_SITE, url="https://www.youtube.com", name="youtube")
    assert run(backend, act).status == "sent_unconfirmed"
    assert backend.calls_to("open_url") == ["https://www.youtube.com"]


def test_search_url_is_quoted() -> None:
    backend = FakeBackend()
    run(backend, action(ActionName.SEARCH_GOOGLE, query="a b & c#d"))
    assert backend.calls_to("open_url") == ["https://www.google.com/search?q=a+b+%26+c%23d"]


def test_unsafe_site_url_is_blocked() -> None:
    backend = FakeBackend()
    act = action(ActionName.OPEN_SITE, url="file:///etc/passwd", name="x")
    assert run(backend, act).status == "blocked"
    assert backend.changes() == []


# --- tabs ---


def test_tab_action_brings_the_browser_forward_then_presses() -> None:
    backend = FakeBackend(front=NOTES, running=[CHROME])
    assert run(backend, action(ActionName.NEW_TAB, CHROME)).status == "sent_unconfirmed"
    assert backend.changes() == ["activate", "show_window", "press"]
    assert backend.calls_to("press") == [Shortcut("t", ("command",))]


def test_new_tab_on_a_closed_browser_only_launches_it() -> None:
    backend = FakeBackend(front=NOTES, control=False)
    assert run(backend, action(ActionName.NEW_TAB, CHROME)) == ActionResult("verified")
    assert backend.changes() == ["activate", "show_window"]


def test_other_tab_action_on_a_closed_browser_does_nothing() -> None:
    backend = FakeBackend(front=NOTES)
    result = run(backend, action(ActionName.NEXT_TAB, CHROME))
    assert (result.status, result.reason) == ("failed", "Google Chrome is not running.")
    assert backend.changes() == []


def test_front_app_change_before_press_blocks() -> None:
    backend = FakeBackend(
        front=NOTES,
        running=[CHROME],
        front_sequence=[CHROME],
        activate_works=False,
        force_works=False,
    )
    result = run(backend, action(ActionName.NEXT_TAB, CHROME))
    assert result.status == "blocked"
    assert backend.calls_to("press") == []


@pytest.mark.parametrize(
    ("name", "extra", "expected"),
    [
        (ActionName.NEW_TAB, {}, Shortcut("t", ("command",))),
        (ActionName.NEXT_TAB, {}, Shortcut("tab", ("control",))),
        (ActionName.PREVIOUS_TAB, {}, Shortcut("tab", ("control", "shift"))),
        (ActionName.SELECT_TAB, {"number": "3"}, Shortcut("3", ("command",))),
        (ActionName.LAST_TAB, {}, Shortcut("9", ("command",))),
        (ActionName.CLOSE_TAB, {}, Shortcut("w", ("command",))),
        (ActionName.REOPEN_TAB, {}, Shortcut("t", ("command", "shift"))),
    ],
)
def test_shortcut_for_every_tab_action(
    name: ActionName, extra: Mapping[str, str], expected: Shortcut
) -> None:
    assert shortcut_for(action(name, CHROME, **extra)) == expected


# --- scroll ---


@pytest.mark.parametrize(("direction", "pixels"), [("down", 500), ("up", -500)])
def test_scroll(direction: str, pixels: int) -> None:
    backend = FakeBackend()
    result = run(backend, action(ActionName.SCROLL, direction=direction))
    assert result.status == "sent_unconfirmed"
    assert backend.calls_to("scroll") == [pixels]


# --- typing ---


def typing(text: str = "hello", app: AppInfo = NOTES) -> Action:
    return action(ActionName.TYPE_TEXT, app, text=text)


def test_type_inserts_sanitized_text_and_is_verified() -> None:
    backend = FakeBackend(front=NOTES, field=FIELD)
    assert run(backend, typing("a\nb\x00")) == ActionResult("verified")
    assert backend.calls_to("insert_text") == ["a b"]


def test_unconfirmed_insert_is_not_retried() -> None:
    backend = FakeBackend(front=NOTES, field=FIELD, insert_ok=False)
    assert run(backend, typing()).status == "sent_unconfirmed"
    assert backend.calls_to("insert_text") == ["hello"]


@pytest.mark.parametrize(
    "backend",
    [
        FakeBackend(front=TERMINAL, field=FIELD),
        FakeBackend(front=NOTES, field=FocusedField("AXTextField", "AXSecureTextField", True)),
        FakeBackend(front=NOTES, field=FIELD, secure=True),
        FakeBackend(front=NOTES, field=None),
        FakeBackend(front=None, field=FIELD),
    ],
    ids=["terminal", "secure-field", "secure-input", "no-field", "no-front-app"],
)
def test_terminal_secure_field_and_secure_input_never_insert(backend: FakeBackend) -> None:
    app = TERMINAL if backend.front_app() == TERMINAL else NOTES
    assert run(backend, typing(app=app)).status == "blocked"
    assert backend.calls_to("insert_text") == []


def test_front_change_between_field_lookup_and_insert_blocks() -> None:
    backend = FakeBackend(front=CHROME, field=FIELD, front_sequence=[NOTES])
    assert run(backend, typing()).status == "blocked"
    assert backend.calls_to("insert_text") == []


def test_nothing_left_after_sanitizing_is_blocked() -> None:
    backend = FakeBackend(front=NOTES, field=FIELD)
    assert run(backend, typing("\x00\u202e")).status == "blocked"
    assert backend.calls_to("insert_text") == []


# --- permission, errors, cancellation ---


@pytest.mark.parametrize(
    "act",
    [action(ActionName.NEXT_TAB, CHROME), action(ActionName.SCROLL, direction="up"), typing()],
)
def test_no_accessibility_blocks_keys_scroll_and_typing(act: Action) -> None:
    backend = FakeBackend(front=NOTES, running=[CHROME], field=FIELD, control=False)
    result = run(backend, act)
    assert (result.status, result.reason) == ("blocked", "Allow Accessibility in Permissions.")
    assert backend.changes() == []


def test_no_accessibility_still_opens_apps() -> None:
    backend = FakeBackend(control=False)
    assert run(backend, action(ActionName.OPEN_APP, CHROME)).status == "verified"


def test_backend_error_is_failed() -> None:
    backend = FakeBackend(errors={"activate": BackendError("SECRET detail")})
    result = run(backend, action(ActionName.OPEN_APP, CHROME))
    assert result.status == "failed"
    assert "SECRET" not in result.reason


def test_cancelled_token_does_nothing_at_all() -> None:
    backend = FakeBackend(front=NOTES, running=[CHROME])
    token = CancelToken()
    token.cancel()
    assert run(backend, action(ActionName.NEW_TAB, CHROME), token=token).status == "cancelled"
    assert backend.changes() == [] and not token.acted


class CancellingClock(FakeClock):
    """Cancels the token during the third sleep, like a new press mid-wait."""

    def __init__(self, token: CancelToken) -> None:
        super().__init__()
        self.token = token
        self.sleeps = 0

    def sleep(self, seconds: float) -> None:
        super().sleep(seconds)
        self.sleeps += 1
        if self.sleeps == 3:
            self.token.cancel()


def test_cancel_while_waiting_stops_within_one_poll_and_sends_nothing() -> None:
    backend = FakeBackend(front=NOTES, running=[CHROME], activate_works=False, force_works=False)
    token = CancelToken()
    clock = CancellingClock(token)
    result = run(backend, action(ActionName.NEXT_TAB, CHROME), clock=clock, token=token)
    assert result.status == "cancelled"
    assert clock.sleeps == 3
    assert backend.changes() == ["activate"]
    assert token.acted


# --- wording ---


def test_describe_names_the_app() -> None:
    assert describe(action(ActionName.OPEN_APP, CHROME), ActionResult("verified")) == (
        "Opened Google Chrome."
    )
    assert describe(action(ActionName.NEW_TAB, CHROME), ActionResult("sent_unconfirmed")) == (
        "Pressed: new tab in Google Chrome."
    )
    failed = ActionResult("failed", "Notes is not running.")
    assert describe(action(ActionName.QUIT_APP, NOTES), failed) == "Notes is not running."


def test_describe_never_includes_typed_text_or_query() -> None:
    for act in (typing("SENTINEL"), action(ActionName.SEARCH_GOOGLE, query="SENTINEL")):
        for status in ("verified", "sent_unconfirmed"):
            assert "SENTINEL" not in describe(act, ActionResult(status))
        assert "SENTINEL" not in phrase(act)


@pytest.mark.parametrize("name", list(ActionName))
def test_every_action_has_wording(name: ActionName) -> None:
    act = action(
        name, CHROME, number="2", direction="up", text="t", query="q", url="https://a.b",
        to="a@b.com", field="subject",
    )
    for status in ("verified", "sent_unconfirmed"):
        assert describe(act, ActionResult(status)).endswith(".")
