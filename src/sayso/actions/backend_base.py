"""The interface between SaySo and the computer it controls."""

from typing import Protocol

from sayso.models import Action, ActionResult, AppInfo


class ActionBackend(Protocol):
    def front_app(self) -> AppInfo | None: ...

    def perform(self, action: Action) -> ActionResult: ...
