"""Mail drafts and fields on a pretend Mac: routing, the executor's checks, the send key."""

from dataclasses import replace

import pytest

from sayso.actions.executor import CancelToken, Executor
from sayso.actions.keys import Shortcut, send_shortcut
from sayso.brain.router import RouteContext, command_kind, route
from sayso.models import Action, ActionName, AppInfo, FocusedField, FrontDetails, Screen, ScreenElement
from sayso.storage.config import Config, Site
from tests.fakes import FakeBackend, FakeClock

CHROME = AppInfo("Google Chrome", "com.google.Chrome")
MAIL = AppInfo("Mail", "com.apple.mail")
OUTLOOK = AppInfo("Microsoft Outlook", "com.microsoft.Outlook")
TERMINAL = AppInfo("Terminal", "com.apple.Terminal")
GMAIL = Site("gmail", ("gmail",), "https://mail.google.com")
FIELD = FocusedField("AXTextField", "Subject", True)


def context(config: Config | None = None, **extra: object) -> RouteContext:
    config = config or Config()
    return RouteContext((CHROME, MAIL), config.aliases, config.sites, front_app=CHROME, **extra)  # type: ignore[arg-type]


def screen(*rows: tuple[str, str]) -> Screen:
    return Screen("Compose", tuple(ScreenElement(role, label, "", handle=label) for role, label in rows))


def run(action: Action, backend: FakeBackend, config: Config | None = None):
    return Executor(backend, FakeClock(), config or Config()).run(action, CancelToken())


# --- routing ---


def test_a_spoken_draft_routes_to_compose_mail() -> None:
    routed = route("email to pranavpat401 at gmail dot com subject is test mail body hello", context())
    (action,) = routed.actions
    assert action.name is ActionName.COMPOSE_MAIL
    assert dict(action.args) == {"to": "pranavpat401@gmail.com", "subject": "test mail", "body": "hello"}


def test_no_saved_gmail_means_no_draft_route() -> None:
    config = Config(sites=())
    assert route("email to a@b.com subject hi", context(config)).status == "no_match"


def test_a_field_phrase_routes_to_fill_field() -> None:
    (action,) = route("Subject is test mail", context()).actions
    assert action.name is ActionName.FILL_FIELD and dict(action.args) == {"field": "subject", "text": "test mail"}


def test_typing_still_wins_over_a_field_word() -> None:
    (action,) = route("type subject is hello", context()).actions
    assert action.name is ActionName.TYPE_TEXT


def test_mail_phrases_hold_free_text_so_the_pause_is_long() -> None:
    assert command_kind("subject is test mail", context()) == "literal"
    assert command_kind("email to a@b.com subject hi", context()) == "literal"


# --- the draft ---


def test_compose_mail_opens_one_gmail_link_and_never_sends() -> None:
    backend = FakeBackend(front=CHROME, default_browser=CHROME)
    result = run(Action(ActionName.COMPOSE_MAIL, {"to": "a@b.com", "subject": "hi", "body": "yo"}), backend)
    assert result.status == "sent_unconfirmed"
    (url,) = backend.calls_to("open_url")
    assert str(url).startswith("https://mail.google.com/mail/?view=cm&fs=1&to=a%40b.com&su=hi&body=yo")
    assert backend.calls_to("press") == [] and backend.calls_to("insert_text") == []


def test_compose_mail_needs_a_real_address() -> None:
    backend = FakeBackend(front=CHROME, default_browser=CHROME)
    result = run(Action(ActionName.COMPOSE_MAIL, {"to": "not an address"}), backend)
    assert result.status == "blocked" and backend.calls_to("open_url") == []


def test_compose_mail_obeys_only_saved_sites() -> None:
    backend = FakeBackend(front=CHROME, default_browser=CHROME)
    config = Config(sites=(), saved_sites_only=True)
    result = run(Action(ActionName.COMPOSE_MAIL, {"to": "a@b.com"}), backend, config)
    assert result.status == "blocked" and backend.calls_to("open_url") == []


# --- a field ---


def fill(field: str, text: str) -> Action:
    return Action(ActionName.FILL_FIELD, {"field": field, "text": text})


def test_fill_field_focuses_the_labelled_field_then_types() -> None:
    backend = FakeBackend(
        front=CHROME, field=FIELD,
        screen=screen(("AXTextField", "Subject"), ("AXTextArea", "Message Body")),
    )
    assert run(fill("subject", "test mail"), backend).status == "verified"
    assert [name for name, _ in backend.calls] == ["press_element", "press", "insert_text"]
    assert backend.calls_to("press_element") == ["Subject"] and backend.calls_to("insert_text") == ["test mail"]


