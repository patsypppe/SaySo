"""One command after release: route the transcript, run it, word the outcome.

Runs on the action thread and holds no locks.
"""

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from sayso.actions.backend_base import ActionBackend
from sayso.actions.describe import describe, phrase
from sayso.actions.executor import CancelToken, Executor
from sayso.brain.apps import merge_apps
from sayso.brain.model_client import BAD_ANSWER, TOO_SLOW, ModelError
from sayso.brain.rephrase import Rephraser, accept
from sayso.brain.router import RouteContext, route
from sayso.models import Action, AppInfo, RouteResult
from sayso.storage.config import Config
from sayso.storage.eventlog import EventLog

NOT_SUPPORTED = "Not supported yet. Only the fixed commands work so far."
NOTICE_ACTION_ERROR = "Something went wrong while doing that."
NOTHING_RAN = "Stopped. Nothing had run yet."
NOT_A_COMMAND = "That is not something SaySo can do yet."
MODEL_POLL_S = 0.02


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
    rephraser: Rephraser | None = None
    model_timeout_s: float = 15.0

    def run(
        self,
        request_id: str,
        heard: str,
        token: CancelToken,
        *,
        starting: Callable[[Action], bool],
        since_release_ms: Callable[[], int],
        thinking: Callable[[], bool] = lambda: True,
    ) -> CommandOutcome | None:
        """`starting` and `thinking` return False if the command has been replaced."""
        context = self.context()
        routed = route(heard, context)
        self.log.log(request_id, "route", status=routed.status)
        if routed.status == "no_match" and self.rephraser is not None:
            if not thinking():
                return None
            understood = self._understand(request_id, heard, context, token)
            if not isinstance(understood, RouteResult):
                return understood
            routed = understood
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

    def _understand(
        self, request_id: str, heard: str, context: RouteContext, token: CancelToken
    ) -> RouteResult | CommandOutcome | None:
        """Ask the model. A route to run, a notice to show, or None if cancelled."""
        started = time.monotonic()
        answer = self._ask(heard, context, token)
        if answer is None:
            return None
        command, problem = answer
        routed = None if problem else accept(command, heard, context)
        status = "error" if problem else "matched" if routed else "none"
        took = round((time.monotonic() - started) * 1000)
        self.log.log(request_id, "rephrase", status=status, duration_ms=took)
        if routed is None:
            return CommandOutcome("notice", f'"{heard}": {problem or NOT_A_COMMAND}')
        return routed

    def _ask(
        self, heard: str, context: RouteContext, token: CancelToken
    ) -> tuple[str | None, str | None] | None:
        """(command, problem), or None once cancelled.

        The call runs on its own thread so a new press never waits for it. An
        abandoned call finishes by itself and its answer is thrown away.
        """
        rephraser = self.rephraser
        assert rephraser is not None
        answers: list[tuple[str | None, str | None]] = []
        done = threading.Event()

        def call() -> None:
            try:
                answers.append((rephraser.suggest(heard, context), None))
            except ModelError as error:
                answers.append((None, str(error)))
            except Exception:  # noqa: BLE001 - a thread boundary; details may hold the words
                answers.append((None, BAD_ANSWER))
            finally:
                done.set()

        threading.Thread(target=call, daemon=True, name="sayso-model").start()
        give_up_at = time.monotonic() + self.model_timeout_s
        while not done.wait(MODEL_POLL_S):
            if token.cancelled:
                return None
            if time.monotonic() >= give_up_at:
                return None, TOO_SLOW
        return None if token.cancelled else answers[0]


def stopped_message(token: CancelToken, action: Action | None) -> str:
    """What to say after cancelling: what had already been sent, if anything."""
    if action is not None and token.acted:
        return f"Stopped. Already sent: {phrase(action)}."
    return NOTHING_RAN
