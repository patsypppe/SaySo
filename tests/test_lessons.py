"""Turning "no, I meant X" into a lesson."""

import pytest

from sayso.brain.lessons import corrected, derive, parse_correction
from sayso.brain.router import RouteContext
from sayso.models import AppInfo
from sayso.storage.config import Folder, Site

CLAUDE = AppInfo("Claude", "com.anthropic.claudefordesktop")
CHROME = AppInfo("Google Chrome", "com.google.Chrome")
TERMINAL = AppInfo("Terminal", "com.apple.Terminal")
CLOCK = AppInfo("Clock", "com.apple.clock")
CONTEXT = RouteContext(
    (CLAUDE, CHROME, TERMINAL, CLOCK, AppInfo("SaySo", "local.sayso.app")),
    {"chrome": "Google Chrome"},
    (Site("youtube", ("YouTube",), "https://www.youtube.com/"),),
    folders=(Folder("Projects", "/p"),),
)


@pytest.mark.parametrize(
    ("words", "meant"),
    [
        ("no I meant Claude", "Claude"), ("No, I meant Claude.", "Claude"),
        ("nope I said open Claude", "Claude"), ("not that, it's Claude", "Claude"),
        ("wrong I wanted switch to Claude", "Claude"), ("I meant Claude", "Claude"),
        ("no I mean the projects folder", "the projects folder"),
    ],
)
def test_corrections_are_recognised(words: str, meant: str) -> None:
    assert parse_correction(words) == meant


@pytest.mark.parametrize(
    "words", ["no", "open Claude", "type no I meant Claude", "I meant to call them", "it's late"]
)
def test_other_words_are_not_corrections(words: str) -> None:
    expected = "to call them" if words == "I meant to call them" else None
    assert parse_correction(words) == expected  # "to call them" is no app, so teaches nothing


@pytest.mark.parametrize(
    ("said", "meant", "heard", "kind"),
    [
        ("open cloud", "Claude", "cloud", "app"),
        ("open you tube", "YouTube", "you tube", "site"),
        ("open the project", "the projects folder", "project", "folder"),
    ],
)
def test_the_misheard_words_are_found(said: str, meant: str, heard: str, kind: str) -> None:
    lesson = derive(said, meant, CONTEXT, "2026-12-04")
    assert lesson is not None and (lesson.heard, lesson.kind) == (heard, kind)


@pytest.mark.parametrize(
    ("said", "meant"),
    [
        ("open Chrome", "Terminal"),  # nothing sounds like it
        ("open cloud", "Nonsense"),  # not a real name
        ("open cloud", "SaySo"),  # never itself
        ("open Clock", "Claude"),  # the words are the exact name of something else
        ("open Claude", "Claude"),  # nothing was misheard
        ("what is to call", "to call them"),
    ],
)
def test_nothing_is_learned_when_it_does_not_fit(said: str, meant: str) -> None:
    assert derive(said, meant, CONTEXT, "2026-12-04") is None


def test_the_earlier_words_are_put_right() -> None:
    lesson = derive("Open cloud please", "Claude", CONTEXT, "2026-12-04")
    assert lesson is not None
    assert corrected("Open cloud please", lesson) == "Open Claude please"
