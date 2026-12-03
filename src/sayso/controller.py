"""SaySo's state machine.

IDLE -> LISTENING -> FINALIZING -> ROUTING -> [THINKING] -> EXECUTING -> IDLE.
Every press gets a new request id and cancels what was running; results that
carry an old id are dropped.

Threading: on_signal, on_interim, tick and the audio callback may be called from
different threads. They only change state and call the injected collaborators,
which must not block. provider.finish() runs through `background`; routing and actions
run through `actions`, which must run one job at a time.
"""

import secrets
import threading
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal, Protocol

from sayso.actions.describe import phrase
from sayso.actions.executor import CancelToken, Executor
from sayso.brain.rephrase import Rephraser
from sayso.brain.router import RouteContext
from sayso.clock import Clock
from sayso.command import (
    NOTICE_ACTION_ERROR,
    CommandOutcome,
    CommandRunner,
    stopped_message,
)
from sayso.models import Action
from sayso.storage.config import Config
from sayso.storage.eventlog import EventLog
from sayso.voice.audio_base import AudioChunk, AudioError, AudioSource
from sayso.voice.hotkey import HotkeySignal
from sayso.voice.stt_base import SpeechError, SpeechProvider, SpeechTimeout

MS_PER_SECOND = 1000.0
NOTICE_NO_MICROPHONE = "No microphone available. Check the Microphone permission."
NOTICE_SPEECH_UNAVAILABLE = "Speech recognition is not available right now."
NOTICE_MICROPHONE_LOST = "The microphone stopped. Nothing was done."
NOTICE_INTERNAL_ERROR = "Something went wrong. Nothing was done."
NOTICE_HEARD_NOTHING = "Heard nothing. Nothing was done."


class State(StrEnum):
    IDLE = "idle"
    LISTENING = "listening"
    FINALIZING = "finalizing"
    ROUTING = "routing"
    THINKING = "thinking"  # waiting for the model
    EXECUTING = "executing"


CAPTURING = (State.LISTENING, State.FINALIZING)


@dataclass(frozen=True)
class UiUpdate:
    request_id: str
    state: State
    kind: Literal["state", "listening", "interim", "heard", "result", "notice"]
    text: str = ""


class UiSink(Protocol):
    def show(self, update: UiUpdate) -> None:
        """Must not block. The Mac UI hops to the main thread."""
        ...


class TranscriptSink(Protocol):
    def add(self, heard: str) -> None: ...


class Background(Protocol):
    def submit(self, job: Callable[[], None]) -> None: ...


def _default_id() -> str:
    return secrets.token_hex(6)


