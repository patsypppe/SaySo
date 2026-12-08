import json
from dataclasses import replace
from pathlib import Path

import pytest

from sayso.brain.router import RouteContext, route
from sayso.models import Action, ActionName, AppInfo
from sayso.storage.config import Config, Folder, Site

CLAUDE = AppInfo("Claude", "com.anthropic.claudefordesktop", "/Applications/Claude.app")
CHROME = AppInfo("Google Chrome", "com.google.Chrome", "/Applications/Google Chrome.app")
SAFARI = AppInfo("Safari", "com.apple.Safari", "/Applications/Safari.app")
NOTES = AppInfo("Notes", "com.apple.Notes", "/System/Applications/Notes.app")
SPOTIFY = AppInfo("Spotify", "com.spotify.client", "/Applications/Spotify.app")
FINDER = AppInfo("Finder", "com.apple.finder", "/System/Library/CoreServices/Finder.app")
APPS = (CLAUDE, CHROME, SAFARI, NOTES, SPOTIFY, FINDER)
DEFAULTS = Config()
CONTEXT = RouteContext(APPS, DEFAULTS.aliases, DEFAULTS.sites, front_app=CHROME)


def app_args(app: AppInfo) -> dict[str, str]:
    args = {"bundle_id": app.bundle_id, "name": app.name}
    return args if app.path is None else {**args, "path": app.path}


def one(text: str, context: RouteContext = CONTEXT) -> Action:
    result = route(text, context)
    assert result.status == "matched", (text, result)
    assert len(result.actions) == 1
    return result.actions[0]


def check(text: str, name: ActionName, args: dict[str, str]) -> None:
    action = one(text)
    assert (action.name, dict(action.args)) == (name, args)


@pytest.mark.parametrize(
    ("text", "name", "app"),
    [
        ("open claude", ActionName.OPEN_APP, CLAUDE),
        ("open chrome", ActionName.OPEN_APP, CHROME),
        ("switch to notes", ActionName.SWITCH_APP, NOTES),
        ("close safari", ActionName.QUIT_APP, SAFARI),
        ("quit spotify", ActionName.QUIT_APP, SPOTIFY),
    ],
)
def test_app_commands(text: str, name: ActionName, app: AppInfo) -> None:
    check(text, name, app_args(app))


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("new tab", ActionName.NEW_TAB),
        ("open new tab", ActionName.NEW_TAB),
        ("open a new tab", ActionName.NEW_TAB),
        ("next tab", ActionName.NEXT_TAB),
        ("switch to the next tab", ActionName.NEXT_TAB),
        ("previous tab", ActionName.PREVIOUS_TAB),
        ("switch to the previous tab", ActionName.PREVIOUS_TAB),
        ("last tab", ActionName.LAST_TAB),
        ("close tab", ActionName.CLOSE_TAB),
        ("reopen tab", ActionName.REOPEN_TAB),
    ],
)
def test_tab_commands(text: str, name: ActionName) -> None:
    check(text, name, app_args(CHROME))


@pytest.mark.parametrize(
    "text", ["new tab in safari", "open new tab in safari", "open a new tab in safari"]
)
def test_new_tab_in_a_named_browser(text: str) -> None:
    check(text, ActionName.NEW_TAB, app_args(SAFARI))


@pytest.mark.parametrize("direction", ["up", "down"])
def test_scroll(direction: str) -> None:
    check(f"scroll {direction}", ActionName.SCROLL, {"direction": direction})


def test_saved_site() -> None:
    check("open youtube", ActionName.OPEN_SITE, {"url": "https://www.youtube.com", "name": "youtube"})


def test_search() -> None:
    check("search Google for how to tie a tie", ActionName.SEARCH_GOOGLE, {"query": "how to tie a tie"})


def test_type_carries_the_front_app() -> None:
    check("type hello world", ActionName.TYPE_TEXT, {"text": "hello world", "spoken": "1", **app_args(CHROME)})
    nowhere = replace(CONTEXT, front_app=None)
    assert dict(one("type hi", nowhere).args) == {"text": "hi", "spoken": "1"}


def test_every_phrase_in_the_phrase_set_matches() -> None:
    path = Path(__file__).parents[1] / "evals" / "phrases.jsonl"
    for line in path.read_text(encoding="utf-8").splitlines():
        phrase = json.loads(line)["expected"]
        assert route(phrase, CONTEXT).status == "matched", phrase


def test_owner_examples() -> None:
    assert one("Open Claude.").name is ActionName.OPEN_APP
    assert one("open a new tab in Chrome").name is ActionName.NEW_TAB
    assert one("Next tab").name is ActionName.NEXT_TAB
    assert one("switch to the third tab").args["number"] == "3"


