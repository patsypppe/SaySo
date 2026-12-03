"""Fake backends. Tests never touch the real Mac."""

from collections.abc import Callable, Sequence

from sayso.controller import UiUpdate
from sayso.models import Action, ActionResult, AppInfo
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


class FakeBackend:
    """Records actions. Returns the queued results, then "verified"."""

    def __init__(
        self,
        front: AppInfo | None = None,
        results: Sequence[ActionResult] = (),
    ) -> None:
        self._front = front
        self._results = tuple(results)
        self._performed: tuple[Action, ...] = ()

    @property
    def performed(self) -> tuple[Action, ...]:
        return self._performed

    def front_app(self) -> AppInfo | None:
        return self._front

    def perform(self, action: Action) -> ActionResult:
        index = len(self._performed)
        self._performed = (*self._performed, action)
        if index < len(self._results):
            return self._results[index]
        return ActionResult("verified")


class RecordingProvider:
    """A speech provider that records calls. finish() returns `text` or raises `error`."""

    def __init__(
        self,
        text: str = "",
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

    def finish(self, request_id: str) -> str:
        self.finished += 1
        if request_id != self._current:
            raise SpeechError("no recording to finish")
        self._current = None
        if self.error is not None:
            raise self.error
        return self.text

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
        self, on_chunk: Callable[[object], None], on_failure: Callable[[], None]
    ) -> None:
        if self.start_error is not None:
            raise self.start_error
        self.starts += 1
        self.open = True
        self._on_chunk = on_chunk
        self.chunk_callbacks.append(on_chunk)
        self._on_failure = on_failure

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
