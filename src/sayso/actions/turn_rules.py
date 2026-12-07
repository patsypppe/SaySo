"""What the owner's words allow in one command, decided by code (pure).

Every rule here only takes something away: it never lets the assistant do more.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class TurnRules:
    dictated: str | None = None  # type_text must type exactly this (plain-equal)
    may_send: bool = True  # Return after typing is allowed
    hold_send: bool = False  # a typed word was heard unclearly, so nothing is sent

    def refusal_to_send(self) -> str | None:
        if self.hold_send:
            return "Typed, not sent: some words may be wrong. Check it and say “send it”."
        if not self.may_send:
            return "Typed, not sent. Say “send it” to send."
        return None
