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
        AppleSpeechProvider(Config(), []).finish()


def test_provider_abort_and_send_without_start_are_safe() -> None:
    from sayso.voice.stt_apple import AppleSpeechProvider

    provider = AppleSpeechProvider(Config(), [])
    provider.abort()
    provider.send(object())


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
