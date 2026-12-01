"""Fake backends. Tests never touch the real Mac."""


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
