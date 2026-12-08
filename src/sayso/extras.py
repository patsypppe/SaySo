"""Requests answered before the router: timers and reminders, Calendar events, the clipboard,
and rewriting the selection.

Each returns None for words that are not its own, so they go on to the router as before.
Nothing here logs the owner's words, the clipboard or the selection: only codes and counts.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta

from sayso.actions.backend_base import ActionBackend, BackendError
from sayso.actions.clock_timer import CLOCK_ID, SHORTCUT, clock_timer_url
from sayso.brain.everyday import wants_clipboard_forgotten, wants_clipboard_shown
from sayso.brain.hints import may_read_front
from sayso.brain.model_client import ModelError
from sayso.brain.organizer import NewReminder
from sayso.brain.reminders import Ask, Reminders, parse_reminder, spoken_length
from sayso.brain.rewrite import (
    MAX_SELECTION,
    ChatModel,
    PendingRewrite,
    parse_rewrite,
    rewrite,
    wants_drop,
    wants_keep,
)
from sayso.brain.router import RouteContext
from sayso.extra_reply import ExtraReply
from sayso.models import Action, ActionName
from sayso.organize import Organize
from sayso.storage.config import Config
from sayso.storage.eventlog import EventLog

MAX_SHOWN = 160  # characters of the clipboard or a rewrite shown in the overlay
USE_CLOCK = "To use the Clock app, see Settings → Shortcuts."
CLOCK_FAILED = f"The “{SHORTCUT}” shortcut did not open, so SaySo will alert you."

IN_REMINDERS_APP = "Reminders you add by voice are in the Reminders app."
__all__ = ["ExtraReply", "Extras"]


def _short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= MAX_SHOWN else text[: MAX_SHOWN - 1].rstrip() + "…"


def _clock_time(seconds_from_now: float) -> str:
    return time.strftime("%-I:%M %p", time.localtime(time.time() + seconds_from_now))


@dataclass
class Extras:
    backend: ActionBackend
    config: Callable[[], Config]
    log: EventLog
    reminders: Reminders | None = None
    model: Callable[[], ChatModel | None] = lambda: None
    pending: PendingRewrite = field(default_factory=PendingRewrite)
    organize: Organize | None = None  # Calendar events and the Reminders app

    def handle(self, request_id: str, heard: str, context: RouteContext) -> ExtraReply | None:
        command = " ".join(heard.casefold().split()).strip(" .!?,")
        if self.organize is not None and (undone := self.organize.undo(request_id, command)) is not None:
            return undone
        if (reply := self._reminder(request_id, command, context)) is not None:
            return reply
        if self.organize is not None and (added := self.organize.handle(request_id, heard)) is not None:
            return added
        for answer in (self._clipboard, self._keep_or_drop):
            if (reply := answer(request_id, command, context)) is not None:
                return reply
        return self._rewrite(request_id, command, context)

    # --- reminders ---

    def _reminder(self, request_id: str, command: str, context: RouteContext) -> ExtraReply | None:
        ask = parse_reminder(command)
        if ask is None or self.reminders is None:
            return None
        if ask.kind == "cancel":
            count = self.reminders.cancel_all()
            text = f"Cancelled {count} reminder{'s' if count != 1 else ''}." if count else "No reminders to cancel."
            if not count and self._use_clock():
                text = "No SaySo reminders to cancel.\nTimers in Clock are stopped in Clock."
            elif not count and self._uses_reminders_app():
                text = f"No SaySo timers to cancel.\n{IN_REMINDERS_APP}"
            return ExtraReply("result", text, "reminder_cancel")
        if ask.kind == "list":
            upcoming = self.reminders.upcoming()
            if not upcoming:
                more = f"\n{IN_REMINDERS_APP}" if self._uses_reminders_app() else ""
                return ExtraReply("result", f"No reminders set.{more}", "reminder_list")
            listed = "; ".join(f"{_short(text) or 'timer'} at {_clock_time(left)}" for left, text in upcoming[:3])
            more = f" and {len(upcoming) - 3} more" if len(upcoming) > 3 else ""
            return ExtraReply("result", f"{listed}{more}.", "reminder_list")
        return self._set(request_id, ask)

    def _set(self, request_id: str, ask: Ask) -> ExtraReply:
        """A plain timer goes to Clock and a reminder to Reminders when those are switched on."""
        if ask.text and self.organize is not None and self.organize.uses_reminders_app():
            due = self.organize.now() + timedelta(seconds=ask.seconds)
            return self.organize.add_reminder(request_id, NewReminder(ask.text[:1].upper() + ask.text[1:], due, True))
        note = USE_CLOCK if not ask.text else ""
        if not ask.text and self._use_clock():
            try:
                self.backend.open_url(clock_timer_url(ask.seconds))
            except BackendError:
                self.log.log(request_id, "clock_timer", status="failed", count=ask.seconds)
                note = CLOCK_FAILED
            else:
                self.log.log(request_id, "clock_timer", status="sent", count=ask.seconds)
                return ExtraReply("result", f"Timer sent to Clock for {spoken_length(ask.seconds)}.", "clock_timer")
        assert self.reminders is not None
        if not self.reminders.add(ask.seconds, ask.text):
            return ExtraReply("notice", "There are already 20 reminders.", "reminder_full")
        self.log.log(request_id, "reminder_set", count=ask.seconds)
        when = f"{spoken_length(ask.seconds)}, at {_clock_time(ask.seconds)}"
        kind = "Reminder" if ask.text else "Timer"
        return ExtraReply("result", f"{kind} set for {when}.\n{note}".strip(), "reminder_set")

    def _uses_reminders_app(self) -> bool:
        return self.organize is not None and self.organize.uses_reminders_app()

    def _use_clock(self) -> bool:
        config = self.config()
        return config.clock_timers and CLOCK_ID not in config.blocked_apps

    # --- the clipboard ---

    def _clipboard(self, request_id: str, command: str, context: RouteContext) -> ExtraReply | None:
        if wants_clipboard_forgotten(command):
            self.backend.forget_clipboard()
            return ExtraReply("result", "Copy history cleared.", "clipboard_forget")
        if not wants_clipboard_shown(command):
            return None
        if not self.config().clipboard_history:
            return ExtraReply("notice", "Copy history is switched off in SaySo Settings.", "clipboard_off")
        clips = self.backend.clipboard_history()
        if not clips:
            return ExtraReply("result", "Nothing copied that SaySo can show.", "clipboard_show")
        return ExtraReply("result", f"Clipboard: “{_short(clips[0])}”", "clipboard_show")

    # --- rewriting the selection ---

    def _keep_or_drop(self, request_id: str, command: str, context: RouteContext) -> ExtraReply | None:
        if wants_drop(command) and self.pending.drop():
            return ExtraReply("result", "Discarded. The text was not changed.", "rewrite_drop")
        if not wants_keep(command):
            return None
        pending = self.pending.take()
        if pending is None:
            return None
        front = context.front_app
        changed = ExtraReply("notice", "The selection changed, so nothing was replaced.", "rewrite_changed")
        if front is None or front.bundle_id != pending.app_id:
            return changed
        try:
            selected = self.backend.front_details(front).selection
        except BackendError:
            return changed
        if selected != pending.original:
            return changed
        typed = Action(ActionName.TYPE_TEXT, {"text": pending.new, "bundle_id": front.bundle_id, "name": front.name})
        return ExtraReply("result", "", "rewrite_keep", (typed,))

    def _rewrite(self, request_id: str, command: str, context: RouteContext) -> ExtraReply | None:
        instruction = parse_rewrite(command)
        if instruction is None or "window" in command or "screen" in command:
            return None
        front, config = context.front_app, self.config()
        if front is None or not may_read_front(front, config):
            return None
        try:
            selection = self.backend.front_details(front).selection
        except BackendError:
            return None
        if not selection.strip():
            return None  # "make it bigger" with nothing selected is about the window
        if "\n" in selection.strip() or len(selection) > MAX_SELECTION:
            return ExtraReply("notice", "Select one paragraph at a time to rewrite it.", "rewrite_too_long")
        model = self.model()
        if model is None:
            return ExtraReply("notice", "Rewriting needs the assistant switched on.", "rewrite_no_model")
        try:
            new = rewrite(model, instruction, selection)
        except ModelError:
            return ExtraReply("notice", "Could not reach the model, so nothing changed.", "rewrite_failed")
        if new is None:
            return ExtraReply("notice", "The model did not return a rewrite.", "rewrite_failed")
        self.pending.put(front.bundle_id, selection, new)
        self.log.log(request_id, "rewrite_ready", count=len(new))
        return ExtraReply("result", f"“{_short(new)}”\nSay “keep it” to use it, or “drop it”.", "rewrite_ready")
