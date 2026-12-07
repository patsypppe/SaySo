"""The interface every speech-to-text provider implements."""

from collections.abc import Callable
from typing import Protocol

from sayso.voice.audio_base import AudioChunk
from sayso.voice.heard import Heard

InterimCallback = Callable[[str, str], None]  # (request_id, text)


class SpeechError(Exception):
    """Speech could not be turned into a final transcript."""


class SpeechTimeout(SpeechError):
    """No final transcript arrived in time."""


class SpeechProvider(Protocol):
    on_interim: InterimCallback | None

    def start(self, request_id: str) -> None: ...

    def send(self, request_id: str, chunk: AudioChunk) -> None:
        """Add audio to that recording. Never feeds a different one."""
        ...

    def finish(self, request_id: str) -> Heard:
        """End that recording and wait for what was heard. Raises SpeechError if it is gone."""
        ...

    def abort(self) -> None: ...
