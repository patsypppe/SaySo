"""Mail fixes from the review: addresses that stop where they end, corrections that replace,
and fields found even when the window is crowded."""

import pytest

from sayso.actions.ax_tree import screen_elements
from sayso.actions.executor import CancelToken, Executor
from sayso.brain.mail import Draft, Fill, find_draft, find_fill
from sayso.brain.router import RouteContext, route
from sayso.models import Action, ActionName, AppInfo, FocusedField, Screen, ScreenElement
from sayso.storage.config import Config, Site
from tests.fakes import FakeBackend, FakeClock

CHROME = AppInfo("Google Chrome", "com.google.Chrome")
WORD = AppInfo("Microsoft Word", "com.microsoft.Word")
MAIL = AppInfo("Mail", "com.apple.mail")
GMAIL = Site("gmail", ("gmail",), "https://mail.google.com")


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("email sam at gmail dot com subject lunch body see you at one",
         Draft("sam@gmail.com", "lunch", "see you at one")),
        ("write an email to sam at gmail dot com about lunch", Draft("sam@gmail.com", "lunch", "")),
        ("email for john at at gmail dot com", Draft("john@gmail.com")),
        ("email to sam at gmail dot com subject the message from yesterday body hi",
         Draft("sam@gmail.com", "the message from yesterday", "hi")),
        ("send an email to pranav one two three at gmail dot com", Draft("pranav123@gmail.com")),
        ("email to sam@gmail.com subject hi", Draft("sam@gmail.com", "hi", "")),
        ("email to sam at gmail dot com the content is hello", Draft("sam@gmail.com", "", "hello")),
        ("email to anna dot lee at example dot co dot uk subject hi",
         Draft("anna.lee@example.co.uk", "hi", "")),
    ],
)
def test_drafts_are_understood_and_the_address_ends_where_it_ends(said: str, expected: Draft) -> None:
    assert find_draft(said) == expected


@pytest.mark.parametrize("said", ["email sam", "email to the team about lunch", "mail is slow today"])
def test_no_address_means_no_draft(said: str) -> None:
    assert find_draft(said) is None


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("subject is test mail", Fill("subject", "test mail")),
        ("no the subject is test mail", Fill("subject", "test mail")),
        ("let the subject be lunch plans", Fill("subject", "lunch plans")),
        ("change the subject to dinner", Fill("subject", "dinner")),
        ("the content is hello there", Fill("body", "hello there")),
        ("the message is hi", Fill("body", "hi")),
        ("make the body say see you soon", Fill("body", "see you soon")),
        ("actually the body is thanks", Fill("body", "thanks")),
        ("cc sam at gmail dot com", Fill("cc", "sam at gmail dot com")),
    ],
)
def test_corrections_and_other_phrasings_fill_a_field(said: str, expected: Fill) -> None:
    assert find_fill(said) == expected


@pytest.mark.parametrize("said", ["message sam hello", "text me later", "content marketing plan"])
def test_ordinary_sentences_are_not_field_fills(said: str) -> None:
    assert find_fill(said) is None


def context(front: AppInfo) -> RouteContext:
    config = Config()
    return RouteContext((CHROME, WORD, MAIL), config.aliases, (GMAIL,), front_app=front)


@pytest.mark.parametrize("front", [CHROME, MAIL])
def test_a_fill_routes_only_where_mail_could_be_open(front: AppInfo) -> None:
    assert route("subject is test", context(front)).status == "matched"


def test_in_word_a_phrase_with_subject_in_it_is_left_alone() -> None:
    assert route("subject to change", context(WORD)).status == "no_match"


# --- a correction replaces the old text ---


def screen(*rows: tuple[str, str]) -> Screen:
    return Screen("Compose", tuple(ScreenElement(role, label, "", handle=label) for role, label in rows))


def fill(backend: FakeBackend, text: str = "dinner"):
    action = Action(ActionName.FILL_FIELD, {"field": "subject", "text": text})
    return Executor(backend, FakeClock(), Config()).run(action, CancelToken())


def test_the_field_is_emptied_before_the_words_go_in_so_a_correction_replaces() -> None:
    backend = FakeBackend(
        front=CHROME, screen=screen(("AXTextField", "Subject")),
        field=FocusedField("AXTextField", "Subject", True),
    )
    assert fill(backend).status == "verified"
    kinds = [name for name, _ in backend.calls if name in ("press", "insert_text")]
    assert kinds == ["press", "insert_text"]
    (select_all,) = backend.calls_to("press")
    assert (select_all.key, select_all.modifiers) == ("a", ("command",))


def test_nothing_is_selected_when_the_field_check_fails() -> None:
    backend = FakeBackend(
        front=CHROME, screen=screen(("AXTextField", "Subject")),
        field=FocusedField("AXTextField", "Subject", True, ), secure=True,
    )
    assert fill(backend).status == "blocked"
    assert backend.calls_to("press") == []


# --- fields are found past the first hundred elements ---


class Node:
    def __init__(self, role: str, label: str = "", *children: "Node") -> None:
        self.role, self.label, self.children = role, label, children


def attribute(node: Node, name: str) -> object:
    return {"AXRole": node.role, "AXTitle": node.label, "AXChildren": node.children}.get(name)


def test_a_subject_field_after_many_rows_is_still_found() -> None:
    rows = tuple(Node("AXStaticText", f"Row {n}") for n in range(300))
    window = Node("AXWindow", "", *rows, Node("AXTextField", "Subject"), Node("AXTextArea", "Message Body"))
    everything = screen_elements(window, attribute, deadline=lambda: False)
    fields = screen_elements(window, attribute, deadline=lambda: False, only=("AXTextField", "AXTextArea"))
    assert not any(e.label == "Subject" for e in everything)  # the plain read stops at 100
    assert [e.label for e in fields] == ["Subject", "Message Body"]
