"""SaySo's state machine.

IDLE -> LISTENING -> FINALIZING -> ROUTING -> [THINKING] -> EXECUTING -> IDLE.
In toggle mode a tap starts a session: a pause ends the words, and after the command
it listens again until another tap, a long silence or a failure.
Every press gets a new request id and cancels what was running; results that
carry an old id are dropped.

Threading: on_signal, on_interim, tick and the audio callback may be called from
different threads. They only change state and call the injected collaborators,
which must not block. provider.finish() runs through `background`; routing and actions
run through `actions`, which must run one job at a time.
"""

import secrets
import threading
import traceback
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Protocol

from sayso.actions.executor import CancelToken, Executor
from sayso.brain.agent import Agent
from sayso.brain.clarify import Questions
from sayso.brain.code_mode import CodeMode
from sayso.brain.lessons import Corrections
from sayso.brain.memory import Memory
from sayso.brain.router import RouteContext
from sayso.clock import Clock
from sayso.command import (
    NOTICE_ACTION_ERROR,
    NOTICE_STALE_APP,
    CommandOutcome,
    CommandRunner,
    stopped_message,
)
from sayso.extras import Extras
from sayso.storage.config import Config
from sayso.storage.eventlog import EventLog
from sayso.storage.history import HistoryStore, UsageMeter
from sayso.storage.lessons import LessonStore
from sayso.storage.routines import RoutineStore
from sayso.storage.snippets import SnippetStore
from sayso.storage.transcripts import TranscriptRecorder, TranscriptSink
from sayso.ui_events import (
    CAPTURING,
    NOTICE_HEARD_NOTHING,
    NOTICE_INTERNAL_ERROR,
    NOTICE_MICROPHONE_LOST,
    NOTICE_NO_MICROPHONE,
    NOTICE_SAY_AGAIN,
    NOTICE_SPEECH_UNAVAILABLE,
    NOTICE_STOPPED_LISTENING,
    State,
    UiSink,
    UiUpdate,
)
from sayso.voice.audio_base import AudioChunk, AudioError, AudioSource
from sayso.voice.endpoint import Wait
from sayso.voice.heard import Heard
from sayso.voice.hotkey import HotkeySignal
from sayso.voice.pause_watch import PauseWatcher
from sayso.voice.speak import MAX_SPEAK_S, QUIET_GAP_S, NoSpeaker, Speaker, spoken_text
from sayso.voice.stt_base import SpeechError, SpeechProvider, SpeechTimeout
from sayso.voice.turn_base import NoJudge, TurnJudge
from sayso.voice.turn_words import classify

MS_PER_SECOND = 1000.0


class Background(Protocol):
    def submit(self, job: Callable[[], None]) -> None: ...


def _default_id() -> str:
    return secrets.token_hex(6)


@dataclass(frozen=True)
class _Outcome:
    status: str  # a short code for the log: heard, empty, timeout, speech_error, internal_error
    heard: Heard = Heard("")
    notice: str = ""


