"""Plain timers go to the Clock app through the owner's "SaySo Timer" shortcut when that is
switched on; reminders with words, and everything when it is off, stay in SaySo."""

from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from sayso.actions.backend_base import BackendError
from sayso.actions.clock_timer import CLOCK_ID, SHORTCUT, clock_timer_url
from sayso.brain.reminders import Reminders
from sayso.brain.router import RouteContext
from sayso.extras import CLOCK_FAILED, USE_CLOCK, Extras
from sayso.storage.config import Config, load_config, save_config
from sayso.storage.eventlog import EventLog
from tests.fakes import FakeBackend, FakeClock

CONTEXT = RouteContext(apps=(), aliases={}, sites={})
ON = Config(clock_timers=True)


def _extras(tmp_path: Path, config: Config, backend: FakeBackend | None = None) -> tuple[Extras, Reminders, FakeBackend]:
    backend = backend or FakeBackend()
    reminders = Reminders(lambda text: None, start=lambda seconds, call: lambda: None, now=lambda: 0.0)
    log = EventLog(tmp_path / "events.jsonl", FakeClock(), wall=lambda: 0.0)
    return Extras(backend, lambda: config, log, reminders), reminders, backend


def test_the_link_runs_the_shortcut_with_only_the_seconds() -> None:
    parts = urlsplit(clock_timer_url(1200))
    assert (parts.scheme, parts.netloc) == ("shortcuts", "run-shortcut")
    assert parse_qs(parts.query) == {"name": [SHORTCUT], "input": ["text"], "text": ["1200"]}


def test_set_a_timer_goes_to_clock_when_switched_on(tmp_path: Path) -> None:
    extras, reminders, backend = _extras(tmp_path, ON)
    reply = extras.handle("r1", "Set a timer for 20 minutes.", CONTEXT)
    assert reply is not None and reply.text == "Timer sent to Clock for 20 minutes."
    assert reply.route == "clock_timer"
    assert backend.calls_to("open_url") == [clock_timer_url(1200)]
    assert reminders.upcoming() == []  # Clock rings, not SaySo


def test_switched_off_sayso_keeps_the_timer_and_says_where_the_switch_is(tmp_path: Path) -> None:
    extras, reminders, backend = _extras(tmp_path, Config())
    reply = extras.handle("r1", "set a timer for 20 minutes", CONTEXT)
    assert reply is not None and reply.text.startswith("Timer set for 20 minutes, at ")
    assert reply.text.endswith(f"\n{USE_CLOCK}")
    assert backend.calls_to("open_url") == [] and len(reminders.upcoming()) == 1


def test_when_the_link_does_not_open_sayso_keeps_the_timer(tmp_path: Path) -> None:
    broken = FakeBackend(errors={"open_url": BackendError("the link could not be opened")})
    extras, reminders, _ = _extras(tmp_path, ON, broken)
    reply = extras.handle("r1", "set a timer for 5 minutes", CONTEXT)
    assert reply is not None and reply.text.endswith(f"\n{CLOCK_FAILED}")
    assert len(reminders.upcoming()) == 1


def test_reminders_with_words_stay_in_sayso(tmp_path: Path) -> None:
    extras, reminders, backend = _extras(tmp_path, ON)
    reply = extras.handle("r1", "remind me in 20 minutes to stretch", CONTEXT)
    assert reply is not None and reply.route == "reminder_set" and "\n" not in reply.text
    assert backend.calls_to("open_url") == []
    assert [text for _, text in reminders.upcoming()] == ["stretch"]


def test_clock_switched_off_under_apps_is_left_alone(tmp_path: Path) -> None:
    extras, reminders, backend = _extras(tmp_path, Config(clock_timers=True, blocked_apps=(CLOCK_ID,)))
    reply = extras.handle("r1", "set a timer for 1 minute", CONTEXT)
    assert reply is not None and reply.text.startswith("Timer set for 1 minute, at ")
    assert backend.calls_to("open_url") == [] and len(reminders.upcoming()) == 1


def test_cancelling_points_to_clock(tmp_path: Path) -> None:
    extras, _, _ = _extras(tmp_path, ON)
    reply = extras.handle("r1", "cancel my timer", CONTEXT)
    assert reply is not None and reply.text == "No SaySo reminders to cancel.\nTimers in Clock are stopped in Clock."


def test_the_log_has_the_outcome_and_length_only(tmp_path: Path) -> None:
    extras, _, _ = _extras(tmp_path, ON)
    extras.handle("r1", "set a timer for 20 minutes", CONTEXT)
    logged = (tmp_path / "events.jsonl").read_text(encoding="utf-8")
    assert '"status": "sent"' in logged and '"count": 1200' in logged


def test_the_switch_is_off_until_turned_on_and_is_saved(tmp_path: Path) -> None:
    assert Config().clock_timers is False
    save_config(ON, tmp_path / "config.json")
    assert load_config(tmp_path / "config.json").config.clock_timers is True
