from sayso.models import Action, ActionName, ActionResult, AppInfo
from tests.fakes import FakeBackend


def test_records_actions_and_returns_queued_results():
    notes = AppInfo("Notes", "com.apple.Notes")
    backend = FakeBackend(front=notes, results=[ActionResult("failed", "x")])
    action = Action(ActionName.NEW_TAB)
    assert backend.front_app() == notes
    assert backend.perform(action) == ActionResult("failed", "x")
    assert backend.perform(action) == ActionResult("verified")
    assert backend.performed == (action, action)


def test_starts_empty_with_no_front_app():
    backend = FakeBackend()
    assert backend.front_app() is None and backend.performed == ()
