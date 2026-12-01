"""The interface every speech-to-text provider implements."""

from collections.abc import Callable
from typing import Protocol

InterimCallback = Callable[[str, str], None]  # (request_id, text)


class SpeechError(Exception):
    """Speech could not be turned into a final transcript."""


class SpeechTimeout(SpeechError):
    """No final transcript arrived in time."""


class SpeechProvider(Protocol):
    on_interim: InterimCallback | None

    def start(self, request_id: str) -> None: ...

    def send(self, chunk: bytes) -> None: ...

    def finish(self) -> str: ...

    def abort(self) -> None: ...
