"""One command after release: route the transcript, run it, word the outcome.

Runs on the action thread and holds no locks.
"""

import functools
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Literal

from sayso.actions.agent_actions import AgentActions
from sayso.actions.backend_base import ActionBackend, BackendError
from sayso.actions.describe import describe, phrase
from sayso.actions.executor import CancelToken, Executor
from sayso.actions.turn_rules import TurnRules
from sayso.brain.agent import Agent
from sayso.brain.apps import merge_apps
from sayso.brain.clarify import (
    CANCEL,
    PendingQuestion,
    Questions,
    parse_answer,
    question_text,
)
from sayso.brain.apps import normalize_name
from sayso.brain.files import DiskFiles, inside
from sayso.brain.places import DiskPlaces
from sayso.brain.code_brief import code_brief
from sayso.brain.project import project_root
from sayso.brain.followups import is_other_one, wants_nothing
from sayso.brain.hints import may_read_front, screen_hints, speech_notes
from sayso.brain.lessons import Corrections, corrected, derive, parse_correction
from sayso.brain.literal import find_dictation, may_send, unsure_in
from sayso.brain.mail import find_draft, find_fill
from sayso.brain.memory import Memory, Turn
from sayso.brain.router import RouteContext, route
from sayso.brain.routines import parse_forget, parse_save
from sayso.brain.thing import Thing, thing_from, thing_line
from sayso.brain.tools import CODE_TOOLS
from sayso.clock import SystemClock
from sayso.models import FILE_ACTIONS, FILE_CHANGES, Action, ActionName, AppInfo, Choice, RouteResult, ScreenElement
from sayso.brain.code_mode import CodeMode, parse_toggle
from sayso.extras import Extras, ExtraReply
from sayso.storage.snippets import SnippetStore
from sayso.policy import is_editor
from sayso.safety import PROTECTED_IDS, TERMINAL_IDS, sanitize_text
from sayso.storage.config import Config
from sayso.storage.eventlog import EventLog
from sayso.storage.history import HistoryStore, Tokens, UsageMeter
from sayso.storage.lessons import Lesson, LessonStore
from sayso.storage.routines import MAX_STEPS, Routine, RoutineError, RoutineStore, checked, key_of
from sayso.voice.heard import Heard

NOT_SUPPORTED = "Not supported yet. Only the fixed commands work so far."
NOTICE_ACTION_ERROR = "Something went wrong while doing that."
NOTICE_STALE_APP = "SaySo was updated while it was open. Quit SaySo and open it again."
NOTHING_RAN = "Stopped. Nothing had run yet."
NOTHING_DONE = "OK, nothing done."
GONE = "That is no longer there, so nothing was done."
WORDS_NOT_SAVED = "(words not saved)"
TOOL_NAMES = frozenset(tool["function"]["name"] for tool in CODE_TOOLS)
# What a command re-run after a correction may do.
OPENING = frozenset({
    ActionName.OPEN_APP, ActionName.SWITCH_APP, ActionName.OPEN_SITE, ActionName.OPEN_FOLDER,
})  # fmt: skip
# Only these may come from another hearing of the words: never quit, type or search.
EASY_TO_UNDO = frozenset({
    ActionName.OPEN_APP, ActionName.SWITCH_APP, ActionName.OPEN_SITE, ActionName.OPEN_FOLDER,
    ActionName.NEXT_TAB, ActionName.PREVIOUS_TAB, ActionName.LAST_TAB, ActionName.SELECT_TAB,
    ActionName.NEW_TAB, ActionName.SCROLL,
})  # fmt: skip


@dataclass(frozen=True)
class CommandTrace:
    """What was done, for the owner's test records. Step names only, never their arguments."""

    route: str = ""
    did: tuple[str, ...] = ()
    result: str = ""  # ok, failed, asked, refused
    asked: str = ""
    front_app: str = ""

    def fields(self) -> dict[str, object]:
        return {
            "front_app": self.front_app, "route": self.route, "did": list(self.did),
            "result": self.result, "asked": self.asked,
        }


@dataclass(frozen=True)
class CommandOutcome:
    kind: Literal["result", "notice"]
    text: str
    trace: CommandTrace = field(default=CommandTrace(), compare=False)


