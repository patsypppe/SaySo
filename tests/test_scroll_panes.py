"""Scrolling one named part of the window, such as the sidebar."""

import pytest

from sayso.actions.executor import CancelToken, Executor
from sayso.actions.panes import choose_pane
from sayso.brain.router import RouteContext, route
from sayso.brain.scrolling import Scroll, parse_scroll
from sayso.models import Action, ActionName, AppInfo, Pane
from sayso.storage.config import Config
from tests.fakes import FakeBackend, FakeClock

NOTES = AppInfo("Notes", "com.apple.Notes")
SIDEBAR = Pane(0, 0, 200, 800)
MAIN = Pane(200, 0, 800, 800)
RIGHT = Pane(1000, 0, 300, 800)


@pytest.mark.parametrize(
    ("said", "pane", "direction", "amount"),
    [
        ("scroll the sidebar down", "sidebar", "down", "page"),
        ("scroll down in the sidebar", "sidebar", "down", "page"),
        ("scroll up in the left pane", "left", "up", "page"),
        ("scroll the main area down a little", "main", "down", "little"),
        ("scroll the right panel all the way down", "right", "down", "edge"),
        ("scroll the sidebar to the top", "sidebar", "up", "edge"),
    ],
)
def test_pane_phrases(said: str, pane: str, direction: str, amount: str) -> None:
    assert parse_scroll(said) == Scroll(direction, amount, pane)


@pytest.mark.parametrize(
    "said",
    ["scroll the sidebar", "scroll down in the sidebar and click save", "scroll down in the fridge"],
)
def test_pane_phrases_that_say_too_little_or_too_much_are_left_alone(said: str) -> None:
    assert parse_scroll(said) is None


def test_the_route_carries_the_pane() -> None:
    context = RouteContext((NOTES,), Config().aliases, (), front_app=NOTES)
    action = route("scroll the sidebar down", context).actions[0]
    assert action.name is ActionName.SCROLL
    assert dict(action.args) == {"direction": "down", "pane": "sidebar"}


# --- which area is meant ---


def test_sidebar_and_left_are_the_leftmost_narrow_area() -> None:
    assert choose_pane("sidebar", (MAIN, SIDEBAR, RIGHT)) == SIDEBAR
    assert choose_pane("left", (MAIN, SIDEBAR, RIGHT)) == SIDEBAR


def test_right_is_the_rightmost_and_main_the_largest() -> None:
    assert choose_pane("right", (MAIN, SIDEBAR, RIGHT)) == RIGHT
    assert choose_pane("main", (MAIN, SIDEBAR, RIGHT)) == MAIN


def test_one_area_cannot_be_a_sidebar_but_can_be_the_main_area() -> None:
    assert choose_pane("sidebar", (MAIN,)) is None
    assert choose_pane("main", (MAIN,)) == MAIN


def test_top_and_bottom_need_stacked_areas() -> None:
    top, bottom = Pane(0, 0, 800, 300), Pane(0, 300, 800, 500)
    assert choose_pane("top", (bottom, top)) == top
    assert choose_pane("bottom", (bottom, top)) == bottom
    assert choose_pane("top", (SIDEBAR, MAIN)) is None  # side by side, not stacked


def test_nothing_found_is_none() -> None:
    assert choose_pane("sidebar", ()) is None


# --- doing it ---


def run(backend: FakeBackend, **args: str):  # noqa: ANN201
    action = Action(ActionName.SCROLL, {"direction": "down", **args})
    return Executor(backend, FakeClock(), Config()).run(action, CancelToken())


def test_it_scrolls_with_the_pointer_over_the_area() -> None:
    backend = FakeBackend(front=NOTES, panes=(MAIN, SIDEBAR))
    assert run(backend, pane="sidebar").status == "sent_unconfirmed"
    ((pixels, at),) = backend.calls_to("scroll")
    assert pixels == Config().scroll_pixels and at == SIDEBAR.center


def test_a_missing_area_is_reported_and_nothing_scrolls() -> None:
    backend = FakeBackend(front=NOTES, panes=(MAIN,))
    result = run(backend, pane="sidebar")
    assert result.status == "failed" and "sidebar" in result.reason
    assert backend.calls_to("scroll") == []


def test_without_a_pane_scrolling_is_as_before() -> None:
    backend = FakeBackend(front=NOTES)
    run(backend)
    assert backend.calls_to("scroll") == [Config().scroll_pixels]
