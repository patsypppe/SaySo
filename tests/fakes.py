"""Fake backends. Tests never touch the real Mac."""

import json
from collections.abc import Callable

from sayso.controller import UiUpdate
from sayso.evals.pretend_mac import PretendMac
from sayso.voice.heard import Heard
from sayso.voice.stt_base import SpeechError


class FakeClock:
    """sleep() moves time forward at once."""

    def __init__(self, start: float = 0.0) -> None:
        self._now = start

    def monotonic(self) -> float:
        return self._now

    def sleep(self, seconds: float) -> None:
        if not seconds >= 0:  # also rejects NaN
            raise ValueError("cannot sleep for a negative time")
        self._now += seconds


# The pretend Mac lives with the scoring code, which uses it too.
FakeBackend = PretendMac


class RecordingProvider:
    """A speech provider that records calls. finish() returns `text` or raises `error`.

    `text` may be a Heard, to give the clues Apple would."""

    def __init__(
        self,
        text: str | Heard = "",
        *,
        error: Exception | None = None,
        start_error: Exception | None = None,
    ) -> None:
        self.on_interim: Callable[[str, str], None] | None = None
        self.text = text
        self.error = error
        self.start_error = start_error
        self.started: list[str] = []
        self.sent: list[object] = []
        self.aborted: list[str | None] = []
        self.finished = 0
        self._current: str | None = None

    def start(self, request_id: str) -> None:
        if self.start_error is not None:
            raise self.start_error
        self._current = request_id
        self.started.append(request_id)

    def send(self, request_id: str, chunk: object) -> None:
        if request_id == self._current:
            self.sent.append(chunk)

    def finish(self, request_id: str) -> Heard:
        self.finished += 1
        if request_id != self._current:
            raise SpeechError("no recording to finish")
        self._current = None
        if self.error is not None:
            raise self.error
        return self.text if isinstance(self.text, Heard) else Heard(self.text)

    def abort(self) -> None:
        self.aborted.append(self._current)
        self._current = None


class FakeAudioSource:
    def __init__(self, *, start_error: Exception | None = None, peak: float = 0.5) -> None:
        self.start_error = start_error
        self.peak = peak
        self.starts = 0
        self.stops = 0
        self.open = False
        self.chunk_callbacks: list[Callable[[object], None]] = []
        self._on_chunk: Callable[[object], None] | None = None
        self._on_failure: Callable[[], None] | None = None

    def start(
        self,
        on_chunk: Callable[[object], None],
        on_failure: Callable[[], None],
        on_samples: Callable[[object, float], None] | None = None,
    ) -> None:
        if self.start_error is not None:
            raise self.start_error
        self.starts += 1
        self.open = True
        self._on_chunk = on_chunk
        self.chunk_callbacks.append(on_chunk)
        self._on_failure = on_failure
        self.on_samples = on_samples

    def stop(self) -> None:
        if self.open:
            self.stops += 1
        self.open = False

    def peak_level(self) -> float:
        return self.peak

    def fail(self) -> None:
        """Pretend the microphone stopped working (it is closed from then on)."""
        assert self._on_failure is not None
        self.open = False
        self._on_failure()

    def emit(self, chunk: object = b"\x00") -> None:
        """Pretend the microphone produced a chunk (works even after stop)."""
        assert self._on_chunk is not None
        self._on_chunk(chunk)


class FakeUi:
    def __init__(self) -> None:
        self.updates: list[UiUpdate] = []

    def show(self, update: UiUpdate) -> None:
        self.updates.append(update)

    def kinds(self) -> list[str]:
        return [update.kind for update in self.updates]


class QueuedBackground:
    """Holds jobs until the test runs them, like a worker thread that is not scheduled yet."""

    def __init__(self) -> None:
        self.pending: list[Callable[[], None]] = []

    def submit(self, job: Callable[[], None]) -> None:
        self.pending.append(job)

    def run_pending(self) -> None:
        jobs, self.pending = self.pending, []
        for job in jobs:
            job()


def call(tool: str, **arguments: object) -> dict[str, object]:
    return {
        "id": f"call-{tool}",
        "type": "function",
        "function": {"name": tool, "arguments": json.dumps(arguments)},
    }


def reply(*calls: dict[str, object]) -> dict[str, object]:
    return {"role": "assistant", "content": None, "tool_calls": list(calls)}


def say(text: str) -> dict[str, object]:
    return {"role": "assistant", "content": text}


class ScriptedModel:
    """Returns the given replies in order."""

    def __init__(self, *replies: dict[str, object]) -> None:
        self._replies = list(replies)
        self.requests: list[list[dict[str, object]]] = []
        self.tools: list[list[dict[str, object]]] = []  # the tools offered with each request
        self.error: Exception | None = None
        self.finish_reason: str | None = None
        self.hook: Callable[[], None] = lambda: None

    def chat(
        self, messages: list[dict[str, object]], tools: list[dict[str, object]]
    ) -> tuple[dict[str, object], str]:
        self.requests.append(list(messages))
        self.tools.append(list(tools))
        self.hook()
        if self.error is not None:
            raise self.error
        message = self._replies.pop(0) if self._replies else say("")
        usual = "tool_calls" if message.get("tool_calls") else "stop"
        return message, self.finish_reason or usual