def test_fill_body_uses_the_message_body_field() -> None:
    backend = FakeBackend(
        front=CHROME, field=FocusedField("AXTextArea", "Message Body", True),
        screen=screen(("AXTextField", "Subject"), ("AXTextArea", "Message Body")),
    )
    run(fill("body", "hello"), backend)
    assert backend.calls_to("press_element") == ["Message Body"]


def test_fill_cc_turns_spoken_words_into_an_address() -> None:
    backend = FakeBackend(front=CHROME, field=FocusedField("AXTextField", "Cc", True), screen=screen(("AXTextField", "Cc")))
    run(fill("cc", "sam at example dot com"), backend)
    assert backend.calls_to("insert_text") == ["sam@example.com"]


def test_fill_cc_with_a_non_address_types_nothing() -> None:
    backend = FakeBackend(front=CHROME, field=FIELD, screen=screen(("AXTextField", "Cc")))
    assert run(fill("cc", "sam"), backend).status == "blocked"
    assert backend.calls == []


def test_no_such_field_types_nothing() -> None:
    backend = FakeBackend(front=CHROME, field=FIELD, screen=screen(("AXTextField", "Search")))
    result = run(fill("subject", "x"), backend)
    assert result.status == "failed" and "Subject" in result.reason and backend.calls == []


def test_two_matching_fields_type_nothing() -> None:
    backend = FakeBackend(front=CHROME, field=FIELD, screen=screen(("AXTextField", "Subject"), ("AXTextField", "Subject")))
    assert run(fill("subject", "x"), backend).status == "failed" and backend.calls == []


def test_fill_field_respects_the_screen_reading_switch() -> None:
    backend = FakeBackend(front=CHROME, field=FIELD, screen=screen(("AXTextField", "Subject")))
    result = run(fill("subject", "x"), backend, Config(screen_reading=False))
    assert result.status == "blocked" and backend.calls == []


def test_fill_field_never_works_in_a_terminal_or_secure_input() -> None:
    backend = FakeBackend(front=TERMINAL, field=FIELD, screen=screen(("AXTextField", "Subject")))
    assert run(fill("subject", "x"), backend).status == "blocked" and backend.calls == []
    secure = FakeBackend(front=CHROME, field=FIELD, secure=True, screen=screen(("AXTextField", "Subject")))
    assert run(fill("subject", "x"), secure).status == "blocked" and secure.calls_to("insert_text") == []


def test_fill_field_stops_when_cancelled() -> None:
    backend = FakeBackend(front=CHROME, field=FIELD, screen=screen(("AXTextField", "Subject")))
    token = CancelToken()
    token.cancel()
    result = Executor(backend, FakeClock(), Config()).run(fill("subject", "x"), token)
    assert result.status == "cancelled" and backend.calls == []


# --- the send key ---


@pytest.mark.parametrize(
    ("app", "title", "shortcut"),
    [
        (CHROME, "Compose Mail - me@x.com - Gmail", Shortcut("return", ("command",))),
        (CHROME, "Inbox (3) - me@x.com - Gmail", Shortcut("return", ("command",))),
        (CHROME, "Claude", Shortcut("return")),
        (MAIL, "New Message", Shortcut("d", ("command", "shift"))),
        (OUTLOOK, "Untitled", Shortcut("return", ("command",))),
        (None, "", Shortcut("return")),
    ],
)
def test_send_key_depends_on_the_app(app: AppInfo | None, title: str, shortcut: Shortcut) -> None:
    assert send_shortcut(app.bundle_id if app else "", title) == shortcut


def test_send_it_in_gmail_presses_command_return() -> None:
    backend = FakeBackend(
        front=CHROME, field=FocusedField("AXTextArea", "Message Body", True),
        details=FrontDetails("Compose Mail - me@x.com - Gmail"),
    )
    action = Action(ActionName.SEND, {"bundle_id": CHROME.bundle_id, "name": CHROME.name})
    run(action, backend)
    (pressed,) = backend.calls_to("press")
    assert pressed == Shortcut("return", ("command",))


def test_wording_never_includes_the_subject_or_body() -> None:
    from sayso.actions.describe import describe, phrase
    from sayso.models import ActionResult

    draft = Action(ActionName.COMPOSE_MAIL, {"to": "a@b.com", "subject": "SENTINEL", "body": "SENTINEL"})
    filled = Action(ActionName.FILL_FIELD, {"field": "subject", "text": "SENTINEL"})
    for action in (draft, filled):
        assert "SENTINEL" not in phrase(action)
        assert "SENTINEL" not in describe(action, ActionResult("verified"))
