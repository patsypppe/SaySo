"""The worker thread: turns queued key events into controller calls and ticks it.

Hotkey callbacks only call submit(), which queues. Everything else happens here,
off the main thread.
"""

import queue
import threading

from sayso.controller import Controller
from sayso.voice.hotkey import HotkeyTranslator, KeyEvent

TICK_S = 0.05
JOIN_TIMEOUT_S = 2.0


class Runner(threading.Thread):
    def __init__(
        self, controller: Controller, translator: HotkeyTranslator, *, tick_s: float = TICK_S
    ) -> None:
        super().__init__(daemon=True, name="sayso-runner")
        self._controller = controller
        self._translator = translator
        self._tick_s = tick_s
        self._events: queue.Queue[KeyEvent | None] = queue.Queue()
        self._stopped = threading.Event()

    def submit(self, event: KeyEvent) -> None:
        if not self._stopped.is_set():
            self._events.put(event)

    def stop(self) -> None:
        self._stopped.set()
        self._events.put(None)
        if self.is_alive() and threading.current_thread() is not self:
            self.join(timeout=JOIN_TIMEOUT_S)

    def run(self) -> None:
        while not self._stopped.is_set():
            try:
                event = self._events.get(timeout=self._tick_s)
            except queue.Empty:
                event = None
            if self._stopped.is_set():
                return
            try:
                self._step(event)
            except Exception:  # noqa: BLE001 - one bad event must not end the app
                self._controller.on_internal_error()

    def _step(self, event: KeyEvent | None) -> None:
        if event is not None:
            signal = self._translator.feed(event)
            if signal is not None:
                self._controller.on_signal(signal)
        self._controller.tick()
