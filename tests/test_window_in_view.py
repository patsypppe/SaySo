"""An app only counts as opened once the owner can actually see it. Pretend Mac only."""

import pytest

from sayso.actions.executor import CancelToken, Executor
from sayso.actions.visibility import ScreenWindow, in_view
from sayso.models import Action, ActionName, ActionResult, AppInfo
from sayso.storage.config import Config
from tests.fakes import FakeBackend, FakeClock

NOTES = AppInfo("Notes", "com.apple.Notes")
CHROME = AppInfo("Google Chrome", "com.google.Chrome")
OPEN = Action(ActionName.OPEN_APP, {"bundle_id": CHROME.bundle_id, "name": CHROME.name})


def opened(backend: FakeBackend) -> tuple[ActionResult, list[str], float]:
    events: list[str] = []
    clock = FakeClock()
    executor = Executor(backend, clock, Config(), on_event=events.append)
    return executor.run(OPEN, CancelToken()), events, clock.monotonic()


def test_a_window_in_view_needs_nothing_more() -> None:
    backend = FakeBackend(front=NOTES)
    result, events, _ = opened(backend)
    assert result == ActionResult("verified")
    assert backend.changes() == ["activate", "show_window"] and not events


def test_a_window_out_of_view_is_fetched_with_the_dock_icon() -> None:
    backend = FakeBackend(front=NOTES, in_view=False)
    result, events, _ = opened(backend)
    assert result == ActionResult("verified")
    assert backend.changes() == ["activate", "show_window", "press_dock_icon"]
    assert events == ["dock_used"]


def test_a_window_that_never_appears_is_not_called_done() -> None:
    backend = FakeBackend(front=NOTES, in_view=False, dock_shows=False)
    result, events, took = opened(backend)
    assert result.status == "sent_unconfirmed"
    assert result.reason == "Google Chrome is open, but its window did not come into view."
    assert backend.calls_to("press_dock_icon") == [CHROME]
    assert events == ["dock_used", "window_unseen"] and took < 4


def test_the_dock_icon_is_tried_when_the_app_will_not_come_forward() -> None:
    backend = FakeBackend(front=NOTES, running=[CHROME], activate_works=False, force_works=False)
    result, events, took = opened(backend)
    assert result == ActionResult("verified")
    assert backend.changes() == ["activate", "force_front", "press_dock_icon", "show_window"]
    assert events == ["dock_used"] and 2.0 <= took < 2.5


def test_nothing_is_pressed_after_a_cancel() -> None:
    token = CancelToken()
    backend = FakeBackend(front=NOTES, in_view=False)
    shown = backend.show_window

    def cancel_then_show(app: AppInfo) -> None:
        shown(app)
        token.cancel()

    backend.show_window = cancel_then_show  # type: ignore[method-assign]
    result = Executor(backend, FakeClock(), Config()).run(OPEN, token)
    assert result.status == "cancelled" and "press_dock_icon" not in backend.changes()


def window(pid: int, x: float = 0, y: float = 0, w: float = 800, h: float = 600) -> ScreenWindow:
    return ScreenWindow(pid, x, y, w, h)


@pytest.mark.parametrize(
    ("windows", "seen"),
    [
        ([window(7)], True),
        ([], False),
        ([window(1)], False),  # no window of the app on this desktop
        ([window(1), window(7)], False),  # hidden behind another app
        ([window(1, x=700), window(7)], True),  # only an edge is covered
        ([window(1, x=900), window(7)], True),  # side by side
        ([window(1), window(7), window(7, x=900)], True),  # a second window is clear
    ],
)
def test_in_view_means_not_mostly_covered(windows: list[ScreenWindow], seen: bool) -> None:
    assert in_view(windows, {7}) is seen
