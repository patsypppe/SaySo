import pytest

from sayso.brain.rephrase import accept, build_prompt, parse_reply
from sayso.brain.router import RouteContext
from sayso.models import ActionName, AppInfo
from sayso.storage.config import Config

CHROME = AppInfo("Google Chrome", "com.google.Chrome")
NOTES = AppInfo("Notes", "com.apple.Notes")
FINDER = AppInfo("Finder", "com.apple.finder")
CONTEXT = RouteContext(
    (CHROME, NOTES, FINDER), Config().aliases, Config().sites, front_app=CHROME
)


def test_prompt_lists_apps_sites_and_commands_but_never_typing() -> None:
    prompt = build_prompt(CONTEXT)
    for part in ("Google Chrome", "Notes", "youtube", "next tab", "tab <1-8>", "NONE"):
        assert part in prompt
    assert "type <" not in prompt


def test_prompt_limits_the_number_of_app_names() -> None:
    apps = tuple(AppInfo(f"App{n}", f"x.{n}") for n in range(500))
    prompt = build_prompt(RouteContext(apps, {}, ()))
    assert "App199" in prompt and "App200" not in prompt


@pytest.mark.parametrize(
    ("reply", "command"),
    [
        ("next tab", "next tab"),
        ('  "Next tab." ', "Next tab"),
        ("`tab 3`", "tab 3"),
        ("NONE", None),
        ("none.", None),
        ("", None),
        ("next tab\nbecause you asked", None),
        ("x" * 201, None),
    ],
)
def test_parse_reply(reply: str, command: str | None) -> None:
    assert parse_reply(reply) == command


def test_accepts_a_fixed_command() -> None:
    result = accept("tab 1", "show me the very first one", CONTEXT)
    assert result is not None
    assert result.actions[0].name is ActionName.SELECT_TAB


@pytest.mark.parametrize(
    "command",
    [
        "type rm -rf",
        "please type hello",
        "delete everything",
        "open an app that is not installed",
        "quit finder",
        None,
    ],
)
def test_refuses_typing_unknown_commands_and_blocked_ones(command: str | None) -> None:
    assert accept(command, "whatever was said", CONTEXT) is None


def test_search_words_must_have_been_said() -> None:
    said = "look up cheap flights to Boston on google please"
    assert accept("search google for cheap flights to boston", said, CONTEXT) is not None
    assert accept("search google for cheap flights to Paris", said, CONTEXT) is None
    assert accept("search google for my bank password", said, CONTEXT) is None
