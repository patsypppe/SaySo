"""Fake backends. Tests never touch the real Mac."""

import json
from collections.abc import Callable, Mapping, Sequence

from sayso.actions.keys import Shortcut
from sayso.controller import UiUpdate
from sayso.models import AppInfo, FocusedField, Screen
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
    """A pretend Mac. Records every call that would change something.

    activate() brings the app forward after `polls_to_front` front_app() calls,
    unless activate_works is False; then only force_front() does, if force_works.
    front_sequence values are returned first, one per front_app() call.
    """

    def __init__(
        self,
        front: AppInfo | None = None,
        *,
        running: Sequence[AppInfo] = (),
        default_browser: AppInfo | None = None,
        control: bool = True,
        secure: bool = False,
        field: FocusedField | None = None,
        insert_ok: bool = True,
        activate_works: bool = True,
        force_works: bool = True,
        polls_to_front: int = 0,
        quits: bool = True,
        front_sequence: Sequence[AppInfo | None] = (),
        errors: Mapping[str, Exception] | None = None,
        menus: Sequence[tuple[str, ...]] = (),
        screen: Screen | None = None,
    ) -> None:
        self.front = front
        self._menus = list(menus)
        self._screen = screen or Screen("", ())
        self._running = {app.bundle_id: app for app in running}
        self._default_browser = default_browser
        self._control = control
        self._secure = secure
        self._field = field
        self._insert_ok = insert_ok
        self._activate_works = activate_works
        self._force_works = force_works
        self._polls_to_front = polls_to_front
        self._quits = quits
        self._front_sequence = list(front_sequence)
        self._errors = dict(errors or {})
        self._pending: tuple[int, AppInfo] | None = None
        self.calls: list[tuple[str, object]] = []

    def changes(self) -> list[str]:
        return [name for name, _ in self.calls]

    def calls_to(self, name: str) -> list[object]:
        return [value for called, value in self.calls if called == name]

    def _call(self, name: str, value: object) -> None:
        self.calls.append((name, value))
        if name in self._errors:
            raise self._errors[name]

    def front_app(self) -> AppInfo | None:
        if self._front_sequence:
            return self._front_sequence.pop(0)
        if self._pending is not None:
            left, app = self._pending
            if left <= 0:
                self.front, self._pending = app, None
            else:
                self._pending = (left - 1, app)
        return self.front

    def running_apps(self) -> tuple[AppInfo, ...]:
        return tuple(self._running.values())

    def is_running(self, bundle_id: str) -> bool:
        return bundle_id in self._running

    def default_browser(self) -> AppInfo | None:
        return self._default_browser

    def can_control(self) -> bool:
        return self._control

    def activate(self, app: AppInfo) -> None:
        self._call("activate", app)
        self._running[app.bundle_id] = app
        if self._activate_works:
            self._pending = (self._polls_to_front, app)

    def force_front(self, app: AppInfo) -> None:
        self._call("force_front", app)
        if self._force_works:
            self.front = app

    def quit(self, app: AppInfo) -> None:
        self._call("quit", app)
        if self._quits:
            self._running.pop(app.bundle_id, None)

    def open_url(self, url: str) -> None:
        self._call("open_url", url)

    def press(self, shortcut: Shortcut) -> None:
        self._call("press", shortcut)

    def scroll(self, pixels: int) -> None:
        self._call("scroll", pixels)

    def secure_input(self) -> bool:
        return self._secure

    def focused_field(self, app: AppInfo) -> FocusedField | None:
        return self._field

    def insert_text(self, field: FocusedField, text: str) -> bool:
        self._call("insert_text", text)
        return self._insert_ok

    def menu_items(self, app: AppInfo) -> list[tuple[str, ...]]:
        return list(self._menus)

    def choose_menu(self, app: AppInfo, path: tuple[str, ...]) -> None:
        self._call("choose_menu", path)

    def read_screen(self, app: AppInfo) -> Screen:
        return self._screen

    def press_element(self, handle: object) -> None:
        self._call("press_element", handle)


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
        self.error: Exception | None = None
        self.finish_reason: str | None = None
        self.hook: Callable[[], None] = lambda: None

    def chat(
        self, messages: list[dict[str, object]], tools: list[dict[str, object]]
    ) -> tuple[dict[str, object], str]:
        self.requests.append(list(messages))
        self.hook()
        if self.error is not None:
            raise self.error
        message = self._replies.pop(0) if self._replies else say("")
        usual = "tool_calls" if message.get("tool_calls") else "stop"
        return message, self.finish_reason or usual
