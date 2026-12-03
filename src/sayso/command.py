"""One command after release: route the transcript, run it, word the outcome.

Runs on the action thread and holds no locks.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from sayso.actions.backend_base import ActionBackend
from sayso.actions.describe import describe, phrase
from sayso.actions.executor import CancelToken, Executor
from sayso.brain.apps import merge_apps
from sayso.brain.router import RouteContext, route
from sayso.models import Action, AppInfo
from sayso.storage.config import Config
from sayso.storage.eventlog import EventLog

NOT_SUPPORTED = "Not supported yet. Only the fixed commands work so far."
NOTICE_ACTION_ERROR = "Something went wrong while doing that."
NOTHING_RAN = "Stopped. Nothing had run yet."


@dataclass(frozen=True)
class CommandOutcome:
    kind: Literal["result", "notice"]
    text: str


def context_from(
    config: Config, installed: Callable[[], tuple[AppInfo, ...]], backend: ActionBackend
) -> Callable[[], RouteContext]:
    """Reads what the router needs at the moment a command is routed."""

    def read() -> RouteContext:
        return RouteContext(
            merge_apps(installed(), backend.running_apps()),
            config.aliases,
            config.sites,
            front_app=backend.front_app(),
            default_browser=backend.default_browser(),
        )

    return read


@dataclass(frozen=True)
class CommandRunner:
    context: Callable[[], RouteContext]
    executor: Executor
    log: EventLog

    def run(
        self,
        request_id: str,
        heard: str,
        token: CancelToken,
        *,
        starting: Callable[[Action], bool],
        since_release_ms: Callable[[], int],
    ) -> CommandOutcome | None:
        """`starting` returns False if the command has been replaced: then nothing runs."""
        routed = route(heard, self.context())
        self.log.log(request_id, "route", status=routed.status)
        if routed.status != "matched":
            return CommandOutcome("notice", f'"{heard}": {routed.reason or NOT_SUPPORTED}')
        outcome = None
        for action in routed.actions:
            if not starting(action):
                return None
            self.log.log(
                request_id, "action_start", action=action.name, duration_ms=since_release_ms()
            )
            result = self.executor.run(action, token)
            self.log.log(request_id, "action_result", action=action.name, status=result.status)
            kind: Literal["result", "notice"] = (
                "result" if result.status in ("verified", "sent_unconfirmed") else "notice"
            )
            outcome = CommandOutcome(kind, describe(action, result))
            if kind == "notice":
                break
        return outcome


def stopped_message(token: CancelToken, action: Action | None) -> str:
    """What to say after cancelling: what had already been sent, if anything."""
    if action is not None and token.acted:
        return f"Stopped. Already sent: {phrase(action)}."
    return NOTHING_RAN
