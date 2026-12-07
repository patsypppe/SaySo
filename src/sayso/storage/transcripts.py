"""Opt-in test records: what SaySo heard and did, one line per press. Never audio."""

import json
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Protocol


def default_transcripts_path() -> Path:
    return Path.home() / "Library" / "Application Support" / "SaySo" / "test_transcripts.jsonl"


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class TranscriptStore:
    def __init__(
        self, path: Path, enabled: Callable[[], bool], *, now: Callable[[], str] = _now
    ) -> None:
        self._path = path
        self._enabled = enabled
        self._stamp = now

    def add(self, record: str | Mapping[str, object]) -> None:
        """Does nothing unless the setting is on. Never raises."""
        if not self._enabled():
            return
        if isinstance(record, str):
            line: dict[str, object] = {"heard": record}
        else:  # `heard` stays first, so `sayso score` reads old and new files alike
            line = {"v": 2, "heard": record.get("heard", ""), "at": self._stamp(), **record}
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as file:
                file.write(json.dumps(line) + "\n")
        except OSError:
            return

    def delete(self) -> None:
        self._path.unlink(missing_ok=True)

    def describe(self) -> str:
        return (
            f"When on, SaySo saves the text it heard and the names of the steps it took, one line "
            f"per press, to {self._path}. Audio is never saved. Nothing is sent anywhere. "
            "You can delete the file at any time."
        )


class TranscriptSink(Protocol):
    def add(self, record: Mapping[str, object]) -> None: ...


class TranscriptRecorder:
    """Holds one press's record until what happened to it is known.

    Called under the controller's lock. Every record is written exactly once.
    """

    def __init__(self, sink: TranscriptSink | None) -> None:
        self._sink = sink
        self._pending: dict[str, object] | None = None

    def start(self, **fields: object) -> None:
        self.finish(result="stopped")
        self._pending = dict(fields)

    def finish(self, **fields: object) -> None:
        pending, self._pending = self._pending, None
        if pending is not None and self._sink is not None:
            self._sink.add({**pending, **fields})
