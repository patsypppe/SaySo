"""Microphone capture with AVAudioEngine (macOS only).

The microphone is open only between start() and stop(). Audio is passed on as
native buffers and is never saved. The tap callback runs on an audio thread.
"""

import threading
from collections.abc import Callable
from typing import Any

import AVFoundation
import Foundation
import numpy as np

from sayso.voice.audio_base import AudioChunk, AudioError

AUTHORIZED = 3  # AVAuthorizationStatusAuthorized
BUFFER_FRAMES = 1024
BUS = 0
MAX_RESTARTS = 3


def microphone_status() -> int:
    """0 not asked, 1 restricted, 2 denied, 3 allowed."""
    return int(
        AVFoundation.AVCaptureDevice.authorizationStatusForMediaType_(AVFoundation.AVMediaTypeAudio)
    )


def samples_of(buffer: Any) -> Any:
    """A copy of the first channel of an AVAudioPCMBuffer, or None if it has none."""
    frames = int(buffer.frameLength())
    channels = buffer.floatChannelData()
    if frames == 0 or channels is None:
        return None
    return np.frombuffer(channels[0].as_buffer(frames), dtype=np.float32).copy()


def samples_and_rate(buffer: Any) -> tuple[Any, float] | None:
    """The first channel and its rate, for whisper. None if the buffer has no audio."""
    samples = samples_of(buffer)
    return None if samples is None else (samples, float(buffer.format().sampleRate()))


def peak_of(buffer: Any) -> float:
    """The loudest sample in the first channel, 0.0 to 1.0."""
    samples = samples_of(buffer)
    return 0.0 if samples is None else float(np.abs(samples).max())


def _new_engine() -> Any:
    return AVFoundation.AVAudioEngine.alloc().init()


class MacAudioSource:
    def __init__(
        self,
        *,
        engine_factory: Callable[[], Any] = _new_engine,
        status: Callable[[], int] = microphone_status,
    ) -> None:
        self._engine_factory = engine_factory
        self._status = status
        self._lock = threading.Lock()
        self._engine: Any = None
        self._observer: Any = None
        self._restarts = 0
        self._peak = 0.0
        self._on_samples: Callable[[Any, float], None] | None = None

    def start(
        self,
        on_chunk: Callable[[AudioChunk], None],
        on_failure: Callable[[], None],
        on_samples: Callable[[Any, float], None] | None = None,
    ) -> None:
        with self._lock:
            if self._engine is not None:
                raise AudioError("the microphone is already open")
            if self._status() != AUTHORIZED:
                raise AudioError("microphone permission is not granted")
            self._peak = 0.0
            self._restarts = 0
            self._on_samples = on_samples
            self._engine = self._open(on_chunk, on_failure)

    def _open(self, on_chunk: Callable[[AudioChunk], None], on_failure: Callable[[], None]) -> Any:
        engine = self._engine_factory()
        self._capture(engine, on_chunk)

        def on_change(notification: Any) -> None:
            # Never block AVFoundation's thread: stopping the engine may wait for it.
            threading.Thread(
                target=self._handle_change,
                args=(engine, on_chunk, on_failure),
                daemon=True,
                name="sayso-audio-change",
            ).start()

        self._observer = Foundation.NSNotificationCenter.defaultCenter().addObserverForName_object_queue_usingBlock_(
            AVFoundation.AVAudioEngineConfigurationChangeNotification, engine, None, on_change
        )
        return engine

    def _capture(self, engine: Any, on_chunk: Callable[[AudioChunk], None]) -> None:
        """Install the tap in the input's current format and start. Raises AudioError."""
        node = engine.inputNode()
        audio_format = node.outputFormatForBus_(BUS)
        if audio_format.sampleRate() <= 0 or audio_format.channelCount() == 0:
            raise AudioError("no microphone found")

        rate = float(audio_format.sampleRate())

        def on_buffer(buffer: Any, when: Any) -> None:
            samples = samples_of(buffer)
            if samples is not None:
                self._peak = max(self._peak, float(np.abs(samples).max()))
                if self._on_samples is not None:
                    self._on_samples(samples, rate)
            on_chunk(buffer)

        node.installTapOnBus_bufferSize_format_block_(BUS, BUFFER_FRAMES, audio_format, on_buffer)
        engine.prepare()
        started, _error = engine.startAndReturnError_(None)
        if not started:
            node.removeTapOnBus_(BUS)
            raise AudioError("the audio engine did not start")

    def _handle_change(
        self,
        engine: Any,
        on_chunk: Callable[[AudioChunk], None],
        on_failure: Callable[[], None],
    ) -> None:
        """The hardware format changed (a headset switching mode, a device unplugged).

        macOS has stopped the engine. Restart it; report failure only if we cannot.
        """
        with self._lock:
            if engine is not self._engine:
                return  # already stopped
            self._restarts += 1
            if self._restarts <= MAX_RESTARTS and self._restart(engine, on_chunk):
                return
        on_failure()  # outside the lock: the controller will call stop()

    def _restart(self, engine: Any, on_chunk: Callable[[AudioChunk], None]) -> bool:
        try:
            engine.inputNode().removeTapOnBus_(BUS)
            self._capture(engine, on_chunk)
        except Exception:  # noqa: BLE001 - AVFoundation raises Objective-C errors too
            return False
        return True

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
