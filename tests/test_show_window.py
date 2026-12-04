"""Whatever SaySo is working on comes up in front, where the owner can watch it."""

from sayso.actions.agent_actions import AgentActions
from sayso.actions.executor import CancelToken, Executor
from sayso.models import Action, ActionName, AppInfo
from sayso.storage.config import Config
from tests.fakes import FakeBackend, FakeClock
from tests.rig import NOTES

BROWSER = AppInfo("Google Chrome", "com.google.Chrome")
OPEN_NOTES = Action(ActionName.OPEN_APP, {"name": NOTES.name, "bundle_id": NOTES.bundle_id})
SEARCH = Action(ActionName.SEARCH_GOOGLE, {"query": "weather"})


def browsing(**options: object) -> FakeBackend:
    options.setdefault("front", NOTES)
    return FakeBackend(running=(NOTES, BROWSER), default_browser=BROWSER, **options)


def run(backend: FakeBackend, action: Action, token: CancelToken | None = None) -> str:
    executor = Executor(backend, FakeClock(), Config())
    return executor.run(action, token or CancelToken()).status


def test_opening_an_app_puts_its_window_on_screen() -> None:
    backend = FakeBackend(front=BROWSER, running=(NOTES,))
    assert run(backend, OPEN_NOTES) == "verified"
    assert backend.calls_to("show_window") == [NOTES]


def test_an_app_already_in_front_still_has_its_window_shown() -> None:
    backend = FakeBackend(front=NOTES, running=(NOTES,))
    assert run(backend, OPEN_NOTES) == "verified"
    assert backend.calls_to("show_window") == [NOTES]


def test_a_search_brings_the_browser_forward() -> None:
    backend = browsing()
    assert run(backend, SEARCH) == "sent_unconfirmed"
    assert backend.changes() == ["open_url", "force_front", "show_window"]
    assert backend.front == BROWSER


def test_a_search_with_no_known_browser_still_opens_the_link() -> None:
    backend = FakeBackend(front=NOTES)
    assert run(backend, SEARCH) == "sent_unconfirmed"
    assert backend.changes() == ["open_url"]


def test_a_browser_that_will_not_come_forward_is_still_reported_as_sent() -> None:
    backend = browsing(force_works=False)
    assert run(backend, SEARCH) == "sent_unconfirmed"
    assert backend.changes()[0] == "open_url"


def test_a_cancelled_search_changes_nothing() -> None:
    token = CancelToken()
    token.cancel()
    backend = browsing()
    assert run(backend, SEARCH, token) == "cancelled"
    assert backend.changes() == []


def test_the_agent_brings_the_browser_forward_and_can_work_in_it() -> None:
    backend = browsing()
    actions = AgentActions(backend, Executor(backend, FakeClock(), Config()), (NOTES, BROWSER))
    actions.begin(CancelToken())
    assert actions.run("open_url", {"url": "https://example.com"}).ok
    assert backend.changes() == ["open_url", "force_front", "show_window"]
    assert actions.front == BROWSER
    assert actions.run("press_keys", {"keys": "tab"}).ok


def test_the_agent_still_refuses_a_link_that_is_not_allowed() -> None:
    backend = browsing()
    actions = AgentActions(backend, Executor(backend, FakeClock(), Config()), (NOTES,))
    actions.begin(CancelToken())
    assert not actions.run("open_url", {"url": "file:///etc/passwd"}).ok
    assert backend.changes() == []