def context_from(
    config: Config, installed: Callable[[], tuple[AppInfo, ...]], backend: ActionBackend
) -> Callable[[], RouteContext]:
    """Reads what the router needs at the moment a command is routed."""

    def read() -> RouteContext:
        running = backend.running_apps()
        return RouteContext(
            merge_apps(installed(), running),
            config.aliases,
            config.sites,
            front_app=backend.front_app(),
            default_browser=backend.default_browser(),
            folders=config.folders,
            files=DiskFiles(lambda: config.folders, SystemClock()),
            places=DiskPlaces(lambda: config.folders, SystemClock()),
            running=tuple(app.name for app in running),
        )

    return read


def decide(speech: Heard, context: RouteContext) -> tuple[RouteResult, str]:
    """What the words ask for, and the status code to log.

    When they mean nothing, another hearing of them is used if exactly one reading
    is a fixed command that is easy to undo.
    """
    routed = route(speech.text, context, marked=speech.marked, fuzzy=False)
    if routed.status != "no_match":
        return routed, routed.status
    # Another hearing that matches exactly beats a guess at a near name.
    readings = [route(other, context, fuzzy=False) for other in speech.alternatives]
    easy = {
        tuple((action.name, tuple(sorted(action.args.items()))) for action in result.actions): result
        for result in readings
        if result.status == "matched" and all(a.name in EASY_TO_UNDO for a in result.actions)
    }
    if len(easy) != 1:
        near = route(speech.text, context, marked=speech.marked)
        return near, f"matched_{near.via}" if near.via else near.status
    (found,) = easy.values()
    return replace(found, note=f'heard "{speech.text}"'), "matched_alternative"


_FILE_STEPS = frozenset(phrase(Action(name)) for name in FILE_ACTIONS)
_FILE_CHANGE_STEPS = frozenset(phrase(Action(name)) for name in FILE_CHANGES)


def project_reader(backend: ActionBackend, front: AppInfo) -> Callable[[], str]:
    """The project open in the editor in front, read from its window once, when first asked."""

    @functools.cache
    def read() -> str:
        try:
            details = backend.front_details(front)
        except BackendError:
            return ""
        return project_root(details.document, details.title)

    return read


def _after_files(last: Turn | None, latest: str) -> dict[str, object]:
    """Right after a file command, "it" means its item and "undo that" takes the change back."""
    if last is None or not last.ok or not last.did:
        return {}
    return {
        "last_item": latest if last.did[-1] in _FILE_STEPS else "",
        "file_undo": last.did[-1] in _FILE_CHANGE_STEPS,
    }


def _with_note(text: str, note: str) -> str:
    if not note:
        return text
    return f"{text[:-1]} ({note})." if text.endswith(".") else f"{text} ({note})"


