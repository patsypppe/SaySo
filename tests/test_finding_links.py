"""Opening a named link: the assistant must look further, never stop after a scroll.

Seen on 2026-12-08: "open the Yahoo search result link" scrolled, was told to finish,
and stopped without clicking. The preloaded controls were only the top of the page.
"""

from sayso.brain.agent import SYSTEM
from sayso.brain.hints import screen_hints
from sayso.brain.tools import TOOLS
from sayso.models import AppInfo, FrontDetails, Screen, ScreenElement
from sayso.storage.config import Config
from tests.fakes import FakeBackend
from tests.test_agent_actions import make

CHROME = AppInfo("Google Chrome", "com.google.Chrome")
TOP_OF_PAGE = tuple(ScreenElement("AXLink", name, "") for name in ("All", "Images", "News", "Videos"))


def test_the_preloaded_controls_say_they_are_only_part_of_the_window() -> None:
    hints = screen_hints(CHROME, FrontDetails(title="weather - Google Search", controls=TOP_OF_PAGE), Config())
    assert "read_screen" in hints
    assert "not listed" in hints


def test_a_scroll_never_tells_the_assistant_to_stop() -> None:
    backend = FakeBackend(front=CHROME)
    step = make(backend).run("scroll", {"direction": "down"})
    assert step.ok
    assert "finish" not in step.text.split(".")[1]  # the next sentence is about looking, not stopping
    assert "read_screen" in step.text


def test_the_rules_say_how_to_open_anything_by_name() -> None:
    rules = " ".join(SYSTEM.split())
    assert "read_screen with find" in rules and "then click_element" in rules
    assert "read_text has no numbers" in rules


PAGE = Screen("weather - Google Search", (
    ScreenElement("AXLink", "Images", ""),
    ScreenElement("AXLink", "Yahoo Weather · Bloomington", ""),
    ScreenElement("AXButton", "Search", ""),
))


def test_find_lists_matches_numbered_for_clicking() -> None:
    backend = FakeBackend(front=CHROME, screen=PAGE)
    actions = make(backend)
    step = actions.run("read_screen", {"find": "yahoo"})
    assert step.ok and "1 AXLink 'Yahoo Weather · Bloomington'" in step.text and "Images" not in step.text
    assert actions.run("click_element", {"id": 1}).ok
    assert backend.changes()[-1] == "press_element"


def test_an_empty_find_reads_the_screen() -> None:
    step = make(FakeBackend(front=CHROME, screen=PAGE)).run("read_screen", {"find": ""})
    assert step.ok and "3 AXButton 'Search'" in step.text


def test_no_match_says_so_and_suggests_what_next() -> None:
    step = make(FakeBackend(front=CHROME, screen=PAGE)).run("read_screen", {"find": "bing"})
    assert step.ok and "Nothing" in step.text and "read_screen" in step.text


def test_the_tool_offers_find() -> None:
    [tool] = [t for t in TOOLS if t["function"]["name"] == "read_screen"]
    assert "find" in tool["function"]["parameters"]["properties"]
