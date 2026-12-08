"""Wires the pieces together and runs the menu bar app (macOS only)."""

import sys
import threading
from collections.abc import Callable
from typing import Any

import AppKit
import rumps
from PyObjCTools import AppHelper

from sayso.action_thread import ActionThread
from sayso.actions.backend_base import BackendError
from sayso.actions.backend_mac import MacBackend
from sayso.actions.executor import Executor
from sayso.actions.mac_organizer import MacOrganizer, find_time
from sayso.brain.agent import Agent
from sayso.brain.apps import AppCache, merge_apps, scan_apps
from sayso.brain.apps_mac import well_known_apps
from sayso.brain.box_choice import choose_box
from sayso.brain.code_mode import CodeMode
from sayso.brain.organizer import CALENDAR_ID
from sayso.brain.reminders import Reminders
from sayso.brain.router import RouteContext
from sayso.clock import SystemClock
from sayso.command import context_from
from sayso.controller import Controller, State, UiUpdate
from sayso.extras import Extras
from sayso.model_setup import SetupError, build_services
from sayso.models import AppInfo
from sayso.organize import Organize
from sayso.runner import Runner
from sayso.storage.config import Config, default_config_path, load_config
from sayso.storage.eventlog import EventLog, default_log_path
from sayso.storage.history import (
    HistoryStore,
    Tokens,
    UsageMeter,
    default_history_path,
    default_usage_path,
)
from sayso.storage.keys import default_key_store
from sayso.storage.lessons import LessonStore, default_lessons_path
from sayso.storage.live import LiveConfig
from sayso.storage.routines import RoutineStore, default_routines_path
from sayso.storage.snippets import SnippetStore, default_snippets_path
from sayso.storage.transcripts import TranscriptStore, default_transcripts_path
from sayso.ui.menubar import MenuBarApp
from sayso.ui.overlay import Overlay
from sayso.ui.permissions import Permission, PermissionState, describe_permissions
from sayso.ui.permissions_mac import MacPermissions
from sayso.ui.settings_model import SettingsService
from sayso.ui.settings_window import SettingsWindow, pick_folder
from sayso.ui.token_chip import TokenChip
from sayso.ui.token_text import short_count
from sayso.voice.audio import MacAudioSource, samples_and_rate
from sayso.voice.custom_lm import CustomSpeech, command_phrases, default_speech_cache
from sayso.voice.hotkey import HotkeySignal, HotkeyTranslator, lookup_hotkey
from sayso.voice.hotkey_tap import EventTap, HotkeyError, input_monitoring_allowed
from sayso.voice.smart_turn import SmartTurnJudge, default_model_path
from sayso.voice.speak_mac import MacSpeaker
from sayso.voice.stt_apple import AppleSpeechProvider, compile_custom_model
from sayso.voice.stt_cloud import CloudFinish
from sayso.voice.vocabulary import build_contextual_strings

FIRST_RUN_DELAY_S = 1.0
SHOW_WINDOW_DELAY_S = 0.3
TAP_RETRY_S = 3.0
APP_REFRESH_S = 60.0
STARTUP_ID = "startup"
REMINDER_ID = "reminder"
CHIME = "Glass"  # a system sound when a timer or reminder is due


class ThreadBackground:
    """Runs provider.finish() off the main thread, one short-lived thread per press."""

    def submit(self, job: Callable[[], None]) -> None:
        threading.Thread(target=job, daemon=True, name="sayso-finish").start()


