"""The Mac primitives behind the executor (macOS only).

Opening and quitting apps needs no permission. Keys, scrolling and typing need
Accessibility. No shell and no scripting languages are used anywhere.

Findings from a probe on macOS 26.4.1:
- NSWorkspace's front app goes stale when read off the main thread, so app
  state is read on the main thread.
- openApplicationAtURL did not raise Chrome's window; activateWithOptions did.
  So a window is shown explicitly even when the app already counts as in front.
- Claude does not report a focused element; its window is searched instead.
- Chrome, Brave, Claude and VS Code share almost nothing until asked (2026-12-04).
"""

import ctypes
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import AppKit
import ApplicationServices as AS
import Foundation
import Quartz
from PyObjCTools import AppHelper

from sayso.actions.ax_front import read_front
from sayso.actions.ax_search import find_focused_text
from sayso.actions.ax_tree import find_menu_item, menu_paths, screen_elements
from sayso.actions.backend_base import BackendError, FileFacts
from sayso.actions.keys import KEY_CODES, MODIFIER_FLAGS, Shortcut, text_chunks
from sayso.actions.visibility import ScreenWindow, in_view
from sayso.models import AppInfo, FocusedField, FrontDetails, Screen
from sayso.safety import TEXT_ROLES
from sayso.voice.hotkey import OWN_EVENT_MARKER

MAIN_THREAD_TIMEOUT_S = 1.0
AX_MESSAGING_TIMEOUT_S = 1.0
FRONT_TIMEOUT_S = 0.2  # a hint is not worth waiting for
FIELD_SEARCH_LIMIT_S = 1.5
TREE_READ_LIMIT_S = 2.0
WAKE_ATTRIBUTES = ("AXManualAccessibility", "AXEnhancedUserInterface")
WAKE_LIMIT_S = 5.0
WAKE_POLL_S = 0.25
WAKE_SETTLE_S = 3.0
OUTLINE_LIMIT_S = 0.4
OUTLINE_WAKE_SETTLE_S = 0.3
INSERT_CHECK_S = 0.5
INSERT_POLL_S = 0.05
DOCK_ID = "com.apple.dock"
MIN_WINDOW_SIDE = 60  # smaller things are badges and toolbars, not windows
MIN_ALPHA = 0.05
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


def _screen_windows() -> list[ScreenWindow]:
    """Ordinary windows on the current desktops, front first. No titles are read."""
    option = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    found = Quartz.CGWindowListCopyWindowInfo(option, Quartz.kCGNullWindowID) or ()
    windows = []
    for info in found:
        bounds = info.get("kCGWindowBounds") or {}
        width, height = float(bounds.get("Width", 0)), float(bounds.get("Height", 0))
        if info.get("kCGWindowLayer") != 0 or info.get("kCGWindowAlpha", 1) < MIN_ALPHA:
            continue
        if min(width, height) < MIN_WINDOW_SIDE:
            continue
        windows.append(
            ScreenWindow(
                int(info["kCGWindowOwnerPID"]),
                float(bounds.get("X", 0)),
                float(bounds.get("Y", 0)),
                width,
                height,
            )
        )
    return windows


def _dock_item(path: str) -> Any:
    """The app's icon in the Dock, or None."""
    for dock in _running(DOCK_ID):
        root = AS.AXUIElementCreateApplication(dock.processIdentifier())
        AS.AXUIElementSetMessagingTimeout(root, AX_MESSAGING_TIMEOUT_S)
        for group in _attribute(root, "AXChildren") or ():
            for item in _attribute(group, "AXChildren") or ():
                url = _attribute(item, "AXURL")
                if url is not None and str(url.path()).rstrip("/") == path.rstrip("/"):
                    return item
    return None


def _attribute(element: Any, name: str) -> Any:
    error, value = AS.AXUIElementCopyAttributeValue(element, name, None)
    return value if error == 0 else None


