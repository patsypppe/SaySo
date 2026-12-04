"""A speech provider that replays saved, timestamped events."""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from sayso.clock import Clock
from sayso.voice.heard import Heard
from sayso.voice.stt_base import InterimCallback, SpeechError, SpeechTimeout

EVENT_TYPES = ("interim", "final")
MAX_TIME_S = 1_000_000


@dataclass(frozen=True)
class SpeechEvent:
    t: float
    type: Literal["interim", "final"]
    text: str


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("a key appears twice")
    return result


def _parse_event(line: bytes, earliest: float) -> SpeechEvent:
    raw = json.loads(line.decode("utf-8"), object_pairs_hook=_unique_keys)
    if not isinstance(raw, dict) or set(raw) != {"t", "type", "text"}:
        raise ValueError("expected exactly t, type and text")
    t, kind, text = raw["t"], raw["type"], raw["text"]
    # The range comparison is False for NaN and safe for very large integers.
    if type(t) not in (int, float) or not earliest <= t <= MAX_TIME_S:
        raise ValueError("t must be a number that does not go backwards")
    if kind not in EVENT_TYPES:
        raise ValueError("type must be interim or final")
    if not isinstance(text, str):
        raise ValueError("text must be text")  # noqa: TRY004
    text.encode("utf-8")  # rejects lone surrogates
    return SpeechEvent(float(t), kind, text)


def load_events(path: Path) -> tuple[SpeechEvent, ...]:
    """Read one JSON event per line. Errors name the line, never its content."""
    data = path.read_bytes().removeprefix(b"\xef\xbb\xbf")
    events: list[SpeechEvent] = []
    # Split bytes on newlines only: str.splitlines() would also split on
    # characters such as U+2028 that are allowed inside a transcript.
    for number, line in enumerate(data.split(b"\n"), start=1):
        if not line.strip():
            continue
        earliest = events[-1].t if events else 0
        try:
            events.append(_parse_event(line, earliest))
        except (ValueError, RecursionError):
            raise ValueError(f"bad speech event on line {number}") from None
    return tuple(events)


class FakeSpeechProvider:
    """Event times are counted from the call to finish()."""

    def __init__(
        self,
        events: Sequence[SpeechEvent],
        clock: Clock,
        on_interim: InterimCallback | None = None,
    ) -> None:
        self.on_interim = on_interim
        self._events = tuple(events)
        self._clock = clock
        self._request_id: str | None = None
        self._generation = 0
        self._chunks: tuple[bytes, ...] = ()

    @property
    def chunks(self) -> tuple[bytes, ...]:
        return self._chunks

    def start(self, request_id: str) -> None:
        self._generation += 1
        self._request_id = request_id
        self._chunks = ()

    def send(self, request_id: str, chunk: bytes) -> None:
        self._require_active(request_id)
        if not isinstance(chunk, (bytes, bytearray, memoryview)):
            raise TypeError("audio must be bytes")
        self._chunks = (*self._chunks, bytes(chunk))

    def abort(self) -> None:
        self._generation += 1
        self._request_id = None

    def finish(self, request_id: str) -> Heard:
        self._require_active(request_id)
        generation = self._generation
        began = self._clock.monotonic()
        for event in self._events:
            wait = began + event.t - self._clock.monotonic()
            self._clock.sleep(max(0.0, wait))
            self._require_same_request(generation)
            if event.type == "final":
                self._request_id = None
                return Heard(event.text)
            if self.on_interim is not None:
                self.on_interim(request_id, event.text)
                self._require_same_request(generation)
        self._request_id = None
        raise SpeechTimeout("no final transcript")

    def _require_active(self, request_id: str) -> None:
        if self._request_id != request_id:
            raise SpeechError("no active request")

    def _require_same_request(self, generation: int) -> None:
        if generation != self._generation:
            raise SpeechError("the request was cancelled")
