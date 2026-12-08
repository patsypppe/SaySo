"""Calendar events and reminders through Apple's EventKit, and Apple's date reader (macOS only).

Calendar access is "add events only": SaySo can add events but never read the calendar.
Reminders has no such level, so it asks for full access. Each is asked for the first time it is
needed; macOS shows the question, and SaySo waits for the answer.
"""

import threading
from datetime import datetime

import EventKit
import Foundation

from sayso.brain.organizer import NewEvent, NewReminder, OrganizerError
from sayso.brain.when import Found

ASK_TIMEOUT_S = 120  # the owner answering the macOS question
_FULL, _ADD_ONLY, _NOT_ASKED = 3, 4, 0  # EKAuthorizationStatus
_CALENDAR_NO = (
    "SaySo may not add events. Allow it in System Settings → Privacy & Security → Calendars."
)
_REMINDERS_NO = (
    "SaySo may not add reminders. Allow it in System Settings → Privacy & Security → Reminders."
)
_detector_lock = threading.Lock()
_detector: list[object] = []


def _reader() -> object:
    with _detector_lock:
        if not _detector:
            detector, _ = Foundation.NSDataDetector.dataDetectorWithTypes_error_(
                Foundation.NSTextCheckingTypeDate, None
            )
            _detector.append(detector)
        return _detector[0]


def find_time(text: str) -> Found | None:
    """The first date or time in the words, in local time."""
    for match in _reader().matchesInString_options_range_(text, 0, (0, len(text))):
        date = match.date()
        if date is None:
            continue
        start, length = match.range()
        moment = datetime.fromtimestamp(date.timeIntervalSince1970())
        return Found(moment, float(match.duration()), (start, start + length))
    return None


def _ns_date(moment: datetime) -> object:
    return Foundation.NSDate.dateWithTimeIntervalSince1970_(moment.timestamp())


def _ask(request: object) -> bool:
    answered = threading.Event()
    granted: list[bool] = []

    def done(ok: bool, _error: object) -> None:
        granted.append(bool(ok))
        answered.set()

    request(done)
    return answered.wait(ASK_TIMEOUT_S) and granted == [True]


class MacOrganizer:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._store = EventKit.EKEventStore.alloc().init()

    def _allowed(self, kind: int, allowed: tuple[int, ...], no: str) -> object:
        status = EventKit.EKEventStore.authorizationStatusForEntityType_(kind)
        if status == _NOT_ASKED:
            store = self._store
            request = (
                store.requestWriteOnlyAccessToEventsWithCompletion_
                if kind == EventKit.EKEntityTypeEvent
                else store.requestFullAccessToRemindersWithCompletion_
            )
            if not _ask(request):
                raise OrganizerError(no)
            self._store = EventKit.EKEventStore.alloc().init()  # a new store sees the new access
        elif status not in allowed:
            raise OrganizerError(no)
        return self._store

    def add_event(self, event: NewEvent) -> object:
        with self._lock:
            store = self._allowed(EventKit.EKEntityTypeEvent, (_FULL, _ADD_ONLY), _CALENDAR_NO)
            calendar = store.defaultCalendarForNewEvents()
            if calendar is None:
                raise OrganizerError("Calendar has no default calendar. Choose one in Calendar → Settings.")
            item = EventKit.EKEvent.eventWithEventStore_(store)
            item.setTitle_(event.title)
            item.setAllDay_(event.all_day)
            item.setStartDate_(_ns_date(event.start))
            item.setEndDate_(_ns_date(event.end))
            item.setCalendar_(calendar)
            ok, _error = store.saveEvent_span_commit_error_(item, EventKit.EKSpanThisEvent, True, None)
            if not ok:
                raise OrganizerError("Calendar did not save the event.")
            return item

    def add_reminder(self, reminder: NewReminder) -> object:
        with self._lock:
            store = self._allowed(EventKit.EKEntityTypeReminder, (_FULL,), _REMINDERS_NO)
            calendar = store.defaultCalendarForNewReminders()
            if calendar is None:
                raise OrganizerError("Reminders has no default list. Choose one in Reminders → Settings.")
            item = EventKit.EKReminder.reminderWithEventStore_(store)
            item.setTitle_(reminder.title)
            item.setCalendar_(calendar)
            if reminder.due is not None:
                units = Foundation.NSCalendarUnitYear | Foundation.NSCalendarUnitMonth | Foundation.NSCalendarUnitDay
                if reminder.timed:
                    units |= Foundation.NSCalendarUnitHour | Foundation.NSCalendarUnitMinute
                due = _ns_date(reminder.due)
                item.setDueDateComponents_(Foundation.NSCalendar.currentCalendar().components_fromDate_(units, due))
                if reminder.timed:
                    item.addAlarm_(EventKit.EKAlarm.alarmWithAbsoluteDate_(due))
            ok, _error = store.saveReminder_commit_error_(item, True, None)
            if not ok:
                raise OrganizerError("Reminders did not save it.")
            return item

    def remove(self, item: object) -> None:
        with self._lock:
            if isinstance(item, EventKit.EKReminder):
                ok, _error = self._store.removeReminder_commit_error_(item, True, None)
            else:
                ok, _error = self._store.removeEvent_span_commit_error_(item, EventKit.EKSpanThisEvent, True, None)
            if not ok:
                raise OrganizerError("It could not be removed. Delete it in the app.")