def _quick_attribute(element: Any, name: str) -> Any:
    AS.AXUIElementSetMessagingTimeout(element, FRONT_TIMEOUT_S)
    return _attribute(element, name)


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
        self._woken: frozenset[int] = frozenset()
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

    def show_window(self, app: AppInfo) -> None:
        # Being the front app does not put a window on screen: it can be hidden,
        # minimised, or left behind other windows.
        found = _on_main(lambda: _running(app.bundle_id))
        if not found:
            return
        _on_main(lambda: [running.unhide() for running in found])
        for running in found:
            running.activateWithOptions_(AppKit.NSApplicationActivateAllWindows)
        root = AS.AXUIElementCreateApplication(found[0].processIdentifier())
        AS.AXUIElementSetMessagingTimeout(root, AX_MESSAGING_TIMEOUT_S)
        AS.AXUIElementSetAttributeValue(root, "AXFrontmost", True)
        window = _attribute(root, "AXFocusedWindow") or _attribute(root, "AXMainWindow")
        if window is None:
            window = next(iter(_attribute(root, "AXWindows") or ()), None)
        if window is None:
            return
        if _attribute(window, "AXMinimized") is True:
            AS.AXUIElementSetAttributeValue(window, "AXMinimized", False)
        AS.AXUIElementPerformAction(window, "AXRaise")

    def window_in_view(self, app: AppInfo) -> bool:
        pids = {running.processIdentifier() for running in _on_main(lambda: _running(app.bundle_id))}
        return in_view(_screen_windows(), pids)

    def press_dock_icon(self, app: AppInfo) -> None:
        paths = [info.path for info in map(_info, _on_main(lambda: _running(app.bundle_id))) if info]
        for path in (*paths, app.path):
            if path and (item := _dock_item(path)) is not None:
                AS.AXUIElementPerformAction(item, "AXPress")
                return

    def quit(self, app: AppInfo) -> None:
        # terminate() only. A forced quit would lose unsaved work.
        found = _on_main(lambda: _running(app.bundle_id))
        if not all([running.terminate() for running in found]):
            raise BackendError("the quit request was not accepted")

    def open_url(self, url: str) -> None:
        if not _workspace().openURL_(Foundation.NSURL.URLWithString_(url)):
            raise BackendError("the link could not be opened")

    def open_folder(self, path: str, app: AppInfo | None) -> None:
        url = Foundation.NSURL.fileURLWithPath_(path)
        files = Foundation.NSFileManager.defaultManager()
        exists, is_folder = files.fileExistsAtPath_isDirectory_(path, None)
        # A package, such as an .app, is a directory that would be launched.
        if not exists or not is_folder or _workspace().isFilePackageAtPath_(path):
            raise BackendError("not a folder")
        if app is None:
            if not _workspace().openURL_(url):
                raise BackendError("the folder could not be opened")
            return
        app_url = (
            Foundation.NSURL.fileURLWithPath_(app.path)
            if app.path is not None
            else _workspace().URLForApplicationWithBundleIdentifier_(app.bundle_id)
        )
        if app_url is None:
            raise BackendError("the app was not found")
        configuration = AppKit.NSWorkspaceOpenConfiguration.configuration()
        _workspace().openURLs_withApplicationAtURL_configuration_completionHandler_(
            [url], app_url, configuration, None
        )

    def file_facts(self, path: str) -> FileFacts:
        files = Foundation.NSFileManager.defaultManager()
        exists, is_folder = files.fileExistsAtPath_isDirectory_(path, None)
        return FileFacts(
            exists=bool(exists),
            regular=bool(exists) and not is_folder,
            package=bool(exists) and bool(_workspace().isFilePackageAtPath_(path)),
            executable=bool(exists) and not is_folder and os.access(path, os.X_OK),
        )

    def default_app(self, path: str) -> AppInfo | None:
        app_url = _workspace().URLForApplicationToOpenURL_(Foundation.NSURL.fileURLWithPath_(path))
        if app_url is None:
            return None
        bundle = Foundation.NSBundle.bundleWithURL_(app_url)
        bundle_id = None if bundle is None else bundle.bundleIdentifier()
        if not bundle_id:
            return None
        app_path = str(app_url.path())
        return AppInfo(Path(app_path).stem, str(bundle_id), app_path)

    def open_file(self, path: str, app: AppInfo) -> None:
        facts = self.file_facts(path)
        if not facts.exists or not facts.regular or facts.package:
            raise BackendError("not a file")
        app_url = (
            Foundation.NSURL.fileURLWithPath_(app.path)
            if app.path is not None
            else _workspace().URLForApplicationWithBundleIdentifier_(app.bundle_id)
        )
        if app_url is None:
            raise BackendError("the app was not found")
        configuration = AppKit.NSWorkspaceOpenConfiguration.configuration()
        configuration.setActivates_(True)
        _workspace().openURLs_withApplicationAtURL_configuration_completionHandler_(
            [Foundation.NSURL.fileURLWithPath_(path)], app_url, configuration, None
        )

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
        element = self._focused_element(root)
        if element is None and self._wake(running[0].processIdentifier(), root):
            element = self._wait_for_element(root)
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

    def _focused_element(self, root: Any) -> Any:
        element = _attribute(root, "AXFocusedUIElement")
        return self._search_window(root) if element is None else element

    def _wake(self, pid: int, root: Any) -> bool:
        """Ask a web-based app to share its contents. True the first time for a process."""
        if pid in self._woken:
            return False
        self._woken = self._woken | {pid}
        for name in WAKE_ATTRIBUTES:
            AS.AXUIElementSetAttributeValue(root, name, True)
        return True

    def _wait_for_element(self, root: Any) -> Any:
        give_up_at = time.monotonic() + WAKE_LIMIT_S
        while time.monotonic() < give_up_at:
            time.sleep(WAKE_POLL_S)
            if (element := self._focused_element(root)) is not None:
                return element
        return None

    def _search_window(self, root: Any) -> Any:
        window = _attribute(root, "AXFocusedWindow")
        if window is None:
            return None
        give_up_at = time.monotonic() + FIELD_SEARCH_LIMIT_S
        return find_focused_text(window, _attribute, deadline=lambda: time.monotonic() > give_up_at)

    def insert_text(self, field: FocusedField, text: str) -> bool:
        # Keystrokes, because web-based apps accept an Accessibility insert and ignore it.
        # They go wherever the cursor is, so it must be in the field that was checked.
        if _attribute(field.handle, "AXFocused") is not True:
            AS.AXUIElementSetAttributeValue(field.handle, "AXFocused", True)
        if _attribute(field.handle, "AXFocused") is not True:
            raise BackendError("the cursor is not in the text field")
        before = _attribute(field.handle, "AXValue")
        for number, chunk in enumerate(text_chunks(text)):
            if number and _attribute(field.handle, "AXFocused") is False:
                raise BackendError("the cursor left the text field")  # never spill into another
            self._type_chunk(chunk)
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

    def _type_chunk(self, chunk: str) -> None:
        units = len(chunk.encode("utf-16-le")) // 2
        for down in (True, False):
            event = Quartz.CGEventCreateKeyboardEvent(None, 0, down)
            Quartz.CGEventSetFlags(event, 0)  # a held key must not turn text into shortcuts
            Quartz.CGEventKeyboardSetUnicodeString(event, units, chunk)
            _post(event)

    def front_details(self, app: AppInfo, *, outline: bool = False) -> FrontDetails:
        root = self._app_root(app)
        woken = self._wake_front(root)
        if outline and woken:
            time.sleep(OUTLINE_WAKE_SETTLE_S)  # a web-based app needs a moment after it is asked
        return read_front(
            root,
            _quick_attribute,
            secure_input=self.secure_input(),
            outline_deadline=_deadline(OUTLINE_LIMIT_S) if outline else None,
        )

    def _wake_front(self, root: Any) -> bool:
        """Ask the app to share its contents, once per process. Never waits."""
        err, pid = AS.AXUIElementGetPid(root, None)
        return err == 0 and self._wake(pid, root)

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

    def read_screen(self, app: AppInfo, *, fields_only: bool = False) -> Screen:
        root = self._app_root(app)
        if _attribute(root, "AXFocusedUIElement") is None:
            running = _on_main(lambda: _running(app.bundle_id))
            if running and self._wake(running[0].processIdentifier(), root):
                time.sleep(WAKE_SETTLE_S)
        window = _attribute(root, "AXFocusedWindow")
        if window is None:
            return Screen("", ())
        elements = screen_elements(
            window, _attribute, deadline=_deadline(TREE_READ_LIMIT_S),
            only=TEXT_ROLES if fields_only else (),
        )
        return Screen(str(_attribute(window, "AXTitle") or ""), tuple(elements))

    def press_element(self, handle: object) -> None:
        if _attribute(handle, "AXSubrole") == "AXSecureTextField":
            raise BackendError("secure fields are not touched")
        if AS.AXUIElementPerformAction(handle, "AXPress") == 0:
            return
        # Text fields have no press action: give them the cursor instead.
        if AS.AXUIElementSetAttributeValue(handle, "AXFocused", True) != 0:
            raise BackendError("the element could not be clicked")
