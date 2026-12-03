"""The menu bar item (macOS only). Call apply() and refresh_permissions() on the main thread."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import AppKit
import Foundation
import rumps

from sayso.controller import State, UiUpdate
from sayso.storage.transcripts import TranscriptStore
from sayso.ui.permissions import (
    ACTION_ALLOW,
    Feature,
    PermissionRow,
    PermissionState,
    describe_permissions,
    disabled_features,
)
from sayso.ui.permissions_mac import MacPermissions

NAME = "SaySo"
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
    if state is State.LISTENING:
        return f"{NAME} ●"
    if state in WORKING:
        return f"{NAME} …"
    return f"{NAME} !" if error else NAME


def _shorten(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= LAST_HEARD_CHARS else text[: LAST_HEARD_CHARS - 1] + "…"


class MenuBarApp(rumps.App):  # type: ignore[misc]
    def __init__(
        self,
        *,
        permissions: MacPermissions,
        transcripts: TranscriptStore,
        transcripts_enabled: Callable[[], bool],
        set_transcripts_enabled: Callable[[bool], None],
        log_folder: Path,
        on_quit: Callable[[], None],
    ) -> None:
        super().__init__(NAME, title=title_for(State.IDLE, error=False), quit_button=None)
        self._permissions = permissions
        self._transcripts = transcripts
        self._transcripts_enabled = transcripts_enabled
        self._set_transcripts_enabled = set_transcripts_enabled
        self._log_folder = log_folder
        self._on_quit = on_quit
        self._error = False
        self._status = rumps.MenuItem("Ready")
        self._state = State.IDLE
        self._blocked = ""
        self._no_control = False
        self._last_heard = rumps.MenuItem("Last heard: nothing yet")
        self._last = rumps.MenuItem("Last result: nothing yet")
        self._permission_menu = rumps.MenuItem("Permissions")
        self._save_item = rumps.MenuItem("Save test transcripts", callback=self._toggle_transcripts)
        settings = rumps.MenuItem("Settings")
        settings.add(self._save_item)
        settings.add(rumps.MenuItem("What does this save?", callback=self._explain_transcripts))
        settings.add(rumps.MenuItem("Delete saved test transcripts", callback=self._delete_transcripts))
        self.menu = [
            self._status,
            self._last_heard,
            self._last,
            None,
            self._permission_menu,
            settings,
            rumps.MenuItem("Open logs", callback=self._open_logs),
            None,
            rumps.MenuItem("Quit SaySo", callback=self._quit),
        ]
        self.refresh_permissions()
        self._refresh_timer = rumps.Timer(lambda _timer: self.refresh_permissions(), REFRESH_S)
        self._refresh_timer.start()

    def apply(self, update: UiUpdate) -> None:
        if update.kind == "state":
            if update.state is State.LISTENING:
                self._error = False
            self._state = update.state
            self._render_status()
            self.title = title_for(update.state, error=self._error)
        elif update.kind == "heard":
            self._last_heard.title = f"Last heard: {_shorten(update.text)}"
        elif update.kind == "result":
            self._error = False
            self._last.title = f"Last result: {_shorten(update.text)}"
            self.title = title_for(update.state, error=False)
        elif update.kind == "notice":
            self._error = True
            self._last.title = f"Last result: {_shorten(update.text)}"
            self.title = title_for(update.state, error=True)

    def refresh_permissions(self) -> None:
        states = self._permissions.current_states()
        self._rebuild_permission_menu(describe_permissions(states))
        disabled = disabled_features(states)
        self._blocked = disabled.get(Feature.HOTKEY) or disabled.get(Feature.VOICE) or ""
        self._no_control = Feature.CONTROL in disabled
        self._render_status()
        self._save_item.state = 1 if self._transcripts_enabled() else 0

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

    def _toggle_transcripts(self, sender: Any) -> None:
        self._set_transcripts_enabled(not self._transcripts_enabled())
        self.refresh_permissions()

    def _explain_transcripts(self, _sender: Any) -> None:
        rumps.alert("Test transcripts", self._transcripts.describe() + " It turns off when SaySo quits.")

    def _delete_transcripts(self, _sender: Any) -> None:
        self._transcripts.delete()

    def _open_logs(self, _sender: Any) -> None:
        self._log_folder.mkdir(parents=True, exist_ok=True)
        url = Foundation.NSURL.fileURLWithPath_(str(self._log_folder))
        AppKit.NSWorkspace.sharedWorkspace().openURL_(url)

    def _quit(self, _sender: Any) -> None:
        self._on_quit()
        rumps.quit_application()
