"""The judge of whether a sentence sounds finished. Smart Turn on the Mac, fakes in tests."""

from collections.abc import Callable
from typing import Any, Protocol

type Samples = Any  # a 1-D float32 numpy array
VerdictCallback = Callable[[str, int, float], None]  # request_id, version, p(finished)


class TurnJudge(Protocol):
    def begin(self, request_id: str) -> None: ...

    def add(self, request_id: str, samples: Samples, rate: float) -> None:
        """Audio for that request. Runs on the audio thread: it only copies."""
        ...

    def ask(self, request_id: str, version: int, on_verdict: VerdictCallback) -> None:
        """Never blocks. The verdict, if any, arrives later on another thread."""
        ...


class NoJudge:
    """No verdicts: the word rules alone, which can only wait longer."""

    def begin(self, request_id: str) -> None:
        return

    def add(self, request_id: str, samples: Samples, rate: float) -> None:
        return

    def ask(self, request_id: str, version: int, on_verdict: VerdictCallback) -> None:
        return
