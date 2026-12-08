"""Adding Calendar events and reminders by voice, and "undo that" right after.

Events go straight into Calendar. Reminders go to the Reminders app when that is switched on
in Settings; otherwise, or when macOS refuses, a reminder with a time within a day is kept by
SaySo while it is open. The log gets codes and counts only, never the words.
"""

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from sayso.brain.organizer import (
    CALENDAR_ID,
    REMINDERS_ID,
    NewEvent,
    NewReminder,
    Organizer,
    OrganizerError,
    Refused,
    event_time,
    parse_app_reminder,
    parse_event,
    reminder_time,
)
from sayso.brain.reminders import MAX_SECONDS, Reminders, spoken_length
from sayso.brain.when import FindTime
from sayso.extra_reply import ExtraReply
from sayso.storage.config import Config
from sayso.storage.eventlog import EventLog

UNDO_WITHIN_S = 10 * 60
UNDO_HINT = "Say “undo that” to remove it."
NO_TIME_HERE = (
    "Without the Reminders app, SaySo keeps only reminders with a time. "
    "Switch it on in Settings → Shortcuts."
)
TOO_FAR_HERE = "SaySo keeps reminders for up to a day while it is open."
_UNDO = re.compile(r"undo(?: that| it| this)?|(?:delete|remove|cancel) (?:that|this|it|the)(?: event| reminder)?")


def _reply(kind: str, text: str, route: str) -> ExtraReply:
    return ExtraReply("result" if kind == "result" else "notice", text, route)


@dataclass
class Organize:
    organizer: Organizer | None
    find: FindTime
    config: Callable[[], Config]
    log: EventLog
    reminders: Reminders | None = None
    open_calendar: Callable[[], None] = lambda: None
    now: Callable[[], datetime] = datetime.now
    monotonic: Callable[[], float] = time.monotonic
    _made: tuple[str, object, float] | None = field(default=None, init=False)

    # --- undo ---

    def undo(self, request_id: str, command: str) -> ExtraReply | None:
        """Called first for every request: "undo that" counts only straight after an add."""
        made, self._made = self._made, None
        if made is None or not _UNDO.fullmatch(command) or self.organizer is None:
            return None
        kind, item, at = made
        if self.monotonic() - at > UNDO_WITHIN_S:
            return None
        where = "Calendar" if kind == "event" else "Reminders"
        try:
            self.organizer.remove(item)
        except OrganizerError as error:
            self.log.log(request_id, f"{kind}_undo", status="failed")
            return _reply("notice", str(error), f"{kind}_undo")
        self.log.log(request_id, f"{kind}_undo", status="ok")
        return _reply("result", f"Removed it from {where}.", f"{kind}_undo")

    # --- events ---

    def handle(self, request_id: str, heard: str) -> ExtraReply | None:
        if (reply := self._event(request_id, heard)) is not None:
            return reply
        ask = parse_app_reminder(heard, self.find, self.now())
        if ask is None:
            return None
        if isinstance(ask, Refused):
            return _reply("notice", ask.reason, "reminder_refused")
        return self.add_reminder(request_id, ask)

    def _event(self, request_id: str, heard: str) -> ExtraReply | None:
        now = self.now()
        ask = parse_event(heard, self.find, now)
        if ask is None:
            return None
        if isinstance(ask, Refused):
            return _reply("notice", ask.reason, "event_refused")
        if CALENDAR_ID in self.config().blocked_apps:
            return _reply("notice", "Calendar is switched off in SaySo Settings.", "event_refused")
        if self.organizer is None:
            return _reply("notice", "Calendar events need SaySo running on a Mac.", "event_refused")
        try:
            item = self.organizer.add_event(ask)
        except OrganizerError as error:
            self.log.log(request_id, "event_added", status="failed")
            return _reply("notice", str(error), "event_added")
        self._made = ("event", item, self.monotonic())
        self.log.log(request_id, "event_added", status="ok", count=_minutes(ask))
        self.open_calendar()
        return _reply("result", f"Added “{ask.title}” to Calendar.\n{event_time(ask, now)}. {UNDO_HINT}", "event_added")

    # --- reminders ---

    def _use_reminders_app(self) -> bool:
        config = self.config()
        return config.reminders_app and REMINDERS_ID not in config.blocked_apps and self.organizer is not None

    def add_reminder(self, request_id: str, ask: NewReminder) -> ExtraReply:
        if not self._use_reminders_app():
            return self._keep_here(request_id, ask, "")
        assert self.organizer is not None
        try:
            item = self.organizer.add_reminder(ask)
        except OrganizerError as error:
            self.log.log(request_id, "reminder_added", status="failed")
            return self._keep_here(request_id, ask, str(error))
        self._made = ("reminder", item, self.monotonic())
        self.log.log(request_id, "reminder_added", status="ok")
        when = reminder_time(ask, self.now())
        return _reply("result", f"Added “{ask.title}” to Reminders.\n{when} {UNDO_HINT}", "reminder_added")

    def _keep_here(self, request_id: str, ask: NewReminder, why: str) -> ExtraReply:
        """SaySo's own reminder, for one with a time within a day."""
        if self.reminders is None or ask.due is None or not ask.timed:
            return _reply("notice", why or NO_TIME_HERE, "reminder_refused")
        seconds = int((ask.due - self.now()).total_seconds())
        if not 0 < seconds <= MAX_SECONDS:
            return _reply("notice", why or TOO_FAR_HERE, "reminder_refused")
        if not self.reminders.add(seconds, ask.title):
            return _reply("notice", "There are already 20 reminders.", "reminder_full")
        self.log.log(request_id, "reminder_set", count=seconds)
        at = time.strftime("%-I:%M %p", time.localtime(ask.due.timestamp()))
        return _reply("result", f"Reminder set for {spoken_length(seconds)}, at {at}.\n{why}".strip(), "reminder_set")

    def uses_reminders_app(self) -> bool:
        return self._use_reminders_app()


def _minutes(event: NewEvent) -> int:
    return 0 if event.all_day else int((event.end - event.start).total_seconds() // 60)