def error_place(error: BaseException) -> tuple[str, str]:
    """The error's type and SaySo's last line before it, such as "executor.552", for the log.
    Never the message, which could hold the owner's words."""
    frames = traceback.extract_tb(error.__traceback__)
    ours = [frame for frame in frames if "sayso" in Path(frame.filename).parts] or frames
    place = f"{Path(ours[-1].filename).stem}.{ours[-1].lineno}" if ours else "unknown"
    return type(error).__name__.lower()[:40], place.lower()[:40]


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
        agent: Agent | None = None,
        judge: TurnJudge | None = None,
        names: Callable[[], RouteContext] | None = None,
        history: HistoryStore | None = None,
        meter: UsageMeter | None = None,
        lessons: LessonStore | None = None,
        speaker: Speaker | None = None,
        routines: RoutineStore | None = None,
        extras: Extras | None = None,
        snippets: SnippetStore | None = None,
        code_mode: CodeMode | None = None,
    ) -> None:
        self._clock = clock
        self._judge = judge or NoJudge()
        # Installed apps and the owner's names, for the word rules. Never asks the Mac.
        self._names = names or (lambda: RouteContext((), config.aliases, config.sites))
        self._watch = PauseWatcher()
        self._provider = provider
        self._audio = audio
        self._ui = ui
        self._log = log
        self._config = config
        self._background = background
        self._new_id = new_id
        self._records = TranscriptRecorder(transcripts)
        self._commands = CommandRunner(
            context, executor, log, agent, Memory(clock), history, meter, Questions(clock),
            lessons, Corrections(clock), routines, extras=extras, snippets=snippets,
            code_mode=code_mode or CodeMode(),
        )
        self._actions = actions
        self._executor = executor
        self._speaker: Speaker = speaker or NoSpeaker()
        self._resume_at: float | None = None  # listening waits for the voice until then
        self._quiet_since: float | None = None
        self._token = CancelToken()
        self._step = ""
        self._stopped_notice: str | None = None
        self._lock = threading.RLock()
        self._state = State.IDLE
        self._request_id: str | None = None
        self._pressed_at = 0.0
        self._heard_audio = False
        self._released_at: float | None = None
        self._chunks = 0
        self._session_on = False  # toggle mode: listen again after each command
        self._ending: dict[str, object] = {}  # why the words ended, for the test record
        self._banner = ""  # the last result, kept on screen while listening again
        provider.on_interim = self.on_interim

    @property
    def state(self) -> State:
        with self._lock:
            return self._state

    def on_signal(self, signal: HotkeySignal) -> None:
        with self._lock:
            toggle = self._config.listen_mode == "toggle"
            if signal is HotkeySignal.PRESS:
                if toggle:
                    self._tap()
                else:
                    self._press()
            elif signal is HotkeySignal.RELEASE:
                if not toggle:
                    self._release()
            else:  # another key during a press, sleep, screen lock or quit
                self._session_on = False
                self._stop_speaking()
                if self._state is not State.IDLE:
                    self._cancel("cancel_signal")

    def tick(self) -> None:
        """Call about every 50 ms from a worker thread: tail, recording limit, speech timeout."""
        with self._lock:
            if self._resume_at is not None:
                self._maybe_resume()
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
                self._record("", result="timeout")  # keeps lines aligned with the phrase list
                self._cancel("speech_timeout", NOTICE_HEARD_NOTHING)

    def _tick_listening(self, request_id: str) -> None:
        if self._released_at is None:
            if wait := self._finished_wait(request_id):
                self._note_end(request_id, wait)
                self._end_words()
            elif self._elapsed_ms(self._pressed_at) >= self._config.max_recording_s * MS_PER_SECOND:
                if self._session_on and not self._watch.has_words:
                    self._cancel("idle_off", NOTICE_STOPPED_LISTENING)
                    return
                limit = f"{self._config.max_recording_s:g}"
                self._cancel("recording_limit", f"Stopped after {limit} seconds. Nothing was done.")
        elif self._elapsed_ms(self._released_at) >= self._config.audio_tail_ms:
            self._start_finalizing(request_id)

    def _finished_wait(self, request_id: str) -> Wait | None:
        """In a tap session: the wait that has just run out, if one has."""
        if not self._session_on:
            return None
        now, smart = self._clock.monotonic(), self._config.smart_pause
        if smart and (version := self._watch.wanted_verdict(now)) is not None:
            self._judge.ask(request_id, version, self.on_verdict)
        return self._watch.due(now, self._config.pause_s, smart=smart)

    def _note_end(self, request_id: str, wait: Wait) -> None:
        kind, probability = self._watch.last
        fields: dict[str, int | float | str] = {
            "end": wait.reason, "wait_ms": round(wait.seconds * MS_PER_SECOND), "kind": str(kind),
        }
        if probability is not None:
            fields["turn_p"] = round(probability, 3)
        self._ending = dict(fields)
        self._log.log(request_id, "end_of_words", **fields)

    def on_verdict(self, request_id: str, version: int, probability: float) -> None:
        with self._lock:
            if request_id == self._request_id and self._state is State.LISTENING:
                self._watch.verdict(version, probability)

    def _elapsed_ms(self, since: float | None) -> int:
        if since is None:
            return 0
        return round((self._clock.monotonic() - since) * MS_PER_SECOND)

    def on_interim(self, request_id: str, text: str) -> None:
        with self._lock:
            if request_id != self._request_id or self._state not in CAPTURING:
                return
            self._watch.heard(text, classify(text, self._names()), self._clock.monotonic())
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

    def _tap(self) -> None:
        """Toggle mode: start listening, or stop whatever is going on."""
        if self._resume_at is not None:  # a tap cuts the voice short and listens
            self._listen()
            return
        if not self._session_on and self._state is State.IDLE:
            self._session_on = True
            self._banner = ""
            self._stopped_notice = None
            self._listen()
            return
        self._session_on = False
        if self._state is State.LISTENING:
            if self._released_at is None:
                self._end_words()  # run what was said, then stay off
        elif self._state not in (State.IDLE, State.FINALIZING):
            self._cancel("new_press")  # the hotkey always stops a running command

    def _press(self) -> None:
        self._stopped_notice = None
        if self._state is not State.IDLE:
            self._cancel("new_press")
        self._listen()

    def _stop_speaking(self) -> None:
        if self._resume_at is not None or self._speaker.speaking():
            self._speaker.stop()
        self._resume_at = self._quiet_since = None

    def _maybe_resume(self) -> None:
        """After a spoken result: listen again once the voice has ended (or time is up)."""
        now = self._clock.monotonic()
        assert self._resume_at is not None
        if not self._session_on or self._state is not State.IDLE:
            self._resume_at = self._quiet_since = None
            return
        late = now >= self._resume_at
        if self._speaker.speaking() and not late:
            self._quiet_since = None
            return
        if self._quiet_since is None:
            self._quiet_since = now
        if late or now - self._quiet_since >= QUIET_GAP_S:
            self._listen()

    def _listen(self) -> None:
        self._stop_speaking()  # the microphone is never open while SaySo is talking
        request_id = self._new_id()
        self._request_id = request_id
        self._state = State.LISTENING
        self._pressed_at = self._clock.monotonic()
        self._heard_audio = False
        self._released_at = None
        self._chunks = 0
        self._watch.reset()
        self._ending = {}
        self._judge.begin(request_id)
        self._log.log(request_id, "press")
        self._ui.show(UiUpdate(request_id, State.LISTENING, "state", self._banner))
        try:
            self._provider.start(request_id)
        except SpeechError:
            self._fail(request_id, NOTICE_SPEECH_UNAVAILABLE, "speech_start_failed")
            return
        try:
            self._audio.start(
                lambda chunk: self._on_audio(request_id, chunk),
                lambda: self.on_audio_failed(request_id),
                lambda samples, rate: self._judge.add(request_id, samples, rate),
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
        self._end_words()

    def _end_words(self) -> None:
        """Stop taking words; the audio tail runs before the transcript is finished."""
        self._released_at = self._clock.monotonic()
        self._log.log(self._request_id, "release", duration_ms=self._elapsed_ms(self._pressed_at))

    def _start_finalizing(self, request_id: str) -> None:
        self._stop_audio(request_id)
        self._state = State.FINALIZING
        self._ui.show(UiUpdate(request_id, State.FINALIZING, "state"))
        self._background.submit(lambda: self._finalize(request_id))

    def _finalize(self, request_id: str) -> None:
        try:
            heard = self._provider.finish(request_id)
        except SpeechTimeout:
            outcome = _Outcome("timeout", notice=NOTICE_HEARD_NOTHING)
        except SpeechError:
            outcome = _Outcome("speech_error", notice=NOTICE_SPEECH_UNAVAILABLE)
        except Exception:
            outcome = _Outcome("internal_error", notice=NOTICE_SPEECH_UNAVAILABLE)
        else:
            text = heard.text.strip()
            outcome = (
                _Outcome("heard", replace(heard, text=text))
                if text
                else _Outcome("empty", notice=NOTICE_HEARD_NOTHING)
            )
        self._deliver(request_id, outcome)

    def _deliver(self, request_id: str, outcome: _Outcome) -> None:
        with self._lock:
            if request_id != self._request_id or self._state is not State.FINALIZING:
                self._log.log(request_id, "late_result")
                return
            self._log_final(request_id, outcome)
            if outcome.status == "heard":
                text = outcome.heard.text
                self._records.start(
                    heard=text,
                    mode=self._config.listen_mode,
                    **self._ending,
                    **outcome.heard.clues(),
                )
                self._ui.show(UiUpdate(request_id, State.FINALIZING, "heard", text))
                self._start_command(request_id, outcome.heard)
                return
            self._record("", result="empty" if outcome.status == "empty" else outcome.status)
            self._to_idle()
            if outcome.status == "empty" and self._config.listen_mode == "toggle":
                if self._session_on:
                    if self._watch.has_words:  # words were heard: never drop them without saying so
                        self._banner = NOTICE_SAY_AGAIN
                    self._listen()
                else:
                    self._ui.show(UiUpdate(request_id, State.IDLE, "notice", NOTICE_STOPPED_LISTENING))
                return
            self._session_on = False
            self._ui.show(UiUpdate(request_id, State.IDLE, "notice", outcome.notice))

    def _log_final(self, request_id: str, outcome: _Outcome) -> None:
        """Counts and numbers only: they answer what Apple gives on this Mac, never the words."""
        fields: dict[str, int | float | str] = {
            "status": outcome.status,
            "duration_ms": self._elapsed_ms(self._released_at),
        }
        fields["lang"] = self._config.language.casefold()
        if outcome.status == "heard":
            fields["tuned"] = outcome.heard.tuned
            fields["alternatives"] = len(outcome.heard.alternatives)
            if outcome.heard.confidence is not None:
                fields["confidence"] = round(outcome.heard.confidence, 2)
        self._log.log(request_id, "final", **fields)

    def _record(self, heard: str, **fields: object) -> None:
        self._records.start(heard=heard, mode=self._config.listen_mode)
        self._records.finish(**fields)

    def _start_command(self, request_id: str, heard: Heard) -> None:
        token = CancelToken()
        self._token = token
        self._step = ""
        self._state = State.ROUTING
        released_at = self._released_at
        self._ui.show(UiUpdate(request_id, State.ROUTING, "state"))
        self._actions.submit(lambda: self._run_command(request_id, heard, token, released_at))

    def _run_command(
        self, request_id: str, heard: Heard, token: CancelToken, released_at: float | None
    ) -> None:
        # Runs on the action thread, without the lock: a new press must get through.
        try:
            outcome = self._commands.run(
                request_id,
                heard,
                token,
                starting=lambda step: self._starting(request_id, step),
                since_release_ms=lambda: self._elapsed_ms(released_at),
                thinking=lambda: self._thinking(request_id),
            )
        except Exception as error:
            kind, place = error_place(error)
            self._log.log(request_id, "failed", reason="action_error", kind=kind, code=place)
            # A part loaded late from a bundle that was replaced while SaySo was open.
            stale = isinstance(error, ImportError)
            outcome = CommandOutcome("notice", NOTICE_STALE_APP if stale else NOTICE_ACTION_ERROR)
        self._finish_command(request_id, outcome, self._words_to_say(outcome))

    def _words_to_say(self, outcome: CommandOutcome | None) -> str | None:
        if not self._config.speak_results:
            return None
        return spoken_text(outcome, secure=self._executor.backend.secure_input())

    def _thinking(self, request_id: str) -> bool:
        with self._lock:
            if request_id != self._request_id:
                return False
            self._state = State.THINKING
            self._ui.show(UiUpdate(request_id, State.THINKING, "state"))
            return True

    def _starting(self, request_id: str, step: str) -> bool:
        with self._lock:
            if request_id != self._request_id:
                return False
            self._step = step
            self._state = State.EXECUTING
            self._ui.show(UiUpdate(request_id, State.EXECUTING, "state", step))
            return True

    def _finish_command(
        self, request_id: str, outcome: CommandOutcome | None, spoken: str | None = None
    ) -> None:
        with self._lock:
            if request_id != self._request_id or self._state in CAPTURING:
                self._log.log(request_id, "late_result")
                return
            self._to_idle()
            if outcome is not None:
                self._records.finish(**outcome.trace.fields())
                self._ui.show(UiUpdate(request_id, State.IDLE, outcome.kind, outcome.text))
            if self._session_on:
                self._banner = "" if outcome is None else outcome.text
            if spoken:
                self._speaker.say(spoken)
                if self._session_on:
                    self._resume_at = self._clock.monotonic() + MAX_SPEAK_S
                    self._quiet_since = None
                    return
            if self._session_on:
                self._listen()

    def _on_audio(self, request_id: str, chunk: AudioChunk) -> None:
        # Runs on the audio thread. It must never take self._lock: stopping the
        # microphone (under that lock) may wait for this callback to return.
        if self._state is not State.LISTENING or request_id != self._request_id:
            return
        self._chunks += 1
        if not self._heard_audio:
            self._heard_audio = True
            self._log.log(request_id, "first_audio", duration_ms=self._elapsed_ms(self._pressed_at))
            self._ui.show(UiUpdate(request_id, State.LISTENING, "listening", self._banner))
        self._provider.send(request_id, chunk)

    def _cancel(self, reason: str, notice: str | None = None) -> None:
        request_id = self._request_id
        if request_id is None:
            return
        self._session_on = False
        if self._state is State.LISTENING:
            self._stop_audio(request_id)
        if self._state in CAPTURING:
            self._abort_provider(request_id)
        else:
            self._token.cancel()
            self._records.finish(result="stopped")
            self._stopped_notice = stopped_message(self._token, self._step)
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
        self._session_on = False
        self._to_idle()
        self._ui.show(UiUpdate(request_id, State.IDLE, "notice", notice))

    def _to_idle(self) -> None:
        request_id = self._request_id
        self._state = State.IDLE
        self._request_id = None
        if request_id is not None:
            self._ui.show(UiUpdate(request_id, State.IDLE, "state"))
