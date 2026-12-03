"""The one thread that routes commands and runs their actions, one at a time."""

import queue
import threading
from collections.abc import Callable

JOIN_TIMEOUT_S = 2.0


class ActionThread(threading.Thread):
    def __init__(self, *, on_error: Callable[[], None] | None = None) -> None:
        super().__init__(daemon=True, name="sayso-actions")
        self._jobs: queue.Queue[Callable[[], None] | None] = queue.Queue()
        self._stopped = threading.Event()
        self._on_error = on_error

    def submit(self, job: Callable[[], None]) -> None:
        if not self._stopped.is_set():
            self._jobs.put(job)

    def stop(self) -> None:
        self._stopped.set()
        self._jobs.put(None)
        if self.is_alive() and threading.current_thread() is not self:
            self.join(timeout=JOIN_TIMEOUT_S)

    def run(self) -> None:
        while True:
            job = self._jobs.get()
            if job is None or self._stopped.is_set():
                return
            try:
                job()
            except Exception:  # noqa: BLE001 - one bad job must not end the thread
                if self._on_error is not None:
                    self._on_error()
