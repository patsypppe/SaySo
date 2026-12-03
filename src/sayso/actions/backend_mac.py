"""The Mac primitives behind the executor (macOS only).

Opening and quitting apps needs no permission. Keys, scrolling and typing need
Accessibility. No shell and no scripting languages are used anywhere.

Findings from a probe on macOS 26.4.1:
- NSWorkspace's front app goes stale when read off the main thread, so app
  state is read on the main thread.
- openApplicationAtURL did not raise Chrome's window; activateWithOptions did.
- Claude does not report a focused element; its window is searched instead.
"""

import ctypes
import threading
import time
from collections.abc import Callable
from typing import Any

import AppKit
import ApplicationServices as AS
import Foundation
import Quartz
from PyObjCTools import AppHelper

from sayso.actions.ax_search import find_focused_text
from sayso.actions.ax_tree import find_menu_item, menu_paths, screen_elements
from sayso.actions.backend_base import BackendError
from sayso.actions.keys import KEY_CODES, MODIFIER_FLAGS, Shortcut
from sayso.models import AppInfo, FocusedField, Screen
from sayso.voice.hotkey import OWN_EVENT_MARKER

MAIN_THREAD_TIMEOUT_S = 1.0
AX_MESSAGING_TIMEOUT_S = 1.0
FIELD_SEARCH_LIMIT_S = 1.5
TREE_READ_LIMIT_S = 2.0
INSERT_CHECK_S = 0.5
INSERT_POLL_S = 0.05
ANY_HTTPS_URL = "https://example.com"  # only asks which app would open it; nothing is fetched

_carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
_carbon.IsSecureEventInputEnabled.restype = ctypes.c_bool


def _on_main[T](read: Callable[[], T]) -> T:
    """Run `read` on the main thread and wait for its answer."""
    if Foundation.NSThread.isMainThread():
        return read()
    done = threading.Event()
    values: list[T] = []

    def call() -> None:
        try:
            values.append(read())
        finally:
            done.set()

    AppHelper.callAfter(call)
    if not done.wait(MAIN_THREAD_TIMEOUT_S) or not values:
        raise BackendError("could not read app state")
    return values[0]


def _info(app: Any) -> AppInfo | None:
    if app is None or app.bundleIdentifier() is None:
        return None
    bundle_id = str(app.bundleIdentifier())
    url = app.bundleURL()
    path = None if url is None else str(url.path())
    return AppInfo(str(app.localizedName() or bundle_id), bundle_id, path)


def _running(bundle_id: str) -> list[Any]:
    found = AppKit.NSRunningApplication.runningApplicationsWithBundleIdentifier_(bundle_id)
    return [app for app in found if not app.isTerminated()]


def _workspace() -> Any:
    return AppKit.NSWorkspace.sharedWorkspace()


def _attribute(element: Any, name: str) -> Any:
    error, value = AS.AXUIElementCopyAttributeValue(element, name, None)
    return value if error == 0 else None


def _deadline(seconds: float) -> Callable[[], bool]:
    give_up_at = time.monotonic() + seconds
    return lambda: time.monotonic() > give_up_at


def _post(event: Any) -> None:
    if event is None:
        raise BackendError("could not create the event")
    # Marked so SaySo's own hotkey listener ignores it.
    Quartz.CGEventSetIntegerValueField(event, Quartz.kCGEventSourceUserData, OWN_EVENT_MARKER)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)


