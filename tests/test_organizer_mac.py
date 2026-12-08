"""Spoken events and reminders through Apple's real date reader. Nothing is added to Calendar or
Reminders and no access is asked for. Run with SAYSO_MAC_TESTS=1."""

from datetime import datetime, timedelta

import pytest

from sayso.brain.organizer import NewEvent, NewReminder, parse_app_reminder, parse_event

pytestmark = pytest.mark.mac


@pytest.fixture(scope="module")
def find():
    from sayso.actions.mac_organizer import find_time

    return find_time


def _at(days: int, hour: int, minute: int = 0) -> datetime:
    day = datetime.now() + timedelta(days=days)
    return day.replace(hour=hour, minute=minute, second=0, microsecond=0)


def _event(said: str, find) -> NewEvent:
    found = parse_event(said, find, datetime.now())
    assert isinstance(found, NewEvent), found
    return found


def test_a_named_event_tomorrow_at_3(find) -> None:
    made = _event("make an event called dentist tomorrow at 3", find)
    assert (made.title, made.start, made.end, made.all_day) == ("Dentist", _at(1, 15), _at(1, 16), False)


def test_a_range_today(find) -> None:
    made = _event("make an event called project review from 3 to 4:30 pm today", find)
    assert (made.title, made.start, made.end) == ("Project review", _at(0, 15), _at(0, 16, 30))


def test_a_length_after_the_time(find) -> None:
    made = _event("schedule a meeting with the design team tomorrow at 10am for 2 hours", find)
    assert (made.title, made.start, made.end) == ("Meeting with the design team", _at(1, 10), _at(1, 12))


def test_a_meal_keeps_its_name(find) -> None:
    made = _event("add dinner today at 7pm to my calendar", find)
    assert (made.title, made.start) == ("Dinner", _at(0, 19))


def test_a_day_alone_is_all_day(find) -> None:
    made = _event("add gym to my calendar tomorrow", find)
    assert (made.title, made.all_day, made.start) == ("Gym", True, _at(1, 0))


def test_a_reminder_with_a_time(find) -> None:
    made = parse_app_reminder("remind me to call mom tomorrow at 5", find, datetime.now())
    assert made == NewReminder("Call mom", _at(1, 17), True)