@dataclass(frozen=True)
class _Outcome:
    status: str  # a short code for the log: heard, empty, timeout, speech_error, internal_error
    text: str = ""
    notice: str = ""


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
        executor: Executor,
        context: Callable[[], RouteContext],
        actions: Background,
        new_id: Callable[[], str] = _default_id,
        transcripts: TranscriptSink | None = None,
        rephraser: Rephraser | None = None,
    ) -> None:
        self._clock = clock
        self._provider = provider
        self._audio = audio
        self._ui = ui
        self._log = log
        self._config = config
        self._background = background
        self._new_id = new_id
        self._transcripts = transcripts
        self._commands = CommandRunner(
            context, executor, log, rephraser, config.agent_request_timeout_s
        )
        self._actions = actions
        self._token = CancelToken()
        self._action: Action | None = None
        self._stopped_notice: str | None = None
        self._lock = threading.RLock()
        self._state = State.IDLE
        self._request_id: str | None = None
        self._pressed_at = 0.0
        self._heard_audio = False
        self._released_at: float | None = None
        self._chunks = 0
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

    def tick(self) -> None:
        """Call about every 50 ms from a worker thread: tail, recording limit, speech timeout."""
        with self._lock:
            request_id = self._request_id
            if request_id is None:
                return
            if self._state is State.LISTENING:
                self._tick_listening(request_id)
            elif (
                self._state is State.FINALIZING
                and self._elapsed_ms(self._released_at)
                >= self._config.speech_timeout_s * MS_PER_SECOND
            ):
                if self._transcripts is not None:
                    self._transcripts.add("")  # keeps saved lines aligned with the phrase list
                self._cancel("speech_timeout", NOTICE_HEARD_NOTHING)

    def _tick_listening(self, request_id: str) -> None:
        if self._released_at is None:
            if self._elapsed_ms(self._pressed_at) >= self._config.max_recording_s * MS_PER_SECOND:
                limit = f"{self._config.max_recording_s:g}"
                self._cancel("recording_limit", f"Stopped after {limit} seconds. Nothing was done.")
        elif self._elapsed_ms(self._released_at) >= self._config.audio_tail_ms:
            self._start_finalizing(request_id)

    def _elapsed_ms(self, since: float | None) -> int:
        if since is None:
            return 0
        return round((self._clock.monotonic() - since) * MS_PER_SECOND)

    def on_interim(self, request_id: str, text: str) -> None:
        with self._lock:
            if request_id != self._request_id or self._state not in CAPTURING:
                return
            self._ui.show(UiUpdate(request_id, self._state, "interim", text))

    def on_audio_failed(self, request_id: str) -> None:
        """The microphone stopped working. Ignored if it belongs to an old request."""
        with self._lock:
            if request_id == self._request_id and self._state is State.LISTENING:
                self._cancel("audio_failed", NOTICE_MICROPHONE_LOST)

    def on_internal_error(self) -> None:
        """Something unexpected failed. Log it (no details) and return to idle."""
        with self._lock:
            self._log.log(self._request_id, "worker_error")
            self._cancel("internal_error", NOTICE_INTERNAL_ERROR)

    def _press(self) -> None:
        self._stopped_notice = None
        if self._state is not State.IDLE:
            self._cancel("new_press")
        request_id = self._new_id()
        self._request_id = request_id
        self._state = State.LISTENING
        self._pressed_at = self._clock.monotonic()
        self._heard_audio = False
        self._released_at = None
        self._chunks = 0
        self._log.log(request_id, "press")
        self._ui.show(UiUpdate(request_id, State.LISTENING, "state"))
        try:
            self._provider.start(request_id)
        except SpeechError:
            self._fail(request_id, NOTICE_SPEECH_UNAVAILABLE, "speech_start_failed")
            return
        try:
            self._audio.start(
                lambda chunk: self._on_audio(request_id, chunk),
                lambda: self.on_audio_failed(request_id),
            )
        except AudioError:
            self._abort_provider(request_id)
            self._fail(request_id, NOTICE_NO_MICROPHONE, "audio_start_failed")

    def _release(self) -> None:
        request_id = self._request_id
        if self._state is not State.LISTENING or request_id is None or self._released_at is not None:
            return
        held_ms = self._elapsed_ms(self._pressed_at)
        if held_ms < self._config.min_press_ms:
            # A quick tap that stopped a command must not lose the "Stopped" message.
            self._cancel("short_press", self._stopped_notice)
            return
        self._released_at = self._clock.monotonic()
        self._log.log(request_id, "release", duration_ms=held_ms)

    def _start_finalizing(self, request_id: str) -> None:
        self._stop_audio(request_id)
        self._state = State.FINALIZING
        self._ui.show(UiUpdate(request_id, State.FINALIZING, "state"))
        self._background.submit(lambda: self._finalize(request_id))

    def _finalize(self, request_id: str) -> None:
        try:
            text = self._provider.finish(request_id).strip()
        except SpeechTimeout:
            outcome = _Outcome("timeout", notice=NOTICE_HEARD_NOTHING)
        except SpeechError:
            outcome = _Outcome("speech_error", notice=NOTICE_SPEECH_UNAVAILABLE)
        except Exception:  # noqa: BLE001 - a thread boundary: never leave the controller stuck
            outcome = _Outcome("internal_error", notice=NOTICE_SPEECH_UNAVAILABLE)
        else:
            outcome = _Outcome("heard", text) if text else _Outcome("empty", notice=NOTICE_HEARD_NOTHING)
        self._deliver(request_id, outcome)

    def _deliver(self, request_id: str, outcome: _Outcome) -> None:
        with self._lock:
            if request_id != self._request_id or self._state is not State.FINALIZING:
                self._log.log(request_id, "late_result")
                return
            self._log.log(
                request_id,
                "final",
                status=outcome.status,
                duration_ms=self._elapsed_ms(self._released_at),
            )
            if self._transcripts is not None:
                self._transcripts.add(outcome.text)
            if outcome.status == "heard":
                self._ui.show(UiUpdate(request_id, State.FINALIZING, "heard", outcome.text))
                self._start_command(request_id, outcome.text)
                return
            self._to_idle()
            self._ui.show(UiUpdate(request_id, State.IDLE, "notice", outcome.notice))

    def _start_command(self, request_id: str, heard: str) -> None:
        token = CancelToken()
        self._token = token
        self._action = None
        self._state = State.ROUTING
        released_at = self._released_at
        self._ui.show(UiUpdate(request_id, State.ROUTING, "state"))
        self._actions.submit(lambda: self._run_command(request_id, heard, token, released_at))

    def _run_command(
        self, request_id: str, heard: str, token: CancelToken, released_at: float | None
    ) -> None:
        # Runs on the action thread, without the lock: a new press must get through.
        try:
            outcome = self._commands.run(
                request_id,
                heard,
                token,
                starting=lambda action: self._starting(request_id, action),
                since_release_ms=lambda: self._elapsed_ms(released_at),
                thinking=lambda: self._thinking(request_id),
            )
        except Exception:  # noqa: BLE001 - a thread boundary: never leave the controller stuck
            self._log.log(request_id, "failed", reason="action_error")
            outcome = CommandOutcome("notice", NOTICE_ACTION_ERROR)
        self._finish_command(request_id, outcome)

    def _thinking(self, request_id: str) -> bool:
        with self._lock:
            if request_id != self._request_id:
                return False
            self._state = State.THINKING
            self._ui.show(UiUpdate(request_id, State.THINKING, "state"))
            return True

    def _starting(self, request_id: str, action: Action) -> bool:
        with self._lock:
            if request_id != self._request_id:
                return False
            self._action = action
            self._state = State.EXECUTING
            self._ui.show(UiUpdate(request_id, State.EXECUTING, "state", phrase(action)))
            return True

    def _finish_command(self, request_id: str, outcome: CommandOutcome | None) -> None:
        with self._lock:
            if request_id != self._request_id or self._state in CAPTURING:
                self._log.log(request_id, "late_result")
                return
            self._to_idle()
            if outcome is not None:
                self._ui.show(UiUpdate(request_id, State.IDLE, outcome.kind, outcome.text))

    def _on_audio(self, request_id: str, chunk: AudioChunk) -> None:
        # Runs on the audio thread. It must never take self._lock: stopping the
        # microphone (under that lock) may wait for this callback to return.
        if self._state is not State.LISTENING or request_id != self._request_id:
            return
        self._chunks += 1
        if not self._heard_audio:
            self._heard_audio = True
            self._log.log(request_id, "first_audio", duration_ms=self._elapsed_ms(self._pressed_at))
            self._ui.show(UiUpdate(request_id, State.LISTENING, "listening"))
        self._provider.send(request_id, chunk)

    def _cancel(self, reason: str, notice: str | None = None) -> None:
        request_id = self._request_id
        if request_id is None:
            return
        if self._state is State.LISTENING:
            self._stop_audio(request_id)
        if self._state in CAPTURING:
            self._abort_provider(request_id)
        else:
            self._token.cancel()
            self._stopped_notice = stopped_message(self._token, self._action)
            notice = notice or self._stopped_notice
        self._log.log(request_id, "cancelled", reason=reason)
        self._to_idle()
        if notice is not None:
            self._ui.show(UiUpdate(request_id, State.IDLE, "notice", notice))

    def _stop_audio(self, request_id: str) -> None:
        self._audio.stop()
        self._log.log(
            request_id,
            "audio_stopped",
            peak_level=round(self._audio.peak_level(), 3),
            chunks=self._chunks,
        )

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
