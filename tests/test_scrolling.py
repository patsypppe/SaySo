"""The ways people say "scroll" are understood by the router, so none of them needs the model."""

import pytest

from sayso.actions.executor import CancelToken, Executor
from sayso.brain.router import RouteContext, route
from sayso.brain.scrolling import Scroll, parse_scroll
from sayso.models import Action, ActionName, AppInfo
from sayso.storage.config import Config
from tests.fakes import FakeBackend, FakeClock

NOTES = AppInfo("Notes", "com.apple.Notes")


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("scroll down", Scroll("down", "page")),
        ("scroll up", Scroll("up", "page")),
        ("page down", Scroll("down", "page")),
        ("scroll fully down", Scroll("down", "edge")),
        ("scroll completely down", Scroll("down", "edge")),
        ("no i meant scroll fully down", Scroll("down", "edge")),
        ("scroll all the way down", Scroll("down", "edge")),
        ("scroll down all the way", Scroll("down", "edge")),
        ("scroll to the bottom", Scroll("down", "edge")),
        ("scroll down to the bottom", Scroll("down", "edge")),
        ("go to the bottom", Scroll("down", "edge")),
        ("go to the top of the page", Scroll("up", "edge")),
        ("scroll to the top", Scroll("up", "edge")),
        ("scroll all the way up", Scroll("up", "edge")),
        ("scroll a little down", Scroll("down", "little")),
        ("scroll down a bit", Scroll("down", "little")),
        ("scroll slightly down", Scroll("down", "little")),
        ("scroll slightly up", Scroll("up", "little")),
        ("just scroll a little", Scroll("down", "little")),
        ("scroll more", Scroll("down", "more")),
        ("scroll down more", Scroll("down", "more")),
        ("scroll more down", Scroll("down", "more")),
        ("scroll further down", Scroll("down", "more")),
        ("keep scrolling", Scroll("down", "more")),
        ("scroll up a lot", Scroll("up", "more")),
        ("can you scroll down please", Scroll("down", "page")),
    ],
)
def test_these_phrasings_are_understood(said: str, expected: Scroll) -> None:
    assert parse_scroll(said) == expected


@pytest.mark.parametrize(
    "said",
    [
        "scroll down to the pricing section",
        "scroll down in the sidebar",
        "scroll the sidebar",
        "scroll to the comments",
        "scroll up and down",
        "scroll",
        "scrolling is nice",
        "go to the settings",
        "type scroll down",
        "scroll down and click sign in",
    ],
)
def test_anything_naming_a_place_or_more_than_a_scroll_is_left_to_the_assistant(said: str) -> None:
    assert parse_scroll(said) is None


def test_the_router_turns_scroll_phrases_into_actions() -> None:
    context = RouteContext((NOTES,), {}, (), front_app=NOTES)
    plain = route("scroll down", context)
    assert (plain.status, plain.actions[0].args) == ("matched", {"direction": "down"})
    edge = route("scroll fully down", context)
    assert edge.actions[0].args == {"direction": "down", "amount": "edge"}
    assert route("scroll down in the sidebar", context).status == "no_match"


def run(backend: FakeBackend, direction: str, amount: str | None, config: Config | None = None) -> str:
    args = {"direction": direction} | ({} if amount is None else {"amount": amount})
    clock = FakeClock()
    return Executor(backend, clock, config or Config()).run(
        Action(ActionName.SCROLL, args), CancelToken()
    ).status


def pixels(backend: FakeBackend) -> list[int]:
    return [int(p) for p in backend.calls_to("scroll")]


def test_a_plain_scroll_is_one_step_of_the_set_size() -> None:
    backend = FakeBackend(front=NOTES)
    assert run(backend, "down", None, Config(scroll_pixels=500)) == "sent_unconfirmed"
    assert pixels(backend) == [500]


def test_a_little_is_a_quarter_and_more_is_double() -> None:
    little, more = FakeBackend(front=NOTES), FakeBackend(front=NOTES)
    run(little, "up", "little", Config(scroll_pixels=400))
    run(more, "down", "more", Config(scroll_pixels=400))
    assert pixels(little) == [-100] and pixels(more) == [800]


def test_all_the_way_scrolls_in_many_steps_then_stops_at_a_limit() -> None:
    backend = FakeBackend(front=NOTES)
    run(backend, "down", "edge", Config(scroll_pixels=500))
    moves = pixels(backend)
    assert 10 <= len(moves) <= 40 and all(move > 500 for move in moves)


def test_all_the_way_up_scrolls_the_other_way() -> None:
    backend = FakeBackend(front=NOTES)
    run(backend, "up", "edge")
    assert all(move < 0 for move in pixels(backend))


def test_an_unknown_amount_is_a_plain_scroll() -> None:
    backend = FakeBackend(front=NOTES)
    run(backend, "down", "enormous", Config(scroll_pixels=500))
    assert pixels(backend) == [500]


def test_a_new_press_stops_a_long_scroll() -> None:
    backend = FakeBackend(front=NOTES)
    token = CancelToken()
    clock = FakeClock()
    executor = Executor(backend, clock, Config())
    original = backend.scroll
    seen: list[int] = []

    def scroll_then_cancel(amount: int) -> None:
        original(amount)
        seen.append(amount)
        if len(seen) == 3:
            token.cancel()

    backend.scroll = scroll_then_cancel  # type: ignore[method-assign]
    result = executor.run(Action(ActionName.SCROLL, {"direction": "down", "amount": "edge"}), token)
    assert result.status == "cancelled" and len(seen) == 3
