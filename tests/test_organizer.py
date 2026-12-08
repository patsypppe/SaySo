"""Calendar events and reminders from spoken words (pure; a stand-in reads the dates)."""

from datetime import datetime, timedelta

import pytest

from sayso.brain.organizer import (
    NO_REPEATS,
    SAY_WHAT,
    SAY_WHEN,
    NewEvent,
    NewReminder,
    Refused,
    event_time,
    parse_app_reminder,
    parse_event,
    reminder_time,
)
from sayso.brain.when import Found, read_when

NOW = datetime(2026, 12, 7, 14, 0)  # a Monday, 2 PM
TOMORROW_3 = datetime(2026, 12, 8, 15, 0)
FRIDAY_1 = datetime(2026, 12, 11, 13, 0)
TOMORROW = datetime(2026, 12, 8, 12, 0)  # the reader gives noon for a day with no time
TODAY_7 = datetime(2026, 12, 7, 19, 0)


KNOWN = {
    "tomorrow at 3": (TOMORROW_3, 0.0),
    "friday 1 to 2pm": (FRIDAY_1, 3600.0),
    "today at 7": (TODAY_7, 0.0),
    "dinner today at 7": (TODAY_7, 0.0),  # the reader takes the meal as part of the time
    "tomorrow": (TOMORROW, 0.0),
}


class FakeFind:
    """Finds the first phrase it knows, as Apple's reader would."""

    def __call__(self, text: str) -> Found | None:
        lowered = text.casefold()
        for phrase, (start, seconds) in KNOWN.items():
            if (at := lowered.find(phrase)) >= 0:
                return Found(start, seconds, (at, at + len(phrase)))
        return None


FIND = FakeFind()


def event(said: str) -> NewEvent | Refused | None:
    return parse_event(said, FIND, NOW)


# --- events ---


@pytest.mark.parametrize(
    ("said", "title", "start", "end"),
    [
        ("make an event called dentist tomorrow at 3", "Dentist", TOMORROW_3, TOMORROW_3 + timedelta(hours=1)),
        ("Create a new event called Dentist tomorrow at 3.", "Dentist", TOMORROW_3, TOMORROW_3 + timedelta(hours=1)),
        ("add lunch with Sam to my calendar friday 1 to 2pm", "Lunch with Sam", FRIDAY_1, FRIDAY_1 + timedelta(hours=1)),
        ("schedule a meeting tomorrow at 3 for 2 hours", "Meeting", TOMORROW_3, TOMORROW_3 + timedelta(hours=2)),
        ("schedule a call with Priya tomorrow at 3 for 30 minutes", "Call with Priya", TOMORROW_3, TOMORROW_3 + timedelta(minutes=30)),
        ("put dinner today at 7 on my calendar", "Dinner", TODAY_7, TODAY_7 + timedelta(hours=1)),
        ("can you add an appointment tomorrow at 3", "Appointment", TOMORROW_3, TOMORROW_3 + timedelta(hours=1)),
        ("set up a meeting with Sam tomorrow at 3", "Meeting with Sam", TOMORROW_3, TOMORROW_3 + timedelta(hours=1)),
        ("add an event to my calendar called standup tomorrow at 3", "Standup", TOMORROW_3, TOMORROW_3 + timedelta(hours=1)),
        ("make an event called review at 7", "Review", TODAY_7, TODAY_7 + timedelta(hours=1)),
    ],
)
def test_events_get_their_name_and_time(said: str, title: str, start: datetime, end: datetime) -> None:
    assert event(said) == NewEvent(title, start, end, False)


def test_a_day_with_no_time_is_all_day() -> None:
    day = datetime(2026, 12, 8)
    assert event("add gym to my calendar tomorrow") == NewEvent("Gym", day, day, True)


def test_no_time_is_asked_for_not_guessed() -> None:
    assert event("make a new event called dentist") == Refused(SAY_WHEN)
    assert event("make a new event") == Refused(SAY_WHEN)


def test_repeating_events_are_left_to_calendar() -> None:
    assert event("make an event called standup every monday at 9") == Refused(NO_REPEATS)


@pytest.mark.parametrize(
    "said",
    ["open calendar", "schedule send this email tomorrow at 3", "schedule", "what's on my calendar",
     "schedule something", "make a new folder called test in desktop"],
)
def test_other_words_are_not_events(said: str) -> None:
    assert event(said) is None


# --- reminders ---


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("remind me to call mom tomorrow at 3", NewReminder("Call mom", TOMORROW_3, True)),
        ("remind me tomorrow at 3 to call mom", NewReminder("Call mom", TOMORROW_3, True)),
        ("remind me to buy milk", NewReminder("Buy milk", None, False)),
        ("add buy milk to my reminders", NewReminder("Buy milk", None, False)),
        ("add a reminder to water the plants tomorrow", NewReminder("Water the plants", TOMORROW, False)),
        ("remind me in 2 hours to stretch", NewReminder("Stretch", NOW + timedelta(hours=2), True)),
    ],
)
def test_reminders_for_the_reminders_app(said: str, expected: NewReminder) -> None:
    assert parse_app_reminder(said, FIND, NOW) == expected


def test_a_reminder_needs_words() -> None:
    assert parse_app_reminder("remind me tomorrow at 3", FIND, NOW) == Refused(SAY_WHAT)


@pytest.mark.parametrize("said", ["what reminders do I have", "open reminders", "set a timer for 5 minutes"])
def test_other_words_are_not_reminders(said: str) -> None:
    assert parse_app_reminder(said, FIND, NOW) is None


# --- how the time is shown ---


def test_event_times_read_plainly() -> None:
    assert event_time(NewEvent("x", TOMORROW_3, TOMORROW_3 + timedelta(hours=1), False), NOW) == "Tomorrow, 3 PM to 4 PM"
    assert event_time(NewEvent("x", FRIDAY_1, FRIDAY_1 + timedelta(minutes=90), False), NOW) == "Friday, 1 PM to 2:30 PM"
    later = datetime(2026, 12, 21)
    assert event_time(NewEvent("x", later, later, True), NOW) == "Monday, December 21, all day"


def test_reminder_times_read_plainly() -> None:
    assert reminder_time(NewReminder("x", TOMORROW_3, True), NOW) == "Tomorrow at 3 PM."
    assert reminder_time(NewReminder("x", TOMORROW, False), NOW) == "Due tomorrow."
    assert reminder_time(NewReminder("x", None, False), NOW) == "No due time."


# --- the time reader's own rules ---


def test_relative_times_and_lengths() -> None:
    when = read_when("in 20 minutes for an hour", FIND, NOW)
    assert when is not None and when.start == NOW + timedelta(minutes=20)
    assert when.end == NOW + timedelta(minutes=80) and when.rest == ""


def test_nothing_to_find_is_none() -> None:
    assert read_when("dentist", FIND, NOW) is None
