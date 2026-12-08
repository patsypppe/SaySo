"""Calendar events and reminders from spoken words. Pure: no macOS imports.

"make an event called dentist tomorrow at 3", "add lunch with Sam to my calendar friday 1 to
2pm", "remind me to call mom tomorrow at 5", "add milk to my reminders". The event or reminder
is written straight into Calendar or Reminders by an `Organizer`, never by clicking, so the
name and the time cannot be left out.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from sayso.brain.when import FindTime, read_when
from sayso.safety import sanitize_text

CALENDAR_ID = "com.apple.iCal"
REMINDERS_ID = "com.apple.reminders"
DEFAULT_LENGTH = timedelta(hours=1)
MAX_TITLE = 120
SAY_WHEN = "Say when, such as “tomorrow at 3”."
SAY_WHAT = "Say what it is for, such as “remind me to call mom”."
NO_REPEATS = "SaySo makes one event at a time. Set repeats in Calendar."


@dataclass(frozen=True)
class NewEvent:
    title: str
    start: datetime
    end: datetime
    all_day: bool


@dataclass(frozen=True)
class NewReminder:
    title: str
    due: datetime | None
    timed: bool  # False: due that day, no alarm time


@dataclass(frozen=True)
class Refused:
    reason: str


class OrganizerError(Exception):
    """The message is for the owner, such as where to allow access."""


class Organizer(Protocol):
    def add_event(self, event: NewEvent) -> object: ...
    def add_reminder(self, reminder: NewReminder) -> object: ...
    def remove(self, item: object) -> None: ...


_POLITE = re.compile(r"^(?:(?:please|hey|can you|could you|would you|will you)[ ,]+)+", re.I)
_EVENT = re.compile(
    r"(?:make|create|add|schedule|set up|book|put)(?: me)? (?:a |an )?(?:new )?(?:calendar )?"
    r"(?P<noun>event|meeting|appointment)\b ?(?P<rest>.*)",
    re.I,
)
_TO_CALENDAR = re.compile(r"(?:add|put) (?P<rest>.+?) (?:to|on|in|into) (?:my |the )?calendar\b ?(?P<more>.*)", re.I)
_SCHEDULE = re.compile(r"schedule (?P<rest>.+)", re.I)
_NOT_EVENTS = re.compile(r"(?:send|the email|this email|an email|a message|the message)\b", re.I)
_REMINDERS = (
    re.compile(r"remind me (?:to |that |about )?(?P<rest>.+)", re.I),
    re.compile(r"(?:add|make|create|set) (?:a |an )?(?:new )?reminder (?:to |that |about |called |for )?(?P<rest>.+)", re.I),
    re.compile(
        r"(?:add|put) (?P<rest>.+?) (?:to|on|in) (?:my |the )?(?:reminders|reminders list|to ?do list|todo list)\b ?(?P<more>.*)",
        re.I,
    ),
)
_REPEATS = re.compile(r"\bevery\b|\beach (?:day|week|month)\b|\bdaily\b|\bweekly\b|\bmonthly\b", re.I)
_LEAD = re.compile(
    r"^(?:(?:to|on|in) (?:my |the )?calendar|called|named|titled|with the title|for|about|to|that|"
    r"on|at|a|an)\s+",
    re.I,
)
_TAIL = re.compile(r"\s+(?:on|at|from|for|by|starting|beginning|this|next|to|until)$", re.I)


def _plain(text: str) -> str:
    return _POLITE.sub("", " ".join(text.split())).strip(" .!?,")


def _title(words: str) -> str:
    words = sanitize_text(words).strip(" .,!?;:\"“”'")
    while True:
        shorter = _TAIL.sub("", _LEAD.sub("", words)).strip(" .,!?;:")
        if shorter == words:
            break
        words = shorter
    words = words[:MAX_TITLE].strip()
    return words[:1].upper() + words[1:]


def _rest(found: re.Match[str]) -> str:
    return " ".join(part for part in (found["rest"], found.groupdict().get("more")) if part)


def parse_event(text: str, find: FindTime, now: datetime) -> NewEvent | Refused | None:
    """None when the words are not about a calendar event."""
    text = _plain(text)
    for pattern, needs_time in ((_EVENT, False), (_TO_CALENDAR, False), (_SCHEDULE, True)):
        found = pattern.fullmatch(text)
        if found is None:
            continue
        rest = _rest(found)
        if pattern is _SCHEDULE and _NOT_EVENTS.match(rest):
            return None
        if _REPEATS.search(rest):
            return Refused(NO_REPEATS)
        when = read_when(rest, find, now)
        if when is None:
            return None if needs_time else Refused(SAY_WHEN)
        noun = (found.groupdict().get("noun") or "event").capitalize()
        title = _title(when.rest) or noun
        if title.casefold().startswith("with "):  # "a meeting with the team"
            title = f"{noun} w{title[1:]}"
        if not when.timed:
            day = when.start.replace(hour=0, minute=0, second=0, microsecond=0)
            return NewEvent(title, day, day, True)
        end = when.end if when.end and when.end > when.start else when.start + DEFAULT_LENGTH
        return NewEvent(title, when.start, end, False)
    return None


def parse_app_reminder(text: str, find: FindTime, now: datetime) -> NewReminder | Refused | None:
    """A reminder for the Reminders app, with or without a time. None when not about one."""
    text = _plain(text)
    for pattern in _REMINDERS:
        found = pattern.fullmatch(text)
        if found is None:
            continue
        rest = _rest(found)
        when = read_when(rest, find, now)
        title = _title(when.rest if when else rest)
        if not title:
            return Refused(SAY_WHAT)
        if when is None:
            return NewReminder(title, None, False)
        return NewReminder(title, when.start, when.timed)
    return None


def _day(moment: datetime, now: datetime) -> str:
    days = (moment.date() - now.date()).days
    if days == 0:
        return "Today"
    if days == 1:
        return "Tomorrow"
    if 1 < days < 7:
        return moment.strftime("%A")
    return moment.strftime("%A, %B %-d")


def _clock(moment: datetime) -> str:
    return moment.strftime("%-I:%M %p") if moment.minute else moment.strftime("%-I %p")


def event_time(event: NewEvent, now: datetime) -> str:
    """"Tomorrow, 3 PM to 4 PM", or "Friday, all day"."""
    if event.all_day:
        return f"{_day(event.start, now)}, all day"
    if event.end.date() != event.start.date():
        return f"{_day(event.start, now)} {_clock(event.start)} to {_day(event.end, now)} {_clock(event.end)}"
    return f"{_day(event.start, now)}, {_clock(event.start)} to {_clock(event.end)}"


def reminder_time(reminder: NewReminder, now: datetime) -> str:
    if reminder.due is None:
        return "No due time."
    day = _day(reminder.due, now)
    if not reminder.timed:
        return f"Due {day.lower() if day in ('Today', 'Tomorrow') else day}."
    return f"{day} at {_clock(reminder.due)}."
