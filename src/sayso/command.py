"""One command after release: route the transcript, run it, word the outcome.

Runs on the action thread and holds no locks.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from sayso.actions.agent_actions import AgentActions
from sayso.actions.backend_base import ActionBackend
from sayso.actions.describe import describe, phrase
from sayso.actions.executor import CancelToken, Executor
from sayso.brain.agent import Agent
from sayso.brain.apps import merge_apps
from sayso.brain.memory import Memory
from sayso.brain.router import RouteContext, route
from sayso.brain.tools import TOOLS
from sayso.models import AppInfo
from sayso.storage.config import Config
from sayso.storage.eventlog import EventLog

NOT_SUPPORTED = "Not supported yet. Only the fixed commands work so far."
NOTICE_ACTION_ERROR = "Something went wrong while doing that."
NOTHING_RAN = "Stopped. Nothing had run yet."
TOOL_NAMES = frozenset(tool["function"]["name"] for tool in TOOLS)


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
    agent: Agent | None = None
    memory: Memory | None = None

    def run(
        self,
        request_id: str,
        heard: str,
        token: CancelToken,
        *,
        starting: Callable[[str], bool],
        since_release_ms: Callable[[], int],
        thinking: Callable[[], bool] = lambda: True,
    ) -> CommandOutcome | None:
        """`starting` and `thinking` return False if the command has been replaced."""
        context = self.context()
        routed = route(heard, context)
        self.log.log(request_id, "route", status=routed.status)
        if routed.status == "no_match" and self.agent is not None:
            return self._run_agent(
                request_id, heard, context, token,
                starting=starting, since_release_ms=since_release_ms, thinking=thinking,
            )
        if routed.status != "matched":
            return CommandOutcome("notice", f'"{heard}": {routed.reason or NOT_SUPPORTED}')
        outcome = None
        did: list[str] = []
        for action in routed.actions:
            if not starting(phrase(action)):
                return None
            self.log.log(
                request_id, "action_start", action=action.name, duration_ms=since_release_ms()
            )
            result = self.executor.run(action, token)
            did.append(phrase(action))
            self.log.log(request_id, "action_result", action=action.name, status=result.status)
            kind: Literal["result", "notice"] = (
                "result" if result.status in ("verified", "sent_unconfirmed") else "notice"
            )
            outcome = CommandOutcome(kind, describe(action, result))
            if kind == "notice":
                break
        # Only what worked: words refused at a password box must never reach the model.
        if outcome is not None and outcome.kind == "result":
            self._remember(heard, context, did, ok=True)
        return outcome

    def _remember(self, heard: str, context: RouteContext, did: list[str], *, ok: bool) -> None:
        if self.memory is not None:
            app = context.front_app.name if context.front_app else "unknown"
            self.memory.add(heard, app, tuple(did), ok)

    def _run_agent(
        self,
        request_id: str,
        heard: str,
        context: RouteContext,
        token: CancelToken,
        *,
        starting: Callable[[str], bool],
        since_release_ms: Callable[[], int],
        thinking: Callable[[], bool],
    ) -> CommandOutcome | None:
        assert self.agent is not None
        actions = AgentActions(
            self.executor.backend, self.executor, context.apps, dict(context.aliases)
        )

        did: list[str] = []

        def begin_step(tool: str, step: str) -> bool:
            did.append(step)
            # The tool name comes from the model, so only known names are logged.
            known = tool if tool in TOOL_NAMES else "unknown"
            self.log.log(request_id, "action_start", action=known, duration_ms=since_release_ms())
            return starting(step)

        outcome = self.agent.run(
            heard,
            actions,
            token,
            thinking=thinking,
            starting=begin_step,
            earlier="" if self.memory is None else self.memory.summary(),
        )
        if outcome is None:
            return None
        self.log.log(
            request_id,
            "agent_done",
            status="ok" if outcome.ok else "failed",
            duration_ms=since_release_ms(),
        )
        self._remember(heard, context, did, ok=outcome.ok)
        if outcome.ok:
            return CommandOutcome("result", outcome.message)
        return CommandOutcome("notice", f'"{heard}": {outcome.message}')


def stopped_message(token: CancelToken, step: str) -> str:
    """What to say after cancelling: what had already been sent, if anything."""
    if step and token.acted:
        return f"Stopped. Already sent: {step}."
    return NOTHING_RAN
