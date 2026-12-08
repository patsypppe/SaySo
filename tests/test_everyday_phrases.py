"""Everyday phrasings that used to go to the slow assistant."""

import pytest

from sayso.brain.literal import find_dictation, find_search, may_send
from sayso.brain.router import RouteContext, route
from sayso.models import ActionName, AppInfo
from sayso.storage.config import Config, Folder

CHROME = AppInfo("Google Chrome", "com.google.Chrome")
NOTES = AppInfo("Notes", "com.apple.Notes")


def names(said: str) -> list[ActionName]:
    config = Config()
    context = RouteContext(
        (CHROME, NOTES), config.aliases, config.sites, front_app=CHROME,
        folders=(Folder("projects", "/tmp/projects"),),
    )
    return [a.name for a in route(said, context).actions]


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("go to youtube", ActionName.OPEN_SITE),
        ("now go to gmail", ActionName.OPEN_SITE),
        ("take me to notes", ActionName.OPEN_APP),
        ("go to the projects folder", ActionName.OPEN_FOLDER),
    ],
)
def test_go_to_a_known_name_opens_it(said: str, expected: ActionName) -> None:
    assert names(said) == [expected]


@pytest.mark.parametrize("said", ["go to the next page", "go to sleep", "go to bed now"])
def test_go_to_something_unknown_is_left_alone(said: str) -> None:
    assert names(said) == []


def test_look_up_is_a_search() -> None:
    assert find_search("look up cheap flights to rome") == "cheap flights to rome"
    assert names("look up cheap flights") == [ActionName.SEARCH_GOOGLE]


def test_enter_at_the_end_of_a_dictation_is_a_send_not_text() -> None:
    found = find_dictation("type hello there and enter")
    assert found is not None and found.text == "hello there" and found.send
    assert may_send("type hello there and enter")


def test_the_word_enter_inside_the_words_is_still_just_text() -> None:
    found = find_dictation("type please enter your name")
    assert found is not None and found.text == "please enter your name" and not found.send
