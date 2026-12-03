from sayso.actions.backend_base import ActionBackend
from sayso.models import AppInfo
from tests.fakes import FakeBackend


def test_fake_covers_the_whole_backend_interface() -> None:
    wanted = {name for name in vars(ActionBackend) if not name.startswith("_")}
    assert wanted <= set(dir(FakeBackend))


def test_starts_empty_with_no_front_app() -> None:
    backend = FakeBackend()
    assert backend.front_app() is None and backend.calls == []


def test_activate_brings_the_app_forward() -> None:
    notes = AppInfo("Notes", "com.apple.Notes")
    backend = FakeBackend()
    backend.activate(notes)
    assert backend.front_app() == notes and backend.is_running(notes.bundle_id)
