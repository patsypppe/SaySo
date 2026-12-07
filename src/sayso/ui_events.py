"""What SaySo shows: its states, screen updates and fixed notices."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal, Protocol

NOTICE_NO_MICROPHONE = "No microphone available. Check the Microphone permission."
NOTICE_SPEECH_UNAVAILABLE = "Speech recognition is not available right now."
NOTICE_MICROPHONE_LOST = "The microphone stopped. Nothing was done."
NOTICE_INTERNAL_ERROR = "Something went wrong. Nothing was done."
NOTICE_HEARD_NOTHING = "Heard nothing. Nothing was done."
NOTICE_STOPPED_LISTENING = "Stopped listening."
NOTICE_SAY_AGAIN = "Didn't catch that. Please say it again."


class State(StrEnum):
    IDLE = "idle"
    LISTENING = "listening"
    FINALIZING = "finalizing"
    ROUTING = "routing"
    THINKING = "thinking"  # waiting for the model
    EXECUTING = "executing"


CAPTURING = (State.LISTENING, State.FINALIZING)


@dataclass(frozen=True)
class UiUpdate:
    request_id: str
    state: State
    kind: Literal["state", "listening", "interim", "heard", "result", "notice"]
    text: str = ""


class UiSink(Protocol):
    def show(self, update: UiUpdate) -> None:
        """Must not block. The Mac UI hops to the main thread."""
        ...
