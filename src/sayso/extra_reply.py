"""The answer to a request handled before the router."""

from dataclasses import dataclass
from typing import Literal

from sayso.models import Action


@dataclass(frozen=True)
class ExtraReply:
    kind: Literal["result", "notice"]
    text: str
    route: str  # a code for the log and the history
    actions: tuple[Action, ...] = ()  # run the usual way, with every check
