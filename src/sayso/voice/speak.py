"""What SaySo may say aloud (pure: no macOS imports).

Only its own short sentences. Never the owner's words, text typed, text read from the screen,
or anything the model wrote beyond "Done."
"""

import re
from typing import Protocol

from sayso.command import CommandOutcome

MAX_SPEAK_S = 6.0  # listening starts again after this, however long the voice runs
QUIET_GAP_S = 0.25  # after the voice stops, so the tail is not heard as speech
MAX_CHARS = 120
ASKED = "Choose one on screen."
REFUSED = "I can't do that."
FAILED = "That didn't work."
DONE = "Done."
_NOTES = re.compile(r"\s*\([^)]*\)")  # "(heard "x")" and "(1,234 tokens)"


class Speaker(Protocol):
    def say(self, text: str) -> None: ...
    def speaking(self) -> bool: ...
    def stop(self) -> None: ...


class NoSpeaker:
    """Used when speaking is not wanted or not available."""

    def say(self, text: str) -> None:
        return

    def speaking(self) -> bool:
        return False

    def stop(self) -> None:
        return


def _fixed(text: str) -> str:
    """A fixed command's result without its notes."""
    clean = " ".join(_NOTES.sub("", text).split())
    return clean[:MAX_CHARS].rstrip()


def spoken_text(outcome: CommandOutcome | None, *, secure: bool) -> str | None:
    if outcome is None or secure:
        return None
    trace = outcome.trace
    if trace.result == "asked":
        return ASKED
    if trace.result == "refused":
        return REFUSED
    if outcome.kind == "notice":
        return FAILED
    if trace.route.startswith("matched"):
        if outcome.text.startswith("Opened a draft"):
            return "Opened a draft. Not sent."  # never the address
        return _fixed(outcome.text) or None
    return DONE if trace.did else None
