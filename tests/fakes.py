"""Fake backends. Tests never touch the real Mac."""

from collections.abc import Sequence

from sayso.models import Action, ActionResult, AppInfo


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
    """Records actions. Returns the queued results, then "verified"."""

    def __init__(
        self,
        front: AppInfo | None = None,
        results: Sequence[ActionResult] = (),
    ) -> None:
        self._front = front
        self._results = tuple(results)
        self._performed: tuple[Action, ...] = ()

    @property
    def performed(self) -> tuple[Action, ...]:
        return self._performed

    def front_app(self) -> AppInfo | None:
        return self._front

    def perform(self, action: Action) -> ActionResult:
        index = len(self._performed)
        self._performed = (*self._performed, action)
        if index < len(self._results):
            return self._results[index]
        return ActionResult("verified")
