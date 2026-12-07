"""Smoke tests for the Mac adapters. They touch real macOS frameworks but never
use the microphone or press keys. Run with: SAYSO_MAC_TESTS=1 uv run pytest -m mac
"""

import pytest

from sayso.storage.config import Config
from sayso.voice.audio_base import AudioError
from sayso.voice.stt_base import SpeechError

pytestmark = pytest.mark.mac


def test_audio_source_constructs_without_starting() -> None:
    from sayso.voice.audio import MacAudioSource

    source = MacAudioSource()
    assert source.peak_level() == 0.0
    source.stop()
    source.stop()  # safe twice


def test_peak_of_buffer_reads_the_loudest_sample() -> None:
    import AVFoundation

    from sayso.voice.audio import peak_of

    audio_format = AVFoundation.AVAudioFormat.alloc().initStandardFormatWithSampleRate_channels_(
        48000.0, 1
    )
    buffer = AVFoundation.AVAudioPCMBuffer.alloc().initWithPCMFormat_frameCapacity_(
        audio_format, 8
    )
    buffer.setFrameLength_(3)
    channel = buffer.floatChannelData()[0]
    for index, value in enumerate((0.1, -0.75, 0.3)):
        channel[index] = value
    assert peak_of(buffer) == pytest.approx(0.75)


def test_empty_buffer_has_zero_peak() -> None:
    import AVFoundation

    from sayso.voice.audio import peak_of

    audio_format = AVFoundation.AVAudioFormat.alloc().initStandardFormatWithSampleRate_channels_(
        48000.0, 1
    )
    buffer = AVFoundation.AVAudioPCMBuffer.alloc().initWithPCMFormat_frameCapacity_(
        audio_format, 8
    )
    assert peak_of(buffer) == 0.0


def test_provider_reports_on_device_support() -> None:
    from sayso.voice.stt_apple import AppleSpeechProvider

    assert AppleSpeechProvider(Config(), []).on_device_supported() is True


def test_provider_finish_without_start_raises_speech_error() -> None:
    from sayso.voice.stt_apple import AppleSpeechProvider

    with pytest.raises(SpeechError):
        AppleSpeechProvider(Config(), []).finish("r1")


def test_provider_abort_and_send_without_start_are_safe() -> None:
    from sayso.voice.stt_apple import AppleSpeechProvider

    provider = AppleSpeechProvider(Config(), [])
    provider.abort()
    provider.send("r1", object())


def test_provider_rejects_an_unknown_language() -> None:
    from sayso.voice.stt_apple import AppleSpeechProvider

    with pytest.raises(SpeechError):
        AppleSpeechProvider(Config(language="zz-ZZ"), []).start("r1")


def test_audio_start_without_permission_or_device_raises_audio_error_or_succeeds() -> None:
    from sayso.voice.audio import MacAudioSource

    source = MacAudioSource()
    try:
        source.start(lambda chunk: None, lambda: None)
    except AudioError:
        return  # permission not granted to this process: the expected case
    source.stop()


def test_event_tap_installs_and_removes_or_reports_missing_permission() -> None:
    from sayso.voice.hotkey import HOTKEYS
    from sayso.voice.hotkey_tap import EventTap, HotkeyError

    tap = EventTap(HOTKEYS["right_option"], lambda event: None)
    try:
        tap.install()
    except HotkeyError:
        return  # Input Monitoring not granted to this process
    tap.remove()
    tap.remove()  # safe twice


def test_overlay_panel_never_takes_focus() -> None:
    from sayso.ui.overlay import Overlay

    panel = Overlay().panel
    assert panel.canBecomeKeyWindow() is False
    assert panel.canBecomeMainWindow() is False
    assert panel.ignoresMouseEvents() is True
    assert panel.hidesOnDeactivate() is False


def test_overlay_shows_what_it_is_told() -> None:
    from sayso.controller import State, UiUpdate
    from sayso.ui.overlay import Overlay

    overlay = Overlay()
    overlay.apply(UiUpdate("r1", State.LISTENING, "interim", "open claude"))
    assert overlay.text == "open claude"
    overlay.apply(UiUpdate("r1", State.IDLE, "notice", "Heard nothing."))
    assert overlay.text == "Heard nothing."
    overlay.apply(UiUpdate("r1", State.FINALIZING, "heard", "next tab"))
    assert "next tab" in overlay.text


def test_permission_status_numbers_map_to_states() -> None:
    from sayso.ui.permissions import PermissionState
    from sayso.ui.permissions_mac import state_from_status

    assert state_from_status(3) is PermissionState.GRANTED
    assert state_from_status(0) is PermissionState.NOT_ASKED
    assert state_from_status(1) is PermissionState.DENIED
    assert state_from_status(2) is PermissionState.DENIED


def test_current_states_covers_every_permission() -> None:
    from sayso.ui.permissions import Permission
    from sayso.ui.permissions_mac import MacPermissions

    assert set(MacPermissions().current_states()) == set(Permission)


def test_menu_bar_title_follows_the_state() -> None:
    from sayso.controller import State
    from sayso.ui.menubar import title_for

    idle, listening = (title_for(state, error=False) for state in (State.IDLE, State.LISTENING))
    working = {
        title_for(state, error=False)
        for state in (State.FINALIZING, State.ROUTING, State.THINKING, State.EXECUTING)
    }
    assert len(working) == 1 and len({idle, listening, *working}) == 3
    assert title_for(State.IDLE, error=True) != title_for(State.IDLE, error=False)


