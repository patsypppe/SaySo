"""The cancel token shared by every action, and the two helpers that honour it."""

import threading
from collections.abc import Callable


class _Cancelled(Exception):
    pass


class CancelToken:
    """One per command. cancel() and begin() share a lock, so `acted` is exact."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cancelled = False
        self._acted = False

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True

    @property
    def cancelled(self) -> bool:
        with self._lock:
            return self._cancelled

    @property
    def acted(self) -> bool:
        """Something that changes the Mac was started before any cancel."""
        with self._lock:
            return self._acted

    def begin(self) -> bool:
        """Claim the right to change something now. False once cancelled."""
        with self._lock:
            if self._cancelled:
                return False
            self._acted = True
            return True


def _check(token: CancelToken) -> None:
    if token.cancelled:
        raise _Cancelled


def _change(token: CancelToken, call: Callable[[], None]) -> None:
    if not token.begin():
        raise _Cancelled
    call()