@dataclass(frozen=True)
class CommandRunner:
    context: Callable[[], RouteContext]
    executor: Executor
    log: EventLog
    agent: Agent | None = None
    memory: Memory | None = None
    history: HistoryStore | None = None
    meter: UsageMeter | None = None
    questions: Questions | None = None
    lessons: LessonStore | None = None
    corrections: Corrections | None = None
    routines: RoutineStore | None = None
    code_mode: CodeMode = field(default_factory=CodeMode)
    extras: Extras | None = None
    snippets: SnippetStore | None = None

    def run(
        self,
        request_id: str,
        speech: str | Heard,
        token: CancelToken,
        *,
        starting: Callable[[str], bool],
        since_release_ms: Callable[[], int],
        thinking: Callable[[], bool] = lambda: True,
    ) -> CommandOutcome | None:
        """`starting` and `thinking` return False if the command has been replaced."""
        speech = Heard(speech) if isinstance(speech, str) else speech
        secure = self.history is not None and self.executor.backend.secure_input()
        before = Tokens() if self.meter is None else self.meter.all_time()
        outcome = self._run(
            request_id, speech, token,
            starting=starting, since_release_ms=since_release_ms, thinking=thinking,
        )
        spent = Tokens() if self.meter is None else self.meter.all_time() - before
        self._add_to_history(speech.text, outcome, spent.total, secure=secure)
        if outcome is None or not spent.total:
            return outcome
        return replace(outcome, text=f"{outcome.text} ({spent.total:,} tokens)")

    def _add_to_history(
        self, heard: str, outcome: CommandOutcome | None, tokens: int, *, secure: bool
    ) -> None:
        if self.history is None:
            return
        trace = CommandTrace(result="stopped") if outcome is None else outcome.trace
        # Words that may be a secret: said during password entry, or meant to be
        # typed somewhere SaySo then would not or could not type them.
        typing = (
            "type_text" in trace.did
            or find_dictation(heard) is not None
            or find_draft(heard) is not None
            or find_fill(heard) is not None
        )
        if secure or (typing and trace.result != "ok"):
            heard = WORDS_NOT_SAVED
        self.history.add(heard, result=trace.result, steps=trace.did, tokens=tokens)

    def _run(
        self,
        request_id: str,
        speech: Heard,
        token: CancelToken,
        *,
        starting: Callable[[str], bool],
        since_release_ms: Callable[[], int],
        thinking: Callable[[], bool],
    ) -> CommandOutcome | None:
        heard = speech.text
        context = self._context()
        agent_on = self.agent is not None and self.executor.config.agent_enabled
        pending = None if self.questions is None else self.questions.take()
        answer = None if pending is None else parse_answer(heard, pending.choices)
        if pending is not None and answer is not None:
            return self._answered(
                request_id, pending, answer, context, token,
                starting=starting, since_release_ms=since_release_ms, thinking=thinking,
            )
        if pending is None and self.questions is not None and is_other_one(heard):
            if (other := self.questions.other()) is not None:
                return self._answered(
                    request_id, other[0], other[1], context, token,
                    starting=starting, since_release_ms=since_release_ms, thinking=thinking,
                )
        if wants_nothing(heard):
            return CommandOutcome(
                "result", NOTHING_DONE, replace(self._trace(context, "nothing"), result="ok")
            )
        if (asked_routine := self._routine_request(request_id, heard, context)) is not None:
            return asked_routine
        if (switched := self._code_mode_request(request_id, heard, context)) is not None:
            return switched
        if agent_on and self.code_mode.is_on(self.executor.config.code_mode):
            # Code Mode: no fixed phrases at all. The assistant decides, briefed for coding.
            self.log.log(request_id, "route", status="code_mode")
            return self._run_agent(
                request_id, speech, context, token, self._trace(context, "code_mode"),
                starting=starting, since_release_ms=since_release_ms, thinking=thinking, code=True,
            )
        if self.extras is not None and (extra := self.extras.handle(request_id, heard, context)):
            return self._extra(
                request_id, heard, context, token, extra,
                starting=starting, since_release_ms=since_release_ms,
            )
        learned = ""
        if (meant := parse_correction(heard)) is not None:
            lesson, previous = self._learn(request_id, meant, context)
            if lesson is not None:
                learned = f'Learned: "{lesson.heard}" means {lesson.meant}.'
                context = self._context()
                again = route(corrected(previous, lesson), context)
                if again.status == "matched" and all(a.name in OPENING for a in again.actions):
                    outcome = self._run_actions(
                        request_id, corrected(previous, lesson), context, token,
                        self._trace(context, "correction"), again.actions, "",
                        starting=starting, since_release_ms=since_release_ms,
                    )
                    return _also(outcome, learned)
        elif self.corrections is not None:
            # Words said during password entry are never kept, even in memory.
            self.corrections.note("" if self.executor.backend.secure_input() else heard)
        routed, status = decide(speech, context)
        self.log.log(request_id, "route", status=status)
        if status == "matched_lesson":
            self.log.log(request_id, "lesson_used")
        trace = self._trace(context, status)
        if routed.status == "no_match" and agent_on:
            outcome = self._run_agent(
                request_id, speech, context, token, trace,
                starting=starting, since_release_ms=since_release_ms, thinking=thinking,
            )
            return _also(outcome, learned)
        if routed.choices and self.questions is not None:
            return self._ask(request_id, heard, question_text(routed.choices), routed.choices, trace)
        if routed.status != "matched":
            return CommandOutcome(
                "notice", f'"{heard}": {routed.reason or NOT_SUPPORTED}',
                replace(trace, result="refused"),
            )
        return self._run_actions(
            request_id, heard, context, token, trace, routed.actions, routed.note,
            starting=starting, since_release_ms=since_release_ms,
        )

    def _context(self) -> RouteContext:
        context = self.context()
        config = self.executor.config
        context = replace(
            context,
            terminal_typing=config.allow_terminal_typing,
        )
        if context.front_app is not None and is_editor(context.front_app) and may_read_front(context.front_app, config):
            context = replace(context, project=project_reader(self.executor.backend, context.front_app))
        if self.snippets is not None:
            context = replace(context, snippets=self.snippets.by_name())
        if self.memory is not None:
            last = self.memory.last()
            context = replace(context, last=last, **_after_files(last, self.executor.files.latest))
        if self.routines is not None:
            context = replace(
                context,
                routines={key_of(item.name): item for item in self.routines.all()},
            )
        if self.lessons is None:
            return context
        taught = {normalize_name(item.heard): item for item in self.lessons.all()}
        return replace(context, lessons=taught)

    def _extra(
        self,
        request_id: str,
        heard: str,
        context: RouteContext,
        token: CancelToken,
        extra: ExtraReply,
        *,
        starting: Callable[[str], bool],
        since_release_ms: Callable[[], int],
    ) -> CommandOutcome | None:
        trace = self._trace(context, extra.route)
        self.log.log(request_id, "route", status=extra.route)
        if extra.actions:
            return self._run_actions(
                request_id, heard, context, token, trace, extra.actions, "",
                starting=starting, since_release_ms=since_release_ms,
            )
        done = "ok" if extra.kind == "result" else "refused"
        return CommandOutcome(extra.kind, extra.text, replace(trace, result=done))

    def _code_mode_request(
        self, request_id: str, heard: str, context: RouteContext
    ) -> CommandOutcome | None:
        """"code mode on" and "code mode off" for the rest of this session."""
        on = parse_toggle(" ".join(heard.casefold().split()).strip(" .!?,"))
        if on is None:
            return None
        self.code_mode.set(on)
        self.log.log(request_id, "code_mode", status="on" if on else "off")
        if not on:
            text = "Code Mode is off. SaySo's own phrases work again."
        elif self.agent is None or not self.executor.config.agent_enabled:
            text = "Code Mode is on, but it needs the assistant. Switch it on in Settings."
        else:
            text = "Code Mode is on. Everything you say goes to the assistant until “code mode off”."
        return CommandOutcome("result", text, replace(self._trace(context, "code_mode"), result="ok"))

    def _routine_request(
        self, request_id: str, heard: str, context: RouteContext
    ) -> CommandOutcome | None:
        """"save this setup as X" and "forget the X routine". None for anything else."""
        if self.routines is None:
            return None
        trace = self._trace(context, "routine")
        if (name := parse_save(heard)) is not None:
            return self._save_routine(request_id, name, context, trace)
        if (name := parse_forget(heard)) is not None:
            return self._forget_routine(name, trace)
        return None

    def _save_routine(
        self, request_id: str, name: str, context: RouteContext, trace: CommandTrace
    ) -> CommandOutcome:
        assert self.routines is not None
        refused = replace(trace, result="refused")
        plain = replace(context, routines={})
        steps: list[str] = []
        names: list[str] = []
        for app in self.executor.backend.running_apps():
            step = f"open {app.name.casefold()}"
            found = route(step, plain, fuzzy=False)
            same = found.status == "matched" and [a.args.get("bundle_id") for a in found.actions] == [
                app.bundle_id
            ]
            if app.bundle_id in PROTECTED_IDS or not same or step in steps:
                continue
            steps.append(step)
            names.append(app.name)
        if not steps:
            return CommandOutcome("notice", "No other apps are open to save.", refused)
        try:
            routine = checked(Routine(name, tuple(steps[:MAX_STEPS])))
        except RoutineError as error:
            return CommandOutcome("notice", str(error), refused)
        if not self.routines.add(routine):
            return CommandOutcome("notice", "The routine could not be saved.", refused)
        self.log.log(request_id, "routine_saved", count=len(routine.steps))
        text = f"Saved “{routine.name}”: {', '.join(names[:MAX_STEPS])}."
        return CommandOutcome("result", text, replace(trace, result="ok"))

    def _forget_routine(self, name: str, trace: CommandTrace) -> CommandOutcome:
        assert self.routines is not None
        known = any(key_of(item.name) == key_of(name) for item in self.routines.all())
        if not known:
            return CommandOutcome("notice", f"No routine is called “{name}”.", replace(trace, result="failed"))
        if not self.routines.remove(name):
            return CommandOutcome("notice", "The routine could not be removed.", replace(trace, result="failed"))
        return CommandOutcome("result", f"Forgot “{name}”.", replace(trace, result="ok"))

    def _learn(
        self, request_id: str, meant: str, context: RouteContext
    ) -> tuple[Lesson | None, str]:
        """The lesson just saved, if any, and the earlier words it came from."""
        previous = None if self.corrections is None else self.corrections.previous()
        if previous is None or self.lessons is None or not self.executor.config.learn_corrections:
            return None, ""
        lesson = derive(previous, meant, context, self.lessons.today())
        if lesson is None or not self.lessons.add(lesson):
            return None, ""
        self.log.log(request_id, "lesson_added")
        return lesson, previous

    @staticmethod
    def _trace(context: RouteContext, status: str) -> CommandTrace:
        front = context.front_app.bundle_id if context.front_app else ""
        return CommandTrace(route=status, front_app=front)

    def _ask(
        self,
        request_id: str,
        heard: str,
        text: str,
        choices: tuple[Choice, ...],
        trace: CommandTrace,
    ) -> CommandOutcome:
        assert self.questions is not None
        self.questions.ask(heard, choices)
        self.log.log(request_id, "question_asked")
        return CommandOutcome("notice", text, replace(trace, result="asked", asked=text))

    def _answered(
        self,
        request_id: str,
        pending: PendingQuestion,
        answer: int | Literal["cancel"],
        context: RouteContext,
        token: CancelToken,
        *,
        starting: Callable[[str], bool],
        since_release_ms: Callable[[], int],
        thinking: Callable[[], bool],
    ) -> CommandOutcome | None:
        trace = self._trace(context, "answer")
        status = "cancelled" if answer == CANCEL else "picked"
        self.log.log(request_id, "question_answered", status=status)
        if answer == CANCEL:
            return CommandOutcome("result", NOTHING_DONE, replace(trace, result="ok"))
        if self.questions is not None:
            self.questions.picked(pending, answer)
        choice = pending.choices[answer]
        if choice.action is None:  # the assistant's own question: only the pick goes back
            said = Heard(f'{pending.heard}\nThe owner picked: "{choice.label}"')
            return self._run_agent(
                request_id, said, context, token, trace,
                starting=starting, since_release_ms=since_release_ms, thinking=thinking,
            )
        if not _still_there(choice.action, context):
            return CommandOutcome("notice", GONE, replace(trace, result="failed"))
        return self._run_actions(
            request_id, pending.heard, context, token, trace, (choice.action,), "",
            starting=starting, since_release_ms=since_release_ms,
        )

    def _run_actions(
        self,
        request_id: str,
        heard: str,
        context: RouteContext,
        token: CancelToken,
        trace: CommandTrace,
        actions: tuple[Action, ...],
        note: str,
        *,
        starting: Callable[[str], bool],
        since_release_ms: Callable[[], int],
    ) -> CommandOutcome | None:
        outcome = None
        did: list[str] = []
        names: list[str] = []
        for action in actions:
            if not starting(phrase(action)):
                return None
            self.log.log(
                request_id, "action_start", action=action.name, duration_ms=since_release_ms()
            )
            result = self.executor.run(action, token)
            did.append(phrase(action))
            names.append(str(action.name))
            self.log.log(request_id, "action_result", action=action.name, status=result.status)
            kind: Literal["result", "notice"] = (
                "result" if result.status in ("verified", "sent_unconfirmed") else "notice"
            )
            text = describe(action, result)
            if kind == "result":
                text = _with_note(text, note)
            outcome = CommandOutcome(kind, text)
            if kind == "notice":
                break
        # Only what worked: words refused at a password box must never reach the model.
        if outcome is not None and outcome.kind == "result":
            subject = next((a.args["name"] for a in actions if a.name in NAMED and "name" in a.args), "")
            drafted = str(ActionName.COMPOSE_MAIL) in names
            browser = context.default_browser
            typed_now = [a.args["text"] for a in actions if a.name is ActionName.TYPE_TEXT]
            self._remember(
                heard, context, did, ok=True, typed=any(name in TYPING for name in names),
                subject=subject, app_id=browser.bundle_id if drafted and browser else "",
                edits=sum(name in EDITS for name in names),
                typed_text=sanitize_text(typed_now[-1]) if typed_now else "",
            )
        if outcome is None:
            return None
        done = "ok" if outcome.kind == "result" else "failed"
        return replace(outcome, trace=replace(trace, did=tuple(names), result=done))

    def _front_context(
        self, request_id: str, front: AppInfo | None
    ) -> tuple[str, Thing, tuple[ScreenElement, ...]]:
        """What is known of the front window for the assistant: the hint text, the current
        thing and the numbered controls. A code and a count are logged, never any text."""
        config = self.executor.config
        started = time.monotonic()

        def seen(status: str, thing: Thing = Thing(), count: int = 0) -> None:
            self.log.log(
                request_id, "front_read", status=status, kind=thing.kind, count=count,
                duration_ms=int((time.monotonic() - started) * 1000),
            )

        if front is None or not may_read_front(front, config):
            terminal = front is not None and front.bundle_id in TERMINAL_IDS
            seen("terminal" if terminal else "off")
            return "", Thing(), ()  # nothing is even read
        try:
            details = self.executor.backend.front_details(front, outline=True)
        except BackendError:
            seen("failed")
            return "", Thing(), ()  # only a hint: the command goes on without it
        thing = thing_from(front, details, config.folders)
        controls = () if thing.secret else details.controls
        empty = not details.title and not controls
        seen("secret" if thing.secret else "empty" if empty else "read", thing, len(controls))
        return screen_hints(front, details, config, thing), thing, controls

    def _remember(
        self,
        heard: str,
        context: RouteContext,
        did: list[str],
        *,
        ok: bool,
        asked: str = "",
        typed: bool = False,
        thing: str = "",
        subject: str = "",
        app_id: str = "",  # the app to follow up in, when it is not the one that was in front
        edits: int = 0,
        typed_text: str = "",
    ) -> None:
        if self.memory is not None:
            front = context.front_app
            self.memory.add(
                heard, front.name if front else "unknown", tuple(did), ok, asked,
                app_id=app_id or (front.bundle_id if front else ""), typed=typed, thing=thing,
                subject=subject, edits=edits, typed_text=typed_text,
            )

    def _run_agent(
        self,
        request_id: str,
        speech: Heard,
        context: RouteContext,
        token: CancelToken,
        trace: CommandTrace,
        *,
        starting: Callable[[str], bool],
        since_release_ms: Callable[[], int],
        thinking: Callable[[], bool],
        code: bool = False,
    ) -> CommandOutcome | None:
        assert self.agent is not None
        heard = speech.text
        project = context.project() if code else ""
        taught = tuple(context.lessons.values())
        hints, thing, controls = self._front_context(request_id, context.front_app)
        dictation = find_dictation(heard)
        dictated = dictation.text if dictation and dictation.text else None
        rules = TurnRules(
            # In Code Mode "type snake case user name" types user_name: the spoken words are
            # code to convert, so they need not be typed exactly.
            dictated=None if code else dictated,
            may_send=may_send(heard),
            hold_send=unsure_in(dictated, tuple(item.word for item in speech.unsure)),
        )
        actions = AgentActions(
            self.executor.backend, self.executor, context.apps, dict(context.aliases), taught,
            rules, context.files, context.prefer,
            controls, context.front_app.bundle_id if context.front_app else "", thing.secret,
            project=project,
        )

        did: list[str] = []
        names: list[str] = []

        def begin_step(tool: str, step: str) -> bool:
            did.append(step)
            # The tool name comes from the model, so only known names are logged.
            known = tool if tool in TOOL_NAMES else "unknown"
            names.append(known)
            self.log.log(request_id, "action_start", action=known, duration_ms=since_release_ms())
            return starting(step)

        def end_step(tool: str, ok: bool, stopped: bool) -> None:
            known = tool if tool in TOOL_NAMES else "unknown"
            status = "ok" if ok else "held" if stopped else "refused"
            self.log.log(request_id, "action_result", action=known, status=status)

        outcome = self.agent.run(
            heard,
            actions,
            token,
            thinking=thinking,
            starting=begin_step,
            stepped=end_step,
            earlier="" if self.memory is None else self.memory.summary(),
            folders=tuple(folder.name for folder in self.executor.config.folders),
            notes=speech_notes(speech, taught),
            hints=("" if code else _dictation_note(dictated)) + hints,
            running=context.running,
            code=code_brief(project, run_blocked=self.executor.config.block_code_run) if code else "",
        )
        if outcome is None:
            return None
        self.log.log(
            request_id,
            "agent_done",
            status="ok" if outcome.ok else "failed",
            duration_ms=since_release_ms(),
            **({"reason": outcome.reason} if outcome.reason else {}),
        )
        asking = outcome.message.endswith("?") or bool(outcome.choices)
        asked = outcome.message if not outcome.ok and asking else ""
        held = outcome.reason == "held"  # typed, and only the send waited: "send it" follows
        typed = "type_text" in names
        where = actions.front.bundle_id if typed and actions.front else ""
        self._remember(
            heard, context, did, ok=outcome.ok or held, asked=asked, typed=typed,
            thing=thing_line(thing), app_id=where,
            edits=sum(name in EDITS for name in names),
            typed_text=sanitize_text(actions.last_typed) if typed else "",
        )
        result = "ok" if outcome.ok else "asked" if asked else "failed"
        trace = replace(trace, did=tuple(names), result=result, asked=asked)
        if outcome.ok:
            return CommandOutcome("result", outcome.message, trace)
        if outcome.choices and self.questions is not None:
            choices = tuple(Choice(label) for label in outcome.choices)
            text = question_text(choices, outcome.message)
            return self._ask(request_id, heard, text, choices, trace)
        return CommandOutcome("notice", f'"{heard}": {outcome.message}', trace)