def test_provider_abort_cancels_a_finish_that_is_still_waiting() -> None:
    import threading

    from sayso.voice import stt_apple

    ended = threading.Event()
    cancelled = threading.Event()

    class Request:
        def endAudio(self) -> None:
            ended.set()

    class Task:
        def cancel(self) -> None:
            cancelled.set()

    provider = stt_apple.AppleSpeechProvider(Config(), [])
    session = stt_apple._Session("r1", Request(), None)
    session.task = Task()
    provider._session = session  # a recording in progress, without using the microphone
    failures: list[SpeechError] = []

    def finish() -> None:
        try:
            provider.finish("r1")
        except SpeechError as error:
            failures.append(error)

    waiting = threading.Thread(target=finish)
    waiting.start()
    assert ended.wait(1.0)
    provider.abort()
    waiting.join(5.0)
    assert cancelled.is_set()
    assert [str(error) for error in failures] == ["cancelled"]


def test_provider_ignores_audio_and_finish_meant_for_an_earlier_recording() -> None:
    from sayso.voice import stt_apple

    class Request:
        def endAudio(self) -> None:
            raise AssertionError("ended the wrong recording")

        def appendAudioPCMBuffer_(self, chunk: object) -> None:
            raise AssertionError("fed the wrong recording")

    provider = stt_apple.AppleSpeechProvider(Config(), [])
    current = stt_apple._Session("r2", Request(), None)
    provider._session = current
    provider.send("r1", object())
    with pytest.raises(SpeechError):
        provider.finish("r1")
    assert provider._session is current
    assert current.active


def test_backend_reads_have_the_right_types() -> None:
    from sayso.actions.backend_mac import MacBackend
    from sayso.models import AppInfo

    backend = MacBackend()
    front = backend.front_app()
    assert front is None or isinstance(front, AppInfo)
    running = backend.running_apps()
    assert running and all(isinstance(app, AppInfo) for app in running)
    assert backend.is_running("com.apple.finder") is True
    assert backend.is_running("local.sayso.nothing") is False
    browser = backend.default_browser()
    assert browser is None or browser.bundle_id
    assert backend.secure_input() in (True, False)
    assert backend.can_control() in (True, False)


def test_backend_has_every_interface_method() -> None:
    from sayso.actions.backend_base import ActionBackend
    from sayso.actions.backend_mac import MacBackend

    wanted = {name for name in vars(ActionBackend) if not name.startswith("_")}
    assert wanted <= set(dir(MacBackend))


def test_every_state_has_menu_text() -> None:
    from sayso.controller import State
    from sayso.ui.menubar import STATUS_TEXT

    assert set(STATUS_TEXT) == set(State)


def test_overlay_shows_the_step_and_the_result() -> None:
    from sayso.controller import State, UiUpdate
    from sayso.ui.overlay import Overlay

    overlay = Overlay()
    overlay.apply(UiUpdate("r1", State.EXECUTING, "state", "open Notes"))
    assert overlay.text == "Open Notes…"
    overlay.apply(UiUpdate("r1", State.IDLE, "result", "Opened Notes."))
    assert overlay.text == "Opened Notes."


@pytest.mark.parametrize("method", ["force_front", "quit"])
def test_running_apps_are_looked_up_on_the_main_thread(
    monkeypatch: pytest.MonkeyPatch, method: str
) -> None:
    from sayso.actions import backend_mac
    from sayso.models import AppInfo

    reads: list[object] = []

    def on_main(read):
        reads.append(read())
        return reads[-1]

    monkeypatch.setattr(backend_mac, "_on_main", on_main)
    nothing = AppInfo("Nothing", "local.sayso.nothing")  # no such app, so nothing happens
    getattr(backend_mac.MacBackend(), method)(nothing)
    assert reads == [[]]


def test_opening_the_app_again_shows_settings() -> None:
    import rumps.rumps

    import sayso.ui.menubar  # noqa: F401  (adds the handler)

    selector = b"applicationShouldHandleReopen:hasVisibleWindows:"
    assert rumps.rumps.NSApp.instancesRespondToSelector_(selector)
    shown = []
    delegate = rumps.rumps.NSApp.alloc().init()
    delegate._app = {"_open_settings": lambda: shown.append(True)}
    delegate.applicationShouldHandleReopen_hasVisibleWindows_(None, False)
    assert shown == [True]


def test_token_chip_never_becomes_key_and_joins_all_spaces() -> None:
    import AppKit

    from sayso.ui.token_chip import TokenChip

    chip = TokenChip()
    assert chip.panel.canBecomeKeyWindow() is False
    assert chip.panel.canBecomeMainWindow() is False
    assert chip.panel.ignoresMouseEvents() is True
    behaviour = chip.panel.collectionBehavior()
    for bit in (
        AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces,
        AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary,
    ):
        assert behaviour & bit


def test_mac_speaker_starts_quiet_and_can_be_stopped_without_speaking() -> None:
    from sayso.voice.speak_mac import MacSpeaker

    speaker = MacSpeaker(lambda: "en-US")
    assert speaker.speaking() is False
    speaker.stop()  # nothing is said in tests
    assert speaker.speaking() is False
