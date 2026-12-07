"""The hotkey: a listen-only Quartz event tap (macOS only).

The tap never changes or swallows events. The callback only turns the event into
a KeyEvent and hands it to `on_event`, which must just queue it.
Input Monitoring permission is required.
"""

from collections.abc import Callable
from typing import Any

import AppKit
import Foundation
import Quartz

from sayso.voice.hotkey import HotkeySpec, KeyEvent, translate_quartz

SCREEN_LOCKED = "com.apple.screenIsLocked"


class HotkeyError(Exception):
    """The event tap could not be created, usually because Input Monitoring is not allowed."""


def input_monitoring_allowed() -> bool:
    return bool(Quartz.CGPreflightListenEventAccess())


def request_input_monitoring() -> bool:
    """Shows the system prompt once. The user may need to relaunch the app afterwards."""
    return bool(Quartz.CGRequestListenEventAccess())


class EventTap:
    def __init__(self, spec: HotkeySpec, on_event: Callable[[KeyEvent], None]) -> None:
        self._spec = spec
        self._on_event = on_event
        self._tap: Any = None
        self._source: Any = None
        self._observers: list[tuple[Any, Any]] = []

    def install(self) -> None:
        if self._tap is not None:
            return
        mask = Quartz.CGEventMaskBit(Quartz.kCGEventFlagsChanged) | Quartz.CGEventMaskBit(
            Quartz.kCGEventKeyDown
        )
        tap = Quartz.CGEventTapCreate(
            Quartz.kCGSessionEventTap,
            Quartz.kCGHeadInsertEventTap,
            Quartz.kCGEventTapOptionListenOnly,
            mask,
            self._callback,
            None,
        )
        if tap is None:
            raise HotkeyError("could not listen for the hotkey; is Input Monitoring allowed?")
        self._tap = tap
        self._source = Quartz.CFMachPortCreateRunLoopSource(None, tap, 0)
        Quartz.CFRunLoopAddSource(
            Quartz.CFRunLoopGetMain(), self._source, Quartz.kCFRunLoopCommonModes
        )
        Quartz.CGEventTapEnable(tap, True)
        self._watch_sleep_and_lock()

    def remove(self) -> None:
        for center, observer in self._observers:
            center.removeObserver_(observer)
        self._observers = []
        tap, self._tap = self._tap, None
        source, self._source = self._source, None
        if tap is not None:
            Quartz.CGEventTapEnable(tap, False)
        if source is not None:
            Quartz.CFRunLoopRemoveSource(
                Quartz.CFRunLoopGetMain(), source, Quartz.kCFRunLoopCommonModes
            )

    def _callback(self, proxy: Any, event_type: int, event: Any, refcon: Any) -> Any:
        key_event = translate_quartz(
            event_type,
            Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventKeycode),
            Quartz.CGEventGetFlags(event),
            Quartz.CGEventGetIntegerValueField(event, Quartz.kCGEventSourceUserData),
        )
        if key_event is not None:
            if key_event.kind == "tap_disabled" and self._tap is not None:
                Quartz.CGEventTapEnable(self._tap, True)  # macOS switched it off: turn it back on
            self._on_event(key_event)
        return event

    def _watch_sleep_and_lock(self) -> None:
        def slept(notification: Any) -> None:
            self._on_event(KeyEvent("sleep", 0, 0))

        workspace = AppKit.NSWorkspace.sharedWorkspace().notificationCenter()
        for name in (AppKit.NSWorkspaceWillSleepNotification, AppKit.NSWorkspaceScreensDidSleepNotification):
            self._observers.append(
                (workspace, workspace.addObserverForName_object_queue_usingBlock_(name, None, None, slept))
            )
        distributed = Foundation.NSDistributedNotificationCenter.defaultCenter()
        self._observers.append(
            (
                distributed,
                distributed.addObserverForName_object_queue_usingBlock_(SCREEN_LOCKED, None, None, slept),
            )
        )