class MacBackend:
    def __init__(self) -> None:
        AS.AXUIElementSetMessagingTimeout(
            AS.AXUIElementCreateSystemWide(), AX_MESSAGING_TIMEOUT_S
        )

    def front_app(self) -> AppInfo | None:
        return _on_main(lambda: _info(_workspace().frontmostApplication()))

    def running_apps(self) -> tuple[AppInfo, ...]:
        def read() -> tuple[AppInfo, ...]:
            regular = AppKit.NSApplicationActivationPolicyRegular
            apps = (
                _info(app)
                for app in _workspace().runningApplications()
                if app.activationPolicy() == regular
            )
            return tuple(app for app in apps if app is not None)

        return _on_main(read)

    def is_running(self, bundle_id: str) -> bool:
        return _on_main(lambda: bool(_running(bundle_id)))

    def default_browser(self) -> AppInfo | None:
        url = Foundation.NSURL.URLWithString_(ANY_HTTPS_URL)
        app_url = _workspace().URLForApplicationToOpenURL_(url)
        bundle = None if app_url is None else Foundation.NSBundle.bundleWithURL_(app_url)
        if bundle is None or bundle.bundleIdentifier() is None:
            return None
        name = str(app_url.lastPathComponent()).removesuffix(".app")
        return AppInfo(name, str(bundle.bundleIdentifier()), str(app_url.path()))

    def can_control(self) -> bool:
        return bool(AS.AXIsProcessTrusted())

    def activate(self, app: AppInfo) -> None:
        if app.path is not None:
            url = Foundation.NSURL.fileURLWithPath_(app.path)
        else:
            url = _workspace().URLForApplicationWithBundleIdentifier_(app.bundle_id)
        if url is None:
            raise BackendError("the app was not found")
        configuration = AppKit.NSWorkspaceOpenConfiguration.configuration()
        configuration.setActivates_(True)
        _workspace().openApplicationAtURL_configuration_completionHandler_(url, configuration, None)

    def force_front(self, app: AppInfo) -> None:
        for running in _on_main(lambda: _running(app.bundle_id)):
            running.activateWithOptions_(AppKit.NSApplicationActivateAllWindows)

    def quit(self, app: AppInfo) -> None:
        # terminate() only. A forced quit would lose unsaved work.
        found = _on_main(lambda: _running(app.bundle_id))
        if not all([running.terminate() for running in found]):
            raise BackendError("the quit request was not accepted")

    def open_url(self, url: str) -> None:
        if not _workspace().openURL_(Foundation.NSURL.URLWithString_(url)):
            raise BackendError("the link could not be opened")

    def press(self, shortcut: Shortcut) -> None:
        flags = 0
        for modifier in shortcut.modifiers:
            flags |= MODIFIER_FLAGS[modifier]
        for down in (True, False):
            event = Quartz.CGEventCreateKeyboardEvent(None, KEY_CODES[shortcut.key], down)
            Quartz.CGEventSetFlags(event, flags)
            _post(event)

    def scroll(self, pixels: int) -> None:
        # A negative wheel value moves down the page. It goes to the window under the pointer.
        _post(
            Quartz.CGEventCreateScrollWheelEvent(None, Quartz.kCGScrollEventUnitPixel, 1, -pixels)
        )

    def secure_input(self) -> bool:
        return bool(_carbon.IsSecureEventInputEnabled())

    def focused_field(self, app: AppInfo) -> FocusedField | None:
        running = _on_main(lambda: _running(app.bundle_id))
        if not running:
            return None
        root = AS.AXUIElementCreateApplication(running[0].processIdentifier())
        AS.AXUIElementSetMessagingTimeout(root, AX_MESSAGING_TIMEOUT_S)
        element = _attribute(root, "AXFocusedUIElement")
        if element is None:
            element = self._search_window(root)
        if element is None:
            return None
        error, settable = AS.AXUIElementIsAttributeSettable(element, "AXSelectedText", None)
        return FocusedField(
            role=str(_attribute(element, "AXRole") or ""),
            subrole=str(_attribute(element, "AXSubrole") or ""),
            settable=error == 0 and bool(settable),
            handle=element,
            label=str(
                _attribute(element, "AXDescription") or _attribute(element, "AXTitle") or ""
            ),
        )

    def _search_window(self, root: Any) -> Any:
        window = _attribute(root, "AXFocusedWindow")
        if window is None:
            return None
        give_up_at = time.monotonic() + FIELD_SEARCH_LIMIT_S
        return find_focused_text(window, _attribute, deadline=lambda: time.monotonic() > give_up_at)

    def insert_text(self, field: FocusedField, text: str) -> bool:
        before = _attribute(field.handle, "AXValue")
        error = AS.AXUIElementSetAttributeValue(field.handle, "AXSelectedText", text)
        if error != 0:
            raise BackendError("the text could not be inserted")
        if before is None:
            return False
        give_up_at = time.monotonic() + INSERT_CHECK_S
        while True:
            after = _attribute(field.handle, "AXValue")
            if after is not None and str(after) != str(before) and text in str(after):
                return True
            if time.monotonic() >= give_up_at:
                return False
            time.sleep(INSERT_POLL_S)

    def _app_root(self, app: AppInfo) -> Any:
        running = _on_main(lambda: _running(app.bundle_id))
        if not running:
            raise BackendError("the app is not running")
        root = AS.AXUIElementCreateApplication(running[0].processIdentifier())
        AS.AXUIElementSetMessagingTimeout(root, AX_MESSAGING_TIMEOUT_S)
        return root

    def _menu_bar(self, app: AppInfo) -> Any:
        menu_bar = _attribute(self._app_root(app), "AXMenuBar")
        if menu_bar is None:
            raise BackendError("the menus could not be read")
        return menu_bar

    def menu_items(self, app: AppInfo) -> list[tuple[str, ...]]:
        menu_bar = self._menu_bar(app)
        return menu_paths(menu_bar, _attribute, deadline=_deadline(TREE_READ_LIMIT_S))

    def choose_menu(self, app: AppInfo, path: tuple[str, ...]) -> None:
        item = find_menu_item(self._menu_bar(app), _attribute, path)
        if item is None or _attribute(item, "AXEnabled") is False:
            raise BackendError("the menu item is not available")
        self.press_element(item)

    def read_screen(self, app: AppInfo) -> Screen:
        window = _attribute(self._app_root(app), "AXFocusedWindow")
        if window is None:
            return Screen("", ())
        elements = screen_elements(window, _attribute, deadline=_deadline(TREE_READ_LIMIT_S))
        return Screen(str(_attribute(window, "AXTitle") or ""), tuple(elements))

    def press_element(self, handle: object) -> None:
        if _attribute(handle, "AXSubrole") == "AXSecureTextField":
            raise BackendError("secure fields are not touched")
        if AS.AXUIElementPerformAction(handle, "AXPress") == 0:
            return
        # Text fields have no press action: give them the cursor instead.
        if AS.AXUIElementSetAttributeValue(handle, "AXFocused", True) != 0:
            raise BackendError("the element could not be clicked")
