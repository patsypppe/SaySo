"""The interface for microphone capture."""

from collections.abc import Callable
from typing import Any, Protocol

# Fake sources send bytes. The Mac source sends native audio buffers that only
# the Apple speech provider understands.
type AudioChunk = Any


class AudioError(Exception):
    """The microphone could not be opened or stopped working."""


class AudioSource(Protocol):
    def start(self, on_chunk: Callable[[AudioChunk], None]) -> None:
        """Open the microphone. Raises AudioError. on_chunk may run on any thread."""
        ...

    def stop(self) -> None:
        """Close the microphone. Safe to call twice. Never raises."""
        ...

    def peak_level(self) -> float:
        """Loudest sample since start, from 0.0 to 1.0."""
        ...
