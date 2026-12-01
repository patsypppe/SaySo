"""Wires the pieces together and runs the menu bar app (macOS only)."""

import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import rumps
from PyObjCTools import AppHelper

from sayso.clock import SystemClock
from sayso.controller import Controller, State, UiUpdate
from sayso.runner import Runner
from sayso.storage.config import default_config_path, load_config
from sayso.storage.eventlog import EventLog, default_log_path
from sayso.storage.transcripts import TranscriptStore, default_transcripts_path
from sayso.ui.menubar import MenuBarApp
from sayso.ui.overlay import Overlay
from sayso.ui.permissions import Permission, PermissionState
from sayso.ui.permissions_mac import MacPermissions
from sayso.voice.audio import MacAudioSource
from sayso.voice.hotkey import HotkeyTranslator, lookup_hotkey
from sayso.voice.hotkey_tap import EventTap, HotkeyError, input_monitoring_allowed
from sayso.voice.stt_apple import AppleSpeechProvider
from sayso.voice.vocabulary import build_contextual_strings

APP_FOLDERS = (
    Path("/Applications"),
    Path("/System/Applications"),
    Path.home() / "Applications",
)
FIRST_RUN_DELAY_S = 1.0
TAP_RETRY_S = 3.0
STARTUP_ID = "startup"


def installed_app_names() -> list[str]:
    """App names for the speech vocabulary. Read from the folders, never sent anywhere."""
    names: set[str] = set()
    for folder in APP_FOLDERS:
        if folder.is_dir():
            names.update(path.stem for path in folder.glob("*.app"))
    return sorted(names)


class ThreadBackground:
    """Runs provider.finish() off the main thread, one short-lived thread per press."""

    def submit(self, job: Callable[[], None]) -> None:
        threading.Thread(target=job, daemon=True, name="sayso-finish").start()


class MainThreadUi:
    """Hops every update to the main thread, where AppKit may be touched."""

    def __init__(self, overlay: Overlay) -> None:
        self._overlay = overlay
        self._menu: MenuBarApp | None = None

    def attach(self, menu: MenuBarApp) -> None:
        self._menu = menu

    def show(self, update: UiUpdate) -> None:
        AppHelper.callAfter(self._apply, update)

    def _apply(self, update: UiUpdate) -> None:
        self._overlay.apply(update)
        if self._menu is not None:
            self._menu.apply(update)


def _ask_for_missing_permissions(permissions: MacPermissions, menu: MenuBarApp) -> Callable[[], None]:
    asked: set[Permission] = set()

    def ask_next() -> None:
        states = permissions.current_states()
        for permission in Permission:
            if states[permission] is PermissionState.NOT_ASKED and permission not in asked:
                asked.add(permission)
                permissions.request(permission, ask_next)
                return
        menu.refresh_permissions()

    return ask_next


def _start_timer(seconds: float, action: Callable[[], None], *, once: bool) -> Any:
    def fire(timer: Any) -> None:
        if once:
            timer.stop()
        action()

    timer = rumps.Timer(fire, seconds)
    timer.start()
    return timer


def run() -> int:
    clock = SystemClock()
    loaded = load_config(default_config_path())
    config = loaded.config
    try:
        spec = lookup_hotkey(config.hotkey)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    log = EventLog(default_log_path(), clock)
    log.log(None, "app_started")
    save_transcripts = threading.Event()
    store = TranscriptStore(default_transcripts_path(), save_transcripts.is_set)
    ui = MainThreadUi(Overlay())
    controller = Controller(
        clock=clock,
        provider=AppleSpeechProvider(config, build_contextual_strings(config, installed_app_names())),
        audio=MacAudioSource(),
        ui=ui,
        log=log,
        config=config,
        background=ThreadBackground(),
        transcripts=store,
    )
    runner = Runner(controller, HotkeyTranslator(spec))
    runner.start()
    tap = EventTap(spec, runner.submit)
    permissions = MacPermissions()

    def quit_app() -> None:
        tap.remove()
        runner.stop()
        log.log(None, "app_stopped")

    menu = MenuBarApp(
        permissions=permissions,
        transcripts=store,
        transcripts_enabled=save_transcripts.is_set,
        set_transcripts_enabled=lambda on: save_transcripts.set() if on else save_transcripts.clear(),
        log_folder=default_log_path().parent,
        on_quit=quit_app,
    )
    ui.attach(menu)
    if loaded.warning:
        ui.show(UiUpdate(STARTUP_ID, State.IDLE, "notice", loaded.warning))

    def try_install_tap() -> None:
        if input_monitoring_allowed():
            try:
                tap.install()
            except HotkeyError:
                log.log(None, "failed", reason="tap_install_failed")

    try_install_tap()
    _start_timer(TAP_RETRY_S, try_install_tap, once=False)
    _start_timer(FIRST_RUN_DELAY_S, _ask_for_missing_permissions(permissions, menu), once=True)
    menu.run()
    return 0