@pytest.mark.parametrize(
    "text",
    [
        "NEXT TAB",
        "  next    tab  ",
        "Next tab.",
        "Next tab!",
        "please next tab",
        "Please, next tab",
        "next tab please",
        "Next tab, please.",
    ],
)
def test_case_punctuation_and_please_ignored(text: str) -> None:
    assert one(text).name is ActionName.NEXT_TAB


@pytest.mark.parametrize(
    ("text", "literal"),
    [
        ("Type close Safari please", "close Safari please"),
        ("please type Hello, World!", "Hello, World!"),
        ("type  two   spaces", "two   spaces"),
    ],
)
def test_literal_text_kept_exactly(text: str, literal: str) -> None:
    action = one(text)
    assert (action.name, action.args["text"]) == (ActionName.TYPE_TEXT, literal)


def test_literal_query_kept_exactly() -> None:
    assert one("Search Google for Tabs and Spaces please").args["query"] == "Tabs and Spaces please"


WORDS = ("one", "two", "three", "four", "five", "six", "seven", "eight")
ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth")
SHORT = ("1st", "2nd", "3rd", "4th", "5th", "6th", "7th", "8th")


@pytest.mark.parametrize("number", range(1, 9))
def test_every_number_form(number: int) -> None:
    index = number - 1
    for form in (str(number), WORDS[index], ORDINALS[index], SHORT[index]):
        for text in (f"tab {form}", f"go to tab {form}", f"switch to the {form} tab"):
            action = one(text)
            assert action.name is ActionName.SELECT_TAB, text
            assert action.args["number"] == str(number), text


@pytest.mark.parametrize(
    "text", ["tab 9", "tab nine", "switch to the ninth tab", "go to tab 12", "tab 0", "tab 100"]
)
def test_ninth_tab_and_higher_is_no_match(text: str) -> None:
    assert route(text, CONTEXT).status == "no_match"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "tab",
        "open",
        "please",
        "type",
        "search google for",
        "typewriter",
        "quit window",
        "new tab now",
        "scroll",
        "scroll left",
        "open chrome and new tab",
        "no actually open notes",
        "don't open notes",
        "open the blue app",
        "switch to the blue tab",
        "I want to open notes",
    ],
)
def test_near_misses_are_no_match(text: str) -> None:
    result = route(text, CONTEXT)
    assert (result.status, result.actions) == ("no_match", ())


def test_app_name_containing_and_or_no_matches_whole() -> None:
    odd = AppInfo("Rock and No Roll", "x.rock")
    context = replace(CONTEXT, apps=(*APPS, odd))
    assert one("open rock and no roll", context).args["bundle_id"] == "x.rock"


def test_open_prefers_app_over_site() -> None:
    app = AppInfo("YouTube", "x.youtube")
    context = replace(CONTEXT, apps=(*APPS, app))
    assert one("open youtube", context).name is ActionName.OPEN_APP


def test_ambiguous_app() -> None:
    context = replace(CONTEXT, apps=(*APPS, AppInfo("Notes", "other.notes")))
    result = route("open notes", context)
    assert (result.status, result.actions) == ("ambiguous", ())
    assert "notes" in result.reason.casefold()


def test_two_apps_with_one_name_are_told_apart_by_folder_only() -> None:
    twins = (
        AppInfo("Notes", "a.notes", "/Applications/Notes.app"),
        AppInfo("Notes", "b.notes", "/Users/sam/Applications/Notes.app"),
    )
    result = route("open notes", replace(CONTEXT, apps=twins))
    assert [c.label for c in result.choices] == ["Notes (in Applications)", "Notes (in ~/Applications)"]


def test_browser_choice_order() -> None:
    front_other = replace(CONTEXT, front_app=NOTES, default_browser=SAFARI)
    assert one("next tab", CONTEXT).args["bundle_id"] == CHROME.bundle_id
    assert one("next tab", front_other).args["bundle_id"] == SAFARI.bundle_id
    assert one("new tab in chrome", front_other).args["bundle_id"] == CHROME.bundle_id
    nothing = replace(CONTEXT, front_app=NOTES, default_browser=AppInfo("Firefox", "org.mozilla"))
    result = route("next tab", nothing)
    assert result.status == "ambiguous"
    assert "Chrome" in result.reason


@pytest.mark.parametrize("text", ["new tab in notes", "new tab in firefox"])
def test_new_tab_in_a_non_browser_is_no_match(text: str) -> None:
    assert route(text, CONTEXT).status == "no_match"


@pytest.mark.parametrize("text", ["quit finder", "close Finder"])
def test_quit_finder_is_unsupported(text: str) -> None:
    result = route(text, CONTEXT)
    assert (result.status, result.actions) == ("unsupported", ())
    assert "Finder" in result.reason


def test_route_is_pure() -> None:
    before = (CONTEXT.apps, dict(CONTEXT.aliases), CONTEXT.sites)
    assert route("open claude", CONTEXT) == route("open claude", CONTEXT)
    assert (CONTEXT.apps, dict(CONTEXT.aliases), CONTEXT.sites) == before


