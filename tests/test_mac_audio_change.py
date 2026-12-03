"""What the microphone adapter does when macOS reports a hardware change.

Uses a stand-in engine, so no microphone is opened. Run with SAYSO_MAC_TESTS=1.
"""

import threading
from typing import Any

import pytest

pytestmark = pytest.mark.mac


class _Format:
    def __init__(self, rate: float) -> None:
        self.rate = rate

    def sampleRate(self) -> float:
        return self.rate

    def channelCount(self) -> int:
        return 1


class _Engine:
    """Plays both the engine and its input node."""

    def __init__(self) -> None:
        self.rate = 48000.0
        self.tap_rates: list[float] = []
        self.starts = 0
        self.restarted = threading.Event()

    def inputNode(self) -> "_Engine":
        return self

    def outputFormatForBus_(self, bus: int) -> _Format:
        return _Format(self.rate)

    def installTapOnBus_bufferSize_format_block_(
        self, bus: int, frames: int, audio_format: _Format, block: Any
    ) -> None:
        self.tap_rates.append(audio_format.rate)

    def removeTapOnBus_(self, bus: int) -> None:
        pass

    def prepare(self) -> None:
        pass

    def startAndReturnError_(self, error: None) -> tuple[bool, None]:
        self.starts += 1
        if self.starts > 1:
            self.restarted.set()
        return True, None

    def stop(self) -> None:
        pass


def _started() -> tuple[Any, _Engine, threading.Event]:
    from sayso.voice.audio import AUTHORIZED, MacAudioSource

    engine = _Engine()
    failed = threading.Event()
    source = MacAudioSource(engine_factory=lambda: engine, status=lambda: AUTHORIZED)
    source.start(lambda chunk: None, failed.set)
    return source, engine, failed


def _report_change(engine: _Engine) -> None:
    import AVFoundation
    import Foundation

    Foundation.NSNotificationCenter.defaultCenter().postNotificationName_object_(
        AVFoundation.AVAudioEngineConfigurationChangeNotification, engine
    )


def test_format_change_keeps_recording_with_the_new_format() -> None:
    source, engine, failed = _started()
    engine.rate = 16000.0  # what a Bluetooth headset does when its microphone opens
    _report_change(engine)
    assert engine.restarted.wait(1.0)
    assert engine.tap_rates == [48000.0, 16000.0]
    assert not failed.is_set()
    source.stop()


def test_losing_the_input_reports_failure() -> None:
    source, engine, failed = _started()
    engine.rate = 0.0
    _report_change(engine)
    assert failed.wait(1.0)
    source.stop()


def test_a_device_that_keeps_changing_reports_failure() -> None:
    from sayso.voice.audio import MAX_RESTARTS

    source, engine, failed = _started()
    for _ in range(MAX_RESTARTS):
        engine.restarted.clear()
        _report_change(engine)
        assert engine.restarted.wait(1.0)
    _report_change(engine)
    assert failed.wait(1.0)
    assert engine.starts == MAX_RESTARTS + 1
    source.stop()


def test_change_after_stop_is_ignored() -> None:
    source, engine, failed = _started()
    source.stop()
    _report_change(engine)
    assert not failed.wait(0.2)
    assert engine.starts == 1
