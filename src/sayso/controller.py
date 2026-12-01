"""The listening half of SaySo's state machine (Milestone 1).

IDLE -> LISTENING -> FINALIZING -> IDLE. Routing and acting arrive in Milestone 2.
Every press gets a new request id; results that carry an old id are dropped.

Threading: on_signal, on_interim, tick and the audio callback may be called from
different threads. They only change state and call the injected collaborators,
which must not block. provider.finish() runs through `background`.
"""

import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal, Protocol

from sayso.clock import Clock
from sayso.storage.config import Config
from sayso.storage.eventlog import EventLog
from sayso.voice.audio_base import AudioChunk, AudioError, AudioSource
from sayso.voice.hotkey import HotkeySignal
from sayso.voice.stt_base import SpeechError, SpeechProvider

MS_PER_SECOND = 1000.0
NOTICE_NO_MICROPHONE = "No microphone available. Check the Microphone permission."
NOTICE_SPEECH_UNAVAILABLE = "Speech recognition is not available right now."


class State(StrEnum):
    IDLE = "idle"
    LISTENING = "listening"
    FINALIZING = "finalizing"


@dataclass(frozen=True)
class UiUpdate:
    request_id: str
    state: State
    kind: Literal["state", "listening", "interim", "heard", "notice"]
    text: str = ""


class UiSink(Protocol):
    def show(self, update: UiUpdate) -> None:
        """Must not block. The Mac UI hops to the main thread."""
        ...


class Background(Protocol):
    def submit(self, job: Callable[[], None]) -> None: ...


def _default_id() -> str:
    return secrets.token_hex(6)


class Controller:
    def __init__(
        self,
        *,
        clock: Clock,
        provider: SpeechProvider,
        audio: AudioSource,
        ui: UiSink,
        log: EventLog,
        config: Config,
        background: Background,
        new_id: Callable[[], str] = _default_id,
    ) -> None:
        self._clock = clock
        self._provider = provider
        self._audio = audio
        self._ui = ui
        self._log = log
        self._config = config
        self._background = background
        self._new_id = new_id
        self._lock = threading.RLock()
        self._state = State.IDLE
        self._request_id: str | None = None
        self._pressed_at = 0.0
        self._heard_audio = False
        provider.on_interim = self.on_interim

    @property
    def state(self) -> State:
        with self._lock:
            return self._state

    def on_signal(self, signal: HotkeySignal) -> None:
        with self._lock:
            if signal is HotkeySignal.PRESS:
                self._press()
            elif signal is HotkeySignal.RELEASE:
                self._release()
            elif self._state is not State.IDLE:
                self._cancel("cancel_signal")

    def on_interim(self, request_id: str, text: str) -> None:
        with self._lock:
            if request_id != self._request_id or self._state is State.IDLE:
                return
            self._ui.show(UiUpdate(request_id, self._state, "interim", text))

    def _press(self) -> None:
        if self._state is not State.IDLE:
            self._cancel("new_press")
        request_id = self._new_id()
        self._request_id = request_id
        self._state = State.LISTENING
        self._pressed_at = self._clock.monotonic()
        self._heard_audio = False
        self._log.log(request_id, "press")
        self._ui.show(UiUpdate(request_id, State.LISTENING, "state"))
        try:
            self._provider.start(request_id)
        except SpeechError:
            self._fail(request_id, NOTICE_SPEECH_UNAVAILABLE, "speech_start_failed")
            return
        try:
            self._audio.start(self._on_audio)
        except AudioError:
            self._abort_provider(request_id)
            self._fail(request_id, NOTICE_NO_MICROPHONE, "audio_start_failed")

    def _release(self) -> None:
        request_id = self._request_id
        if self._state is not State.LISTENING or request_id is None:
            return
        held_ms = (self._clock.monotonic() - self._pressed_at) * MS_PER_SECOND
        if held_ms < self._config.min_press_ms:
            self._cancel("short_press")
            return
        self._audio.stop()
        self._state = State.FINALIZING
        self._log.log(request_id, "release", duration_ms=int(held_ms))
        self._ui.show(UiUpdate(request_id, State.FINALIZING, "state"))
        self._background.submit(lambda: self._finalize(request_id))

    def _finalize(self, request_id: str) -> None:
        self._provider.finish()
        with self._lock:
            if request_id != self._request_id:
                return
            self._to_idle()

    def _on_audio(self, chunk: AudioChunk) -> None:
        with self._lock:
            if self._state is not State.LISTENING or self._request_id is None:
                return
            if not self._heard_audio:
                self._heard_audio = True
                self._ui.show(UiUpdate(self._request_id, State.LISTENING, "listening"))
            self._provider.send(chunk)

    def _cancel(self, reason: str) -> None:
        request_id = self._request_id
        if request_id is None:
            return
        if self._state is State.LISTENING:
            self._audio.stop()
        self._abort_provider(request_id)
        self._log.log(request_id, "cancelled", reason=reason)
        self._to_idle()

    def _abort_provider(self, request_id: str) -> None:
        try:
            self._provider.abort()
        except SpeechError:
            self._log.log(request_id, "abort_failed")

    def _fail(self, request_id: str, notice: str, code: str) -> None:
        self._log.log(request_id, "failed", reason=code)
        self._to_idle()
        self._ui.show(UiUpdate(request_id, State.IDLE, "notice", notice))

    def _to_idle(self) -> None:
        request_id = self._request_id
        self._state = State.IDLE
        self._request_id = None
        if request_id is not None:
            self._ui.show(UiUpdate(request_id, State.IDLE, "state"))
