"""The last few seconds of what the microphone heard, for Smart Turn. Never saved."""

import threading

import numpy as np

from sayso.voice.turn_base import Samples

RING_SECONDS = 8.0


class SampleRing:
    """add() runs on the audio thread and only copies into a ready-made array."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._data: Samples | None = None
        self._rate = 0.0
        self._next = 0
        self._filled = 0

    def reset(self) -> None:
        with self._lock:
            self._next = self._filled = 0

    def add(self, samples: Samples, rate: float) -> None:
        with self._lock:
            if self._data is None or rate != self._rate:  # a new microphone format
                self._data = np.zeros(max(1, int(RING_SECONDS * rate)), dtype=np.float32)
                self._rate, self._next, self._filled = rate, 0, 0
            size = len(self._data)
            samples = samples[-size:]
            head = min(len(samples), size - self._next)
            self._data[self._next : self._next + head] = samples[:head]
            self._data[: len(samples) - head] = samples[head:]
            self._next = (self._next + len(samples)) % size
            self._filled = min(size, self._filled + len(samples))

    def snapshot(self) -> tuple[Samples, float] | None:
        """A copy, oldest first."""
        with self._lock:
            if self._data is None or not self._filled:
                return None
            ordered = np.roll(self._data, -self._next)
            return ordered[len(ordered) - self._filled :].copy(), self._rate
