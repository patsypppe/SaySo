"""Adding events and reminders by voice, end to end, with a stand-in for Calendar and Reminders."""

from datetime import datetime, timedelta
from pathlib import Path

from sayso.brain.organizer import (
    CALENDAR_ID,
    REMINDERS_ID,
    NewEvent,
    NewReminder,
    OrganizerError,
)
from sayso.brain.reminders import Reminders
from sayso.brain.router import RouteContext
from sayso.extras import Extras
from sayso.organize import NO_TIME_HERE, Organize
from sayso.storage.config import Config
from sayso.storage.eventlog import EventLog
from tests.fakes import FakeBackend, FakeClock
from tests.test_organizer import FIND, NOW, TOMORROW_3

CONTEXT = RouteContext(apps=(), aliases={}, sites={})


class FakeOrganizer:
    def __init__(self, error: str = "") -> None:
        self.error = error
        self.items: list[object] = []

    def add_event(self, event: NewEvent) -> object:
        return self._add(event)

    def add_reminder(self, reminder: NewReminder) -> object:
        return self._add(reminder)

    def _add(self, item: object) -> object:
        if self.error:
            raise OrganizerError(self.error)
        self.items.append(item)
        return item

    def remove(self, item: object) -> None:
        self.items.remove(item)


class Rig:
    def __init__(self, tmp_path: Path, config: Config | None = None, error: str = "") -> None:
        self.organizer = FakeOrganizer(error)
        self.opened: list[bool] = []
        self.time = 0.0
        self.log_path = tmp_path / "events.jsonl"
        log = EventLog(self.log_path, FakeClock(), wall=lambda: 0.0)
        self.reminders = Reminders(lambda text: None, start=lambda seconds, call: lambda: None, now=lambda: 0.0)
        self.organize = Organize(
            self.organizer, FIND, lambda: config or Config(), log, self.reminders,
            open_calendar=lambda: self.opened.append(True), now=lambda: NOW, monotonic=lambda: self.time,
        )
        self.extras = Extras(FakeBackend(), lambda: config or Config(), log, self.reminders, organize=self.organize)

    def say(self, words: str):
        return self.extras.handle("r1", words, CONTEXT)


def test_an_event_is_written_with_its_name_and_time_and_calendar_opens(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    reply = rig.say("make an event called dentist tomorrow at 3")
    assert rig.organizer.items == [NewEvent("Dentist", TOMORROW_3, TOMORROW_3 + timedelta(hours=1), False)]
    assert reply is not None and reply.kind == "result"
    assert reply.text == "Added “Dentist” to Calendar.\nTomorrow, 3 PM to 4 PM. Say “undo that” to remove it."
    assert rig.opened == [True]


def test_undo_that_removes_it(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.say("make an event called dentist tomorrow at 3")
    reply = rig.say("undo that")
    assert reply is not None and reply.text == "Removed it from Calendar."
    assert rig.organizer.items == []


def test_undo_counts_only_straight_after(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.say("make an event called dentist tomorrow at 3")
    rig.say("open notes")  # anything else in between
    assert rig.say("undo that") is None  # left to the rest of SaySo
    assert len(rig.organizer.items) == 1


def test_undo_runs_out(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.say("make an event called dentist tomorrow at 3")
    rig.time += 11 * 60
    assert rig.say("undo that") is None and len(rig.organizer.items) == 1


def test_no_time_is_asked_for_and_nothing_is_added(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    reply = rig.say("make a new event")
    assert reply is not None and reply.kind == "notice" and "Say when" in reply.text
    assert rig.organizer.items == [] and rig.opened == []


def test_calendar_switched_off_is_respected(tmp_path: Path) -> None:
    rig = Rig(tmp_path, Config(blocked_apps=(CALENDAR_ID,)))
    reply = rig.say("make an event called dentist tomorrow at 3")
    assert reply is not None and reply.text == "Calendar is switched off in SaySo Settings."
    assert rig.organizer.items == []


def test_refused_access_is_explained(tmp_path: Path) -> None:
    rig = Rig(tmp_path, error="SaySo may not add events. Allow it in System Settings.")
    reply = rig.say("make an event called dentist tomorrow at 3")
    assert reply is not None and reply.kind == "notice" and reply.text.startswith("SaySo may not add events")


def test_reminders_go_to_the_reminders_app(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    reply = rig.say("remind me to call mom tomorrow at 3")
    assert rig.organizer.items == [NewReminder("Call mom", TOMORROW_3, True)]
    assert reply is not None and reply.text == "Added “Call mom” to Reminders.\nTomorrow at 3 PM. Say “undo that” to remove it."
    assert rig.reminders.upcoming() == []


def test_in_twenty_minutes_also_goes_to_the_app(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    reply = rig.say("remind me in 20 minutes to stretch")
    assert reply is not None and reply.route == "reminder_added"
    [added] = rig.organizer.items
    assert isinstance(added, NewReminder) and added.title == "Stretch" and added.timed


def test_plain_timers_never_go_to_reminders(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    reply = rig.say("set a timer for 5 minutes")
    assert reply is not None and reply.route == "reminder_set"
    assert rig.organizer.items == [] and len(rig.reminders.upcoming()) == 1


def test_switched_off_a_reminder_with_a_time_stays_in_sayso(tmp_path: Path) -> None:
    rig = Rig(tmp_path, Config(reminders_app=False))
    reply = rig.say("remind me in 20 minutes to stretch")
    assert reply is not None and reply.text.startswith("Reminder set for 20 minutes, at ")
    assert rig.organizer.items == [] and [text for _, text in rig.reminders.upcoming()] == ["stretch"]


def test_switched_off_a_reminder_without_a_time_is_explained(tmp_path: Path) -> None:
    rig = Rig(tmp_path, Config(reminders_app=False))
    reply = rig.say("remind me to buy milk")
    assert reply is not None and reply.text == NO_TIME_HERE


def test_reminders_blocked_under_apps_stay_in_sayso(tmp_path: Path) -> None:
    rig = Rig(tmp_path, Config(blocked_apps=(REMINDERS_ID,)))
    rig.say("remind me in 20 minutes to stretch")
    assert rig.organizer.items == [] and len(rig.reminders.upcoming()) == 1


def test_when_reminders_refuses_sayso_keeps_it_and_says_why(tmp_path: Path) -> None:
    rig = Rig(tmp_path, error="SaySo may not add reminders. Allow it in System Settings.")
    reply = rig.say("remind me in 20 minutes to stretch")
    assert reply is not None and reply.text.endswith("\nSaySo may not add reminders. Allow it in System Settings.")
    assert len(rig.reminders.upcoming()) == 1


def test_listing_points_to_the_reminders_app(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    reply = rig.say("what reminders do I have")
    assert reply is not None and reply.text == "No reminders set.\nReminders you add by voice are in the Reminders app."


def test_the_log_never_has_the_words(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.say("make an event called dentist tomorrow at 3")
    rig.say("remind me to call mom tomorrow at 3")
    logged = rig.log_path.read_text(encoding="utf-8")
    assert "event_added" in logged and "reminder_added" in logged
    assert "entist" not in logged and "mom" not in logged


def test_other_words_go_on_to_the_router(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    assert rig.say("open calendar") is None and rig.say("undo that") is None
    assert isinstance(datetime.now(), datetime)
