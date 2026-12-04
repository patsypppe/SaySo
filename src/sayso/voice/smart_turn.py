"""Smart Turn v3.2 on this Mac: does the sentence sound finished?

The model file is fixed by its size and SHA-256. Audio stays in memory. Anything
that goes wrong only means there are no verdicts, so the word rules decide alone
and nothing runs sooner than the owner's pause. onnxruntime is imported on first
use, so this module imports anywhere.
"""

import hashlib
import math
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from sayso.storage.eventlog import EventLog
from sayso.voice.turn_audio import SampleRing
from sayso.voice.turn_base import Samples, VerdictCallback
from sayso.voice.turn_features import N_SAMPLES, log_mel, resample_to_16k

MODEL_FILE = "smart-turn-v3.2-cpu.onnx"
MODEL_SHA256 = "2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f"
MODEL_BYTES = 8_679_182
INTRA_OP_THREADS = 2
SLOW_MS, MAX_SLOW = 300, 3
MS_PER_SECOND = 1000


def default_model_path() -> Path:
    return Path(__file__).parent / "models" / MODEL_FILE


def check_model_file(path: Path) -> str | None:
    """None if this is the expected file, otherwise "missing" or "hash"."""
    try:
        if path.stat().st_size != MODEL_BYTES:
            return "hash"
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return "missing"
    return None if digest == MODEL_SHA256 else "hash"


def onnx_session(path: Path) -> Any:
    import onnxruntime  # needs macOS 14; imported late so everything else still starts

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = INTRA_OP_THREADS
    options.inter_op_num_threads = 1
    # Waiting threads would otherwise spin and use the processor between sentences.
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return onnxruntime.InferenceSession(
        str(path), sess_options=options, providers=["CPUExecutionProvider"]
    )


def _probability(session: Any, samples: Samples, rate: float) -> float:
    features = log_mel(resample_to_16k(samples, rate))
    value = float(session.run(["logits"], {"input_features": features})[0][0][0])
    if not math.isfinite(value):
        raise ValueError("the model gave no number")
    return value


class SmartTurnJudge:
    """Implements TurnJudge with one worker thread and room for one waiting question."""

    def __init__(
        self,
        path: Path,
        log: EventLog,
        *,
        session_factory: Callable[[Path], Any] = onnx_session,
    ) -> None:
        self._path = path
        self._log = log
        self._factory = session_factory
        self._session: Any = None
        self._ring = SampleRing()
        self._request_id: str | None = None
        self._changed = threading.Condition()
        self._job: tuple[str, int, VerdictCallback] | None = None
        self._busy = False
        self._slow = 0

    @property
    def ready(self) -> bool:
        return self._session is not None

    def load(self) -> None:
        """Check the file, build the session and warm it up. Call on a background thread."""
        if problem := check_model_file(self._path):
            self._log.log(None, "turn_unavailable", reason=problem)
            return
        try:
            session = self._factory(self._path)
            _probability(session, np.zeros(N_SAMPLES, dtype=np.float32), 16_000)
        except ImportError:
            self._log.log(None, "turn_unavailable", reason="import")
            return
        except Exception:  # noqa: BLE001 - a thread boundary: SaySo works without the model
            self._log.log(None, "turn_failed")
            return
        threading.Thread(target=self._work, daemon=True, name="sayso-turn").start()
        self._session = session
        self._log.log(None, "turn_ready")

    def begin(self, request_id: str) -> None:
        self._request_id = request_id
        self._ring.reset()

    def add(self, request_id: str, samples: Samples, rate: float) -> None:
        """Runs on the audio thread: it only copies."""
        if request_id == self._request_id:
            self._ring.add(samples, rate)

    def ask(self, request_id: str, version: int, on_verdict: VerdictCallback) -> None:
        """Never blocks: the newest question replaces one that is still waiting."""
        if not self.ready:
            return
        with self._changed:
            self._job = (request_id, version, on_verdict)
            self._changed.notify_all()

    def idle(self, timeout: float) -> bool:
        """Wait until no question is waiting or being answered."""
        with self._changed:
            return self._changed.wait_for(lambda: self._job is None and not self._busy, timeout)

    def _work(self) -> None:
        while True:
            with self._changed:
                self._changed.wait_for(lambda: self._job is not None)
                job, self._job, self._busy = self._job, None, True
            try:
                if job is not None:
                    self._answer(*job)
            finally:
                with self._changed:
                    self._busy = False
                    self._changed.notify_all()

    def _answer(self, request_id: str, version: int, on_verdict: VerdictCallback) -> None:
        # No lock is held here: on_verdict takes the controller's lock.
        session = self._session
        if session is None or request_id != self._request_id:
            return
        heard = self._ring.snapshot()
        if heard is None:
            return
        started = time.perf_counter()
        try:
            probability = _probability(session, *heard)
        except Exception:  # noqa: BLE001 - a thread boundary: SaySo works without the model
            self._session = None
            self._log.log(None, "turn_failed")
            return
        self._note_time((time.perf_counter() - started) * MS_PER_SECOND)
        on_verdict(request_id, version, probability)

    def _note_time(self, milliseconds: float) -> None:
        self._slow = self._slow + 1 if milliseconds > SLOW_MS else 0
        if self._slow >= MAX_SLOW:
            self._session = None
            self._log.log(None, "turn_disabled", reason="slow")