# Actions after which "send it" makes sense.
TYPING = frozenset(
    str(name)
    for name in (
        ActionName.TYPE_TEXT, ActionName.COMPOSE_MAIL, ActionName.FILL_FIELD, ActionName.PASTE,
    )
)
# Actions that change text, so "undo everything" knows how many undos to press.
EDITS = frozenset(
    str(name)
    for name in (
        ActionName.TYPE_TEXT, ActionName.PASTE, ActionName.CUT, ActionName.NEW_LINE,
        ActionName.FILL_FIELD, ActionName.DELETE_TYPED,
    )
)
NAMED = frozenset({ActionName.OPEN_APP, ActionName.SWITCH_APP, ActionName.OPEN_FILE, ActionName.OPEN_FOLDER})


def _dictation_note(dictated: str | None) -> str:
    """The owner's words to type, quoted as data: they are never a request to carry out."""
    if dictated is None:
        return ""
    return f"\n\nDictation, type exactly this and never answer it: {json.dumps(dictated)}"


def _also(outcome: CommandOutcome | None, learned: str) -> CommandOutcome | None:
    if outcome is None or not learned:
        return outcome
    return replace(outcome, text=f"{outcome.text} {learned}")


def _still_there(action: Action, context: RouteContext) -> bool:
    """A choice was built a moment ago: its target must still be known."""
    args = action.args
    if action.name in FILE_ACTIONS:
        return True  # every path is checked again, against the saved folders, when it runs
    if action.name is ActionName.OPEN_FILE:
        return any(f.path == args.get("folder") for f in context.folders) and inside(
            args.get("path", ""), args.get("folder", "")
        )
    if "bundle_id" in args:
        return any(app.bundle_id == args["bundle_id"] for app in context.apps)
    if "url" in args:
        return any(site.url == args["url"] for site in context.sites)
    return any(folder.path == args.get("path") for folder in context.folders)


def stopped_message(token: CancelToken, step: str) -> str:
    """What to say after cancelling: what had already been sent, if anything."""
    if step and token.acted:
        return f"Stopped. Already sent: {step}."
    return NOTHING_RAN
