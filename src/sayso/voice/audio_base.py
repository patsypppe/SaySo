"""The interface for microphone capture."""

from collections.abc import Callable
from typing import Any, Protocol

# Fake sources send bytes. The Mac source sends native audio buffers that only
# the Apple speech provider understands.
type AudioChunk = Any


class AudioError(Exception):
    """The microphone could not be opened or stopped working."""


class AudioSource(Protocol):
    def start(
        self,
        on_chunk: Callable[[AudioChunk], None],
        on_failure: Callable[[], None],
        on_samples: Callable[[Any, float], None] | None = None,
    ) -> None:
        """Open the microphone. Raises AudioError.

        on_samples gets a copy of each buffer's first channel (float32) and its rate.

        on_chunk and on_failure may run on any thread. on_failure is called if the
        microphone stops working while open (unplugged, device change).
        """
        ...

    def stop(self) -> None:
        """Close the microphone. Safe to call twice. Never raises."""
        ...

    def peak_level(self) -> float:
        """Loudest sample since start, from 0.0 to 1.0."""
        ...
