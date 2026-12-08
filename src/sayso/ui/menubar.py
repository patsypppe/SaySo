"""The menu bar item (macOS only). Call apply() and refresh_permissions() on the main thread."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import AppKit
import Foundation
import objc
import rumps
import rumps.rumps

from sayso.controller import State, UiUpdate
from sayso.storage.history import Tokens
from sayso.ui.permissions import (
    ACTION_ALLOW,
    Feature,
    PermissionRow,
    PermissionState,
    describe_permissions,
    disabled_features,
)
from sayso.ui.permissions_mac import MacPermissions
from sayso.ui.token_text import menu_title, meter_line

NAME = "SaySo"
ICON = Path(__file__).parent / "assets" / "menubar.png"
LAST_HEARD_CHARS = 60
REFRESH_S = 3.0
CHECK = "✓"
CROSS = "✗"
DASH = "—"
STATUS_TEXT = {
    State.IDLE: "Ready",
    State.LISTENING: "Listening",
    State.FINALIZING: "Working",
    State.ROUTING: "Working",
    State.THINKING: "Working",
    State.EXECUTING: "Working",
}
CONTROL_MISSING = "Ready (Accessibility not allowed)"
WORKING = (State.FINALIZING, State.ROUTING, State.THINKING, State.EXECUTING)


def title_for(state: State, *, error: bool) -> str:
    """The text beside the menu bar icon: nothing while ready."""
    if state is State.LISTENING:
        return "●"
    if state in WORKING:
        return "…"
    return "!" if error else ""


def _shorten(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= LAST_HEARD_CHARS else text[: LAST_HEARD_CHARS - 1] + "…"


def applicationShouldHandleReopen_hasVisibleWindows_(
    delegate: Any, _application: Any, _has_windows: bool
) -> bool:
    """Opening SaySo while it is running shows Settings: it has no other window."""
    show = delegate._app.get("_open_settings")
    if show is not None:
        show()
    return False


# rumps owns the application delegate, so the handler is added to its class.
objc.classAddMethods(rumps.rumps.NSApp, [applicationShouldHandleReopen_hasVisibleWindows_])


class MenuBarApp(rumps.App):  # type: ignore[misc]
    def __init__(
        self,
        *,
        permissions: MacPermissions,
        log_folder: Path,
        on_quit: Callable[[], None],
        open_settings: Callable[[], None],
        usage: Callable[[], tuple[Tokens, Tokens]] = lambda: (Tokens(), Tokens()),
        token_mode: Callable[[], str] = lambda: "off",
        code_mode: Callable[[], bool] | None = None,
        set_code_mode: Callable[[bool], None] = lambda on: None,
    ) -> None:
        super().__init__(
            NAME,
            title=title_for(State.IDLE, error=False),
            icon=str(ICON),
            template=True,  # macOS colours it to suit a light or dark menu bar
            quit_button=None,
        )
        self._permissions = permissions
        self._log_folder = log_folder
        self._on_quit = on_quit
        self._open_settings = open_settings
        self._usage = usage
        self._token_mode = token_mode
        self._glyph = ""
        self._today = usage()[0].total
        self._tokens = rumps.MenuItem("Tokens: 0 today")
        self._error = False
        self._status = rumps.MenuItem("Ready")
        self._state = State.IDLE
        self._blocked = ""
        self._no_control = False
        self._last_heard = rumps.MenuItem("Last heard: nothing yet")
        self._last = rumps.MenuItem("Last result: nothing yet")
        self._permission_menu = rumps.MenuItem("Permissions")
        self._code_mode = code_mode
        self._set_code_mode = set_code_mode
        self._code_item = rumps.MenuItem("Code Mode", callback=self._toggle_code_mode)
        settings = rumps.MenuItem("Settings…", callback=self._settings, key=",")
        self.menu = [
            self._status,
            self._last_heard,
            self._last,
            self._tokens,
            None,
            *([self._code_item] if code_mode is not None else []),
            self._permission_menu,
            settings,
            rumps.MenuItem("Open logs", callback=self._open_logs),
            None,
            rumps.MenuItem("Quit SaySo", callback=self._quit),
        ]
        self.refresh_permissions()
        self.show_tokens(*self._usage())
        self._show_code_mode()
        self._refresh_timer = rumps.Timer(lambda _timer: self._tick(), REFRESH_S)
        self._refresh_timer.start()

    def apply(self, update: UiUpdate) -> None:
        if update.kind == "state":
            if update.state is State.LISTENING:
                self._error = False
            self._state = update.state
            self._render_status()
            self._set_glyph(title_for(update.state, error=self._error))
        elif update.kind == "heard":
            self._last_heard.title = f"Last heard: {_shorten(update.text)}"
        elif update.kind == "result":
            self._error = False
            self._last.title = f"Last result: {_shorten(update.text)}"
            self._set_glyph(title_for(update.state, error=False))
        elif update.kind == "notice":
            self._error = True
            self._last.title = f"Last result: {_shorten(update.text)}"
            self._set_glyph(title_for(update.state, error=True))

    def _set_glyph(self, glyph: str) -> None:
        self._glyph = glyph
        self.title = menu_title(glyph, self._today, self._token_mode())

    def show_tokens(self, today: Tokens, total: Tokens) -> None:
        """Main thread. Today's total stays beside the icon and ticks up on every reply."""
        self._today = today.total
        self._tokens.title = meter_line(today, total)
        self.title = menu_title(self._glyph, self._today, self._token_mode())

    def _toggle_code_mode(self, _item: object) -> None:
        """On or off until SaySo quits; it still works only while a code editor is in front."""
        if self._code_mode is not None:
            self._set_code_mode(not self._code_mode())
            self._show_code_mode()

    def _show_code_mode(self) -> None:
        if self._code_mode is not None:
            self._code_item.state = int(self._code_mode())

    def _tick(self) -> None:
        self._show_code_mode()  # "code mode on" by voice changes it too
        self.refresh_permissions()
        self.show_tokens(*self._usage())  # also rolls over at midnight

    def refresh_permissions(self) -> None:
        states = self._permissions.current_states()
        self._rebuild_permission_menu(describe_permissions(states))
        disabled = disabled_features(states)
        self._blocked = disabled.get(Feature.HOTKEY) or disabled.get(Feature.VOICE) or ""
        self._no_control = Feature.CONTROL in disabled
        self._render_status()

    def _render_status(self) -> None:
        text = STATUS_TEXT[self._state]
        if self._state is State.IDLE and self._blocked:
            text = f"Not ready: {self._blocked}"
        elif self._state is State.IDLE and self._no_control:
            text = CONTROL_MISSING
        self._status.title = text

    def _rebuild_permission_menu(self, rows: list[PermissionRow]) -> None:
        if self._permission_menu._menu is not None:
            self._permission_menu.clear()
        for row in rows:
            mark = CHECK if row.state is PermissionState.GRANTED else CROSS
            title = f"{mark} {row.title}" + (f" {DASH} {row.action}" if row.action else "")
            callback = self._permission_callback(row) if row.action else None
            self._permission_menu.add(rumps.MenuItem(title, callback=callback))
            self._permission_menu.add(rumps.MenuItem(f"      {row.why}"))
            if row.note:
                self._permission_menu.add(rumps.MenuItem(f"      {row.note}"))

    def _permission_callback(self, row: PermissionRow) -> Callable[[Any], None]:
        def clicked(_sender: Any) -> None:
            if row.action == ACTION_ALLOW:
                self._permissions.request(row.permission, self.refresh_permissions)
            else:
                self._permissions.open_settings(row.permission)

        return clicked

    def _settings(self, _sender: Any) -> None:
        self._open_settings()

    def _open_logs(self, _sender: Any) -> None:
        self._log_folder.mkdir(parents=True, exist_ok=True)
        url = Foundation.NSURL.fileURLWithPath_(str(self._log_folder))
        AppKit.NSWorkspace.sharedWorkspace().openURL_(url)

    def _quit(self, _sender: Any) -> None:
        self._on_quit()
        rumps.quit_application()