@pytest.mark.parametrize(
    "text",
    [
        "go to the first tab in chrome",
        "go to the first tab",
        "go to first tab",
        "switch to first tab",
        "jump to the first tab",
        "move to the first tab",
        "the first tab",
        "first tab",
        "tab number one",
        "go to tab number 1 in chrome",
        "switch to tab one on chrome",
    ],
)
def test_spoken_variations_of_selecting_a_tab(text: str) -> None:
    action = one(text)
    assert (action.name, action.args["number"]) == (ActionName.SELECT_TAB, "1"), text
    assert action.args["bundle_id"] == CHROME.bundle_id


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("go to the next tab", ActionName.NEXT_TAB),
        ("next tab in chrome", ActionName.NEXT_TAB),
        ("go to previous tab", ActionName.PREVIOUS_TAB),
        ("go to the last tab in chrome", ActionName.LAST_TAB),
        ("switch to the last tab", ActionName.LAST_TAB),
        ("close the tab", ActionName.CLOSE_TAB),
        ("close this tab", ActionName.CLOSE_TAB),
        ("close tab in chrome", ActionName.CLOSE_TAB),
        ("reopen the tab", ActionName.REOPEN_TAB),
        ("reopen the closed tab", ActionName.REOPEN_TAB),
    ],
)
def test_spoken_variations_of_other_tab_commands(text: str, name: ActionName) -> None:
    assert one(text).name is name


def test_named_browser_wins_over_the_front_app() -> None:
    assert one("go to the second tab in safari").args["bundle_id"] == SAFARI.bundle_id
    assert one("next tab on safari").args["bundle_id"] == SAFARI.bundle_id


@pytest.mark.parametrize(
    "text",
    [
        "next tab in notes",
        "go to the first tab in firefox",
        "one tab",
        "go to the ninth tab in chrome",
        "close all tabs",
        "close the other tab",
        "go to the first window",
        "open the first tab of chrome and search",
    ],
)
def test_tab_variations_that_must_not_match(text: str) -> None:
    assert route(text, CONTEXT).status == "no_match", text


def _near(**changes: object) -> RouteContext:
    apps = tuple(
        AppInfo(name, f"id.{name}") for name in ("Claude", "Notes", "Clock", "Cloud Mounter")
    )
    site = Site("youtube", ("YouTube",), "https://www.youtube.com/")
    values: dict[str, object] = {"apps": apps, "aliases": {}, "sites": (site,)} | changes
    return RouteContext(**values)  # type: ignore[arg-type]


@pytest.mark.parametrize("words", ["open cloud", "switch to cloud"])
def test_a_clear_near_name_is_opened_and_said(words: str) -> None:
    result = route(words, _near())
    assert result.status == "matched" and result.actions[0].args["name"] == "Claude"
    assert result.note == 'heard "cloud"'


def test_a_near_site_or_folder_name_works_too() -> None:
    assert route("open you tube", _near()).actions[0].name is ActionName.OPEN_SITE
    folder = Folder("Projects", "/Users/x/Projects")
    result = route("open project", _near(folders=(folder,)))
    assert result.actions[0].name is ActionName.OPEN_FOLDER


def test_names_that_are_close_to_two_things_are_asked_about() -> None:
    context = _near(apps=(AppInfo("Claude", "a"), AppInfo("Clawed", "b")), sites=())
    result = route("open cloud", context)
    assert result.status == "ambiguous"
    assert {choice.label for choice in result.choices} == {"Claude", "Clawed"}
    assert result.reason == "Did you mean Claude or Clawed?"


def test_an_app_and_a_site_that_both_fit_are_asked_about() -> None:
    context = _near(apps=(AppInfo("Mail", "a"),), sites=(Site("m", ("Maill",), "https://m.x"),))
    assert route("open mails", context).status == "ambiguous"


def test_quitting_is_never_guessed() -> None:
    result = route("quit cloud", _near())
    assert result.status == "ambiguous" and not result.actions
    assert result.reason == 'No app is called "cloud". To quit, say its full name.'
    assert route("close the window", _near()).status == "no_match"


def test_exact_names_win_and_fuzzy_can_be_left_off() -> None:
    assert route("open clock", _near()).note == ""
    assert route("open cloud", _near(), fuzzy=False).status == "no_match"
    assert route("new tab in crome", _near(apps=(CHROME,))).status == "no_match"


def test_open_vs_code_is_a_fixed_command() -> None:
    from sayso.brain.router import RouteContext, route
    from sayso.models import AppInfo
    from sayso.storage.config import Config

    code = AppInfo("Visual Studio Code", "com.microsoft.VSCode")
    context = RouteContext((code,), Config().aliases, Config().sites)
    result = route("Open VS code", context)
    assert [(a.name.value, a.args["bundle_id"]) for a in result.actions] == [
        ("open_app", "com.microsoft.VSCode")
    ]
