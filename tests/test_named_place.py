"""Words that name a place are not dictation: never type them somewhere else."""

import pytest

from sayso.brain.agent import SYSTEM
from sayso.brain.router import NO_TERMINAL_REASON, RouteContext, route
from sayso.storage.config import Config
from tests.rig import NOTES

CONTEXT = RouteContext((NOTES,), Config().aliases, Config().sites, front_app=NOTES)


@pytest.mark.parametrize(
    "said",
    [
        "type ls in the terminal",
        "Type ls in terminal.",
        "type ls into the VS Code terminal",
        "type ls in the terminal in VS Code",
        "type ls in the terminal and press enter",
        "type ls in the terminal and run it",
        "type in the terminal ls",
    ],
)
def test_typing_into_a_terminal_is_refused_and_nothing_else_happens(said: str) -> None:
    result = route(said, CONTEXT)
    assert (result.status, result.reason) == ("unsupported", NO_TERMINAL_REASON)
    assert result.actions == ()


@pytest.mark.parametrize(
    "said",
    [
        "type weather today in the search bar",
        "type youtube.com in the address bar",
        "type hello in the chat",
        "type hello in the chat box on Slack",
        "type budget in the search box in Chrome",
    ],
)
def test_a_named_place_goes_to_the_agent(said: str) -> None:
    assert route(said, CONTEXT).status == "no_match"


@pytest.mark.parametrize(
    "words",
    [
        "ls",
        "the terminal is open",
        "the patient is terminal",
        "we talked in class",
        "put it in the box",
        "meet me in the chat room tomorrow",
    ],
)
def test_ordinary_words_are_still_typed_as_heard(words: str) -> None:
    result = route(f"type {words}", CONTEXT)
    assert result.status == "matched" and result.actions[0].args["text"] == words


def test_the_agent_is_told_never_to_type_somewhere_else() -> None:
    assert "never types into a terminal" in SYSTEM
    assert "Never type somewhere else instead" in SYSTEM
    assert "one short question" in SYSTEM


@pytest.mark.parametrize(
    "said",
    ["now type ls in the terminal", "can you type ls in the VS Code terminal"],
)
def test_now_type_in_a_terminal_is_refused(said: str) -> None:
    assert route(said, CONTEXT).status == "unsupported"


@pytest.mark.parametrize(
    ("said", "typed"),
    [
        ("now type what is two plus two", "what is two plus two"),
        ("can you type, see you at five", "see you at five"),
        ("Were Type what's the answer", "what's the answer"),
        ("type give me the answer for leetcode 145", "give me the answer for leetcode 145"),
    ],
)
def test_lead_words_before_type_route_to_typing(said: str, typed: str) -> None:
    result = route(said, CONTEXT)
    assert [action.args["text"] for action in result.actions] == [typed]


def test_a_dictation_in_mid_sentence_goes_to_the_assistant() -> None:
    assert route("open notes and type buy milk", CONTEXT).status == "no_match"


def test_now_search_google_for() -> None:
    result = route("now search google for cats", CONTEXT)
    assert result.actions[0].args["query"] == "cats"
