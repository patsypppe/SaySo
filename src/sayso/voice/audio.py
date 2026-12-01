"""Microphone capture with AVAudioEngine (macOS only).

The microphone is open only between start() and stop(). Audio is passed on as
native buffers and is never saved. The tap callback runs on an audio thread.
"""

import threading
from collections.abc import Callable
from typing import Any

import AVFoundation
import Foundation

from sayso.voice.audio_base import AudioChunk, AudioError

AUTHORIZED = 3  # AVAuthorizationStatusAuthorized
BUFFER_FRAMES = 1024
BUS = 0


def microphone_status() -> int:
    """0 not asked, 1 restricted, 2 denied, 3 allowed."""
    return int(
        AVFoundation.AVCaptureDevice.authorizationStatusForMediaType_(AVFoundation.AVMediaTypeAudio)
    )


def peak_of(buffer: Any) -> float:
    """The loudest sample in the first channel of an AVAudioPCMBuffer, 0.0 to 1.0."""
    frames = int(buffer.frameLength())
    channels = buffer.floatChannelData()
    if frames == 0 or channels is None:
        return 0.0
    first = channels[0]
    return float(max(abs(first[index]) for index in range(frames)))


class MacAudioSource:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._engine: Any = None
        self._observer: Any = None
        self._peak = 0.0

    def start(
        self, on_chunk: Callable[[AudioChunk], None], on_failure: Callable[[], None]
    ) -> None:
        with self._lock:
            if self._engine is not None:
                raise AudioError("the microphone is already open")
            if microphone_status() != AUTHORIZED:
                raise AudioError("microphone permission is not granted")
            self._peak = 0.0
            self._engine = self._open(on_chunk, on_failure)

    def _open(self, on_chunk: Callable[[AudioChunk], None], on_failure: Callable[[], None]) -> Any:
        engine = AVFoundation.AVAudioEngine.alloc().init()
        node = engine.inputNode()
        audio_format = node.outputFormatForBus_(BUS)
        if audio_format.sampleRate() <= 0 or audio_format.channelCount() == 0:
            raise AudioError("no microphone found")

        def on_buffer(buffer: Any, when: Any) -> None:
            self._peak = max(self._peak, peak_of(buffer))
            on_chunk(buffer)

        node.installTapOnBus_bufferSize_format_block_(BUS, BUFFER_FRAMES, audio_format, on_buffer)
        engine.prepare()
        started, _error = engine.startAndReturnError_(None)
        if not started:
            node.removeTapOnBus_(BUS)
            raise AudioError("the audio engine did not start")
        self._observer = Foundation.NSNotificationCenter.defaultCenter().addObserverForName_object_queue_usingBlock_(
            AVFoundation.AVAudioEngineConfigurationChangeNotification,
            engine,
            None,
            lambda notification: on_failure(),
        )
        return engine

    def stop(self) -> None:
        with self._lock:
            engine, self._engine = self._engine, None
            observer, self._observer = self._observer, None
        if observer is not None:
            Foundation.NSNotificationCenter.defaultCenter().removeObserver_(observer)
        if engine is not None:
            engine.inputNode().removeTapOnBus_(BUS)
            engine.stop()

    def peak_level(self) -> float:
        return min(1.0, self._peak)
