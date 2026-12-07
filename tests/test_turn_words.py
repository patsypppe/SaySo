import pytest

from sayso.brain.router import RouteContext, command_kind
from sayso.models import AppInfo
from sayso.storage.config import Config, Folder
from sayso.voice.turn_words import WordsKind, classify

APPS = (
    AppInfo("Google Chrome", "com.google.Chrome"),
    AppInfo("Notes", "com.apple.Notes"),
    AppInfo("Back To The", "com.example.hanging"),
)
CONTEXT = RouteContext(APPS, Config().aliases, Config().sites, folders=(Folder("Projects", "/p"),))


@pytest.mark.parametrize(
    ("words", "kind"),
    [
        ("new tab", "fixed"), ("Scroll down.", "fixed"), ("open chrome", "fixed"),
        ("third tab", "fixed"), ("open projects folder", "fixed"), ("open youtube", "fixed"),
        ("new tab in chrome", "fixed"), ("open back to the", "fixed"),
        ("close chrome", "strict"), ("quit notes", "strict"),
        ("type hello and", "unfinished"), ("open the", "unfinished"), ("switch to", "unfinished"),
        ("ask Claude", "unfinished"), ("type", "unfinished"), ("um", "unfinished"),
        ("search google for", "unfinished"), ("I want to go to the", "unfinished"),
        ("type hello there", "composing"), ("ask Claude for the time", "composing"), ("ask Claude what time it is", "unfinished"),
        ("write a note saying hi", "composing"), ("send John the file", "composing"),
        ("search google for pizza", "composing"), ("look up the weather", "composing"),
        ("close the window", "other"), ("make the text bigger", "other"), ("send it", "other"),
        ("send that", "other"), ("new tab in chro", "other"),
    ],
)
def test_kinds(words: str, kind: str) -> None:
    assert classify(words, CONTEXT) is WordsKind(kind)


def test_command_kind_needs_exact_names_and_never_the_front_app() -> None:
    assert command_kind("next tab", CONTEXT) == "fixed"  # no front app given
    assert command_kind("new tab in firefox", CONTEXT) == "none"
    assert command_kind("open crome", CONTEXT) == "none"
    assert command_kind("quit notes", CONTEXT) == "quit"
    assert command_kind("type open chrome", CONTEXT) == "literal"


def test_now_type_is_composing() -> None:
    assert classify("now type what is two plus two", CONTEXT) is WordsKind.COMPOSING


def test_sentence_ending_in_type_is_unfinished() -> None:
    assert classify("Not the answer type", CONTEXT) is WordsKind.UNFINISHED


def test_sentence_ending_in_just_is_unfinished() -> None:
    assert classify("type hello just", CONTEXT) is WordsKind.UNFINISHED


def test_command_kind_is_literal_after_lead_words() -> None:
    assert command_kind("okay now type hello", CONTEXT) == "literal"