class MainThreadUi:
    """Hops every update to the main thread, where AppKit may be touched."""

    def __init__(
        self,
        overlay: Overlay,
        chip: TokenChip | None = None,
        mode: Callable[[], str] = lambda: "menu_bar",
    ) -> None:
        self._overlay = overlay
        self._chip = chip
        self._mode = mode
        self._menu: MenuBarApp | None = None

    def attach(self, menu: MenuBarApp) -> None:
        self._menu = menu

    def show(self, update: UiUpdate) -> None:
        AppHelper.callAfter(self._apply, update)

    def show_tokens(self, today: Tokens, total: Tokens) -> None:
        AppHelper.callAfter(self._show_tokens, today, total)

    def _show_tokens(self, today: Tokens, total: Tokens) -> None:
        if self._menu is not None:
            self._menu.show_tokens(today, total)
        if self._chip is not None:
            if self._mode() == "menu_bar_and_panel":
                self._chip.show(f"{short_count(today.total)} tokens today")
            else:
                self._chip.hide()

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
    config = LiveConfig(loaded.config)  # the settings window swaps this while running
    try:
        spec = lookup_hotkey(config.hotkey)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 2
    log = EventLog(default_log_path(), clock)
    log.log(None, "app_started")
    save_transcripts = threading.Event()
    store = TranscriptStore(default_transcripts_path(), save_transcripts.is_set)
    history = HistoryStore(default_history_path(), lambda: config.keep_history)
    meter = UsageMeter(default_usage_path())
    lessons = LessonStore(default_lessons_path())
    routines = RoutineStore(default_routines_path())
    snippets = SnippetStore(default_snippets_path())
    ui = MainThreadUi(Overlay(config), TokenChip(), lambda: config.current.token_display)
    apps = AppCache(lambda: merge_apps(scan_apps(), well_known_apps()))
    apps.start_refreshing(APP_REFRESH_S)
    app_names = sorted(app.name for app in apps.apps)
    backend = MacBackend()
    if config.clipboard_history:
        backend.start_clipboard_watch()  # in memory only; private copies are skipped
    actions = ActionThread(on_error=lambda: controller.on_internal_error())
    actions.start()
    agent, model_problem, whisper = None, None, None
    try:
        model, whisper = build_services(config, default_key_store())
        if model is not None:
            model.on_usage = meter.add
        agent = None if model is None else Agent(model, config)
    except SetupError as error:
        log.log(None, "failed", reason="model_setup")
        model_problem = f"Only exact commands work: {error}."
    def remind(text: str) -> None:
        """Called on a timer thread. The panel and the chime always work; the notification
        is extra, since macOS may hold back notifications from SaySo."""
        ui.show(UiUpdate(REMINDER_ID, State.IDLE, "notice", f"Reminder\n{text}" if text else "Timer done.\nTime is up."))
        AppHelper.callAfter(_chime_and_notify, text)

    def _chime_and_notify(text: str) -> None:
        sound = AppKit.NSSound.soundNamed_(CHIME)
        if sound is not None:
            sound.play()
        try:
            rumps.notification("SaySo", "Reminder" if text else "Timer done", text or "Time is up.")
        except Exception:
            log.log(None, "failed", reason="notification")

    def open_calendar() -> None:
        try:
            backend.activate(AppInfo("Calendar", CALENDAR_ID))
        except BackendError:
            log.log(None, "failed", reason="open_calendar")  # the event is saved either way

    def pick_box_with_model(app_name: str, boxes: tuple[str, ...]) -> int | None:
        model = None if agent is None else agent.model
        return None if model is None else choose_box(model, app_name, boxes)

    code_mode = CodeMode()
    reminders = Reminders(remind)
    organize = Organize(
        MacOrganizer(), find_time, lambda: config.current, log, reminders, open_calendar=open_calendar
    )
    extras = Extras(
        backend, lambda: config.current, log, reminders,
        lambda: None if agent is None else agent.model, organize=organize,
    )
    # Loading checks and warms up the model; until then the word rules decide alone.
    judge = SmartTurnJudge(default_model_path(), log)
    threading.Thread(target=judge.load, daemon=True, name="sayso-turn-load").start()
    tuned_speech = CustomSpeech(
        config,
        default_speech_cache(),
        lambda: command_phrases(config, app_names),
        compile_custom_model,
        log,
    )
    controller = Controller(
        clock=clock,
        provider=CloudFinish(
            AppleSpeechProvider(config, build_contextual_strings(config, app_names), tuned_speech),
            None if whisper is None else whisper.transcribe,
            lambda: config.current.whisper_speech,
            samples_and_rate,
            lambda status, reason="": log.log(None, "whisper", status=status, **({"reason": reason} if reason else {})),
        ),
        audio=MacAudioSource(),
        ui=ui,
        log=log,
        config=config,
        background=ThreadBackground(),
        transcripts=store,
        executor=Executor(
            backend, clock, config, on_event=lambda name: log.log(None, name), choose_box=pick_box_with_model
        ),
        context=context_from(config, lambda: apps.apps, backend),
        actions=actions,
        agent=agent,
        judge=judge,
        history=history,
        meter=meter,
        lessons=lessons,
        routines=routines,
        extras=extras,
        snippets=snippets,
        code_mode=code_mode,
        speaker=MacSpeaker(lambda: config.language),
        names=lambda: RouteContext(apps.apps, config.aliases, config.sites, folders=config.folders),
    )
    runner = Runner(controller, HotkeyTranslator(spec))
    runner.start()
    tap = EventTap(spec, runner.submit)
    permissions = MacPermissions()

    def quit_app() -> None:
        tap.remove()
        runner.stop()
        controller.on_signal(HotkeySignal.CANCEL)  # stop a command that is still running
        actions.stop()
        apps.stop()
        log.log(None, "app_stopped")

    def open_logs() -> None:
        folder = default_log_path().parent
        folder.mkdir(parents=True, exist_ok=True)
        backend.open_folder(str(folder), None)

    def settings_changed(old: Config, new: Config) -> None:
        log.log(None, "settings_changed")
        ui.show_tokens(meter.last_days(1), meter.all_time())  # the display setting may have changed
        if old.listen_mode != new.listen_mode:
            controller.on_signal(HotkeySignal.CANCEL)  # never stay listening in the old mode

    def request_permission(name: str) -> None:
        permission = Permission(name)
        if permissions.current_states()[permission] is PermissionState.NOT_ASKED:
            permissions.request(permission, menu.refresh_permissions)
        else:
            permissions.open_settings(permission)

    def set_transcripts(on: bool) -> None:
        save_transcripts.set() if on else save_transcripts.clear()

    settings = SettingsWindow(
        SettingsService(
            config,
            default_config_path(),
            apps=lambda: merge_apps(apps.apps, backend.running_apps()),
            permissions=lambda: describe_permissions(permissions.current_states()),
            pick_folder=pick_folder,
            transcripts_on=save_transcripts.is_set,
            set_transcripts=set_transcripts,
            delete_transcripts=store.delete,
            open_logs=open_logs,
            request_permission=request_permission,
            on_change=settings_changed,
            locked=loaded.warning,
            model_ready=agent is not None,
            history=history,
            usage=meter,
            lessons=lessons,
            routines=routines,
            snippets=snippets,
        )
    )
    menu = MenuBarApp(
        permissions=permissions,
        log_folder=default_log_path().parent,
        on_quit=quit_app,
        open_settings=settings.show,
        usage=lambda: (meter.last_days(1), meter.all_time()),
        token_mode=lambda: config.current.token_display,
        code_mode=lambda: code_mode.is_on(config.current.code_mode),
        set_code_mode=code_mode.set,
    )
    ui.attach(menu)
    meter.subscribe(ui.show_tokens)
    for problem in (loaded.warning, model_problem):
        if problem:
            ui.show(UiUpdate(STARTUP_ID, State.IDLE, "notice", problem))

    def try_install_tap() -> None:
        if input_monitoring_allowed():
            try:
                tap.install()
            except HotkeyError:
                log.log(None, "failed", reason="tap_install_failed")

    try_install_tap()
    # Opening SaySo should show something, not only add a small menu bar icon.
    _start_timer(SHOW_WINDOW_DELAY_S, settings.show, once=True)
    _start_timer(TAP_RETRY_S, try_install_tap, once=False)
    _start_timer(FIRST_RUN_DELAY_S, _ask_for_missing_permissions(permissions, menu), once=True)
    menu.run()
    return 0
