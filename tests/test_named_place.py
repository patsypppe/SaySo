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
