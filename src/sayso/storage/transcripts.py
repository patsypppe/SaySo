"""Opt-in test transcripts: what SaySo heard, one line per press. Never audio."""

import json
from collections.abc import Callable
from pathlib import Path


def default_transcripts_path() -> Path:
    return Path.home() / "Library" / "Application Support" / "SaySo" / "test_transcripts.jsonl"


class TranscriptStore:
    def __init__(self, path: Path, enabled: Callable[[], bool]) -> None:
        self._path = path
        self._enabled = enabled

    def add(self, heard: str) -> None:
        """Does nothing unless the setting is on. Never raises."""
        if not self._enabled():
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as file:
                file.write(json.dumps({"heard": heard}) + "\n")
        except OSError:
            return

    def delete(self) -> None:
        self._path.unlink(missing_ok=True)

    def describe(self) -> str:
        return (
            f"When on, SaySo saves the text it heard, one line per press, to {self._path}. "
            "Audio is never saved. Nothing is sent anywhere. You can delete the file at any time."
        )
