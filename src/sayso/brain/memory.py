"""What the last few commands were, so the next one can say "send it".

Held in memory only, never written to disk or the log. The words go to the model
with the next request that needs it.
"""

import json
from dataclasses import dataclass

from sayso.clock import Clock

KEEP = 5
KEEP_S = 120.0
MAX_WORDS_CHARS = 200

HEADING = """
Earlier requests, oldest first. Use them only to work out what the new request refers to,
such as "it" or "that"; never carry them out again. Only if the last one ends with a
question you asked, the new words may be the answer: then do what is left of it.
After text was typed, "send it" means press return in that same app; if another app is in
front now, do not press return."""


@dataclass(frozen=True)
class Turn:
    said: str
    app: str
    did: tuple[str, ...]
    ok: bool
    at: float
    asked: str = ""  # the question SaySo asked back, if it asked one


class Memory:
    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._turns: tuple[Turn, ...] = ()

    def add(
        self, said: str, app: str, did: tuple[str, ...], ok: bool, asked: str = ""
    ) -> None:
        now = self._clock.monotonic()
        turn = Turn(said[:MAX_WORDS_CHARS], app, did, ok, now, asked[:MAX_WORDS_CHARS])
        self._turns = (*self._recent(), turn)[-KEEP:]

    def summary(self) -> str:
        """Text to add to the model's instructions; empty when there is nothing recent."""
        lines = [
            f"- in {turn.app}: {json.dumps(turn.said)} -> {', '.join(turn.did) or 'nothing'}"
            f" ({'done' if turn.ok else 'failed'})"
            + (f"; SaySo asked: {json.dumps(turn.asked)}" if turn.asked else "")
            for turn in self._recent()
        ]
        return "\n".join([HEADING, *lines]) if lines else ""

    def _recent(self) -> tuple[Turn, ...]:
        oldest = self._clock.monotonic() - KEEP_S
        self._turns = tuple(turn for turn in self._turns if turn.at >= oldest)
        return self._turns
