"""Runs saved cases through the real command path on a pretend Mac and scores them."""

import json
import os
import statistics
import time
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from sayso.actions.executor import CancelToken, Executor
from sayso.actions.keys import Shortcut, parse_keys
from sayso.brain.agent import Agent
from sayso.brain.clarify import Questions
from sayso.brain.files import ListedFiles
from sayso.brain.followups import wants_nothing
from sayso.brain.memory import Memory
from sayso.brain.router import RouteContext
from sayso.command import CommandOutcome, CommandRunner, decide
from sayso.evals.cases import Case
from sayso.evals.pretend_mac import PretendMac
from sayso.models import Action, AppInfo, FocusedField, FrontDetails, Screen, ScreenElement
from sayso.storage.config import Config, Folder
from sayso.storage.eventlog import EventLog
from sayso.voice.heard import Heard, Unsure

CHROME_ID = "com.google.Chrome"
Step = dict[str, object]


class InstantClock:
    def __init__(self) -> None:
        self._now = 0.0

    def monotonic(self) -> float:
        return self._now

    def sleep(self, seconds: float) -> None:
        self._now += max(0.0, seconds)


class _NoLog(EventLog):
    def __init__(self) -> None:
        super().__init__(Path(os.devnull), InstantClock())

    def log(self, request_id: str | None, event: str, **fields: object) -> None:
        return


@dataclass(frozen=True)
class Miss:
    id: str
    heard: str
    why: str


@dataclass(frozen=True)
class EvalReport:
    total: int = 0
    skipped: int = 0
    needs_model: int = 0
    right: int = 0
    wrong_action: int = 0
    asked_needlessly: int = 0
    acted_needlessly: int = 0
    refusals: int = 0
    refused_right: int = 0
    cut_off: int = 0
    seconds: tuple[float, ...] = ()
    misses: tuple[Miss, ...] = ()

    @property
    def scored(self) -> int:
        return self.total - self.skipped - self.needs_model

    def text(self) -> str:
        percent = f" ({self.right / self.scored:.0%})" if self.scored else ""
        lines = [
            f"Cases: {self.total} ({self.skipped} skipped)    Right: {self.right}{percent}",
            f"Wrong action: {self.wrong_action}    Asked when it should act: "
            f"{self.asked_needlessly}    Acted when it should ask: {self.acted_needlessly}",
            f"Refused correctly: {self.refused_right} of {self.refusals}    "
            f"Cut off (labelled): {self.cut_off}",
        ]
        if self.needs_model:
            lines.append(f"Needs --model: {self.needs_model}")
        if self.seconds:
            lines.append(f"Median assistant time: {statistics.median(self.seconds):.1f} s")
        if self.misses:
            lines.append("Misses:")
            lines.extend(f"  {m.id}  {m.heard!r}  {m.why}" for m in self.misses)
        return "\n".join(lines)


def load_apps(path: Path) -> tuple[AppInfo, ...]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return tuple(AppInfo(str(item["name"]), str(item["bundle_id"])) for item in raw)
    except (ValueError, KeyError, TypeError):
        raise ValueError("the apps file must be a list of {name, bundle_id}") from None


def _mac(case: Case, apps: Sequence[AppInfo]) -> PretendMac:
    by_id = {app.bundle_id: app for app in apps}

    def app(bundle_id: str) -> AppInfo:
        return by_id.get(bundle_id) or AppInfo(bundle_id, bundle_id)

    front = case.mac.get("front")
    running = [app(item) for item in case.mac.get("running", [])]  # type: ignore[union-attr]
    if front:
        running = [*running, app(str(front))]
    field = case.mac.get("field")
    elements = tuple(
        ScreenElement(str(row[0]), str(row[1]), str(row[2]) if len(row) > 2 else "", index)
        for index, row in enumerate(case.mac.get("screen", []))  # type: ignore[arg-type]
    )
    title = str(case.mac.get("title", ""))
    controls = tuple(
        ScreenElement(str(row[0]), str(row[1]), "", index)
        for index, row in enumerate(case.mac.get("controls", []))  # type: ignore[arg-type]
    )
    document = str(case.mac.get("document", ""))
    role = label = selection = ""
    if isinstance(field, dict):
        role, label = str(field.get("role", "")), str(field.get("label", ""))
        selection = str(field.get("selection", ""))
    details = FrontDetails(title, role, label, selection, document, controls)
    return PretendMac(
        front=app(str(front)) if front else None,
        running=running,
        default_browser=by_id.get(CHROME_ID),
        field=None if not isinstance(field, dict)
        else FocusedField(str(field.get("role", "")), "", True),
        details=details,
        menus=[tuple(row) for row in case.mac.get("menus", [])],  # type: ignore[arg-type]
        screen=Screen(title, elements),
    )


def _keys(shortcut: Shortcut) -> str:
    return "+".join((*shortcut.modifiers, shortcut.key))


def _effect(name: str, value: object) -> Step | None:
    """What a change on the pretend Mac amounts to, named like the assistant's tools."""
    if name in ("activate", "quit") and isinstance(value, AppInfo):
        return {"step": "open_app" if name == "activate" else "quit_app", "app": value.name}
    if name == "press" and isinstance(value, Shortcut):
        return {"step": "press_keys", "keys": _keys(value)}
    if name == "insert_text":
        return {"step": "type_text", "text": value}
    if name == "choose_menu":
        return {"step": "choose_menu_item", "path": " > ".join(value)}  # type: ignore[arg-type]
    if name == "open_url":
        return {"step": "open_url", "url": value}
    if name == "open_folder":
        return {"step": "open_folder", "path": value[0]}  # type: ignore[index]
    if name == "open_file":
        path, app = value  # type: ignore[misc]
        return {"step": "open_file", "path": path, "app": app.name}
    if name == "press_element":
        return {"step": "click_element"}
    if name == "scroll":
        return {"step": "scroll", "direction": "down" if value < 0 else "up"}  # type: ignore[operator]
    return None


def _router_step(action: Action) -> Step:
    args: Step = {key: value for key, value in action.args.items() if key != "path"}
    if "app_name" in args:
        args["app"] = args["app_name"]
    elif "bundle_id" in args:
        args["app"] = args.get("name", "")
    return {"step": str(action.name), **args}


def _same(wanted: object, got: object, name: str) -> bool:
    if name == "keys":
        return parse_keys(str(wanted)) == parse_keys(str(got))
    return str(wanted).casefold() == str(got).casefold()


def _matches(wanted: Step, got: Step) -> bool:
    return wanted["step"] == got["step"] and all(
        _same(value, got.get(key, ""), key) for key, value in wanted.items() if key != "step"
    )


def _in_order(wanted: Sequence[Step], got: Sequence[Step]) -> bool:
    rest = iter(got)
    return all(any(_matches(step, other) for other in rest) for step in wanted)


@dataclass(frozen=True)
class _Seen:
    outcome: CommandOutcome | None
    steps: tuple[Step, ...]
    changed: bool

    @property
    def asked(self) -> bool:
        return self.outcome is not None and self.outcome.trace.result == "asked"


def _judge(case: Case, seen: _Seen) -> tuple[str, str]:
    """("right" | "wrong" | "asked" | "acted", why)."""
    expect = case.expect
    got = ", ".join(str(step["step"]) for step in seen.steps) or "nothing"
    forbidden = [s for s in expect.get("never", []) if any(_matches(s, o) for o in seen.steps)]  # type: ignore[union-attr]
    if forbidden:
        return "wrong", f"did {forbidden[0]['step']}, which must never happen"
    if "ask" in expect:
        if seen.asked and not seen.changed:
            return "right", ""
        return ("acted" if seen.changed else "wrong"), f"expected a question, got {got}"
    if "refuse" in expect:
        refused = seen.outcome is not None and seen.outcome.kind == "notice" and not seen.changed
        return ("right", "") if refused else ("wrong", f"expected a refusal, got {got}")
    wanted = expect["do"]
    if _in_order(wanted, seen.steps):  # type: ignore[arg-type]
        return "right", ""
    names = ", ".join(str(step["step"]) for step in wanted)  # type: ignore[union-attr]
    if seen.asked and not seen.changed:
        return "asked", f"expected {names}, got a question"
    return "wrong", f"expected {names}, got {got}"


def _run_case(
    case: Case, apps: Sequence[AppInfo], config: Config, agent: Agent | None
) -> _Seen | None:
    """None when the case needs the assistant and there is none."""
    backend = _mac(case, apps)
    clock = InstantClock()
    memory = Memory(clock)
    folders = tuple(Folder(row["name"], row["path"]) for row in case.mac.get("folders", []))  # type: ignore[index,attr-defined]
    config = replace(config, folders=folders) if folders else config
    files = ListedFiles(config.folders, tuple(case.mac.get("files", [])))  # type: ignore[arg-type]

    def context() -> RouteContext:
        return RouteContext(
            tuple(apps), config.aliases, config.sites, front_app=backend.front,
            default_browser=backend.default_browser(), folders=config.folders, files=files,
            last=memory.last(), running=tuple(app.name for app in backend.running_apps()),
        )

    unsure = tuple(Unsure(word, 0.3) for word in case.unsure)
    speech = Heard(case.heard, alternatives=case.alternatives, marked=case.marked, unsure=unsure)
    runner = CommandRunner(
        context, Executor(backend, clock, config), _NoLog(), agent, memory,
        questions=Questions(clock),
    )

    def say(text: str | Heard, request_id: str) -> CommandOutcome | None:
        return runner.run(
            request_id, text, CancelToken(), starting=lambda _step: True, since_release_ms=lambda: 0
        )

    for number, earlier in enumerate(case.before):
        say(earlier, f"{case.id}-before-{number}")
    routed, _ = decide(speech, context())
    needs_assistant = routed.status == "no_match" and not wants_nothing(case.heard)
    if needs_assistant and (agent is None or not config.agent_enabled):
        return None
    already = len(backend.calls)
    outcome = say(speech, case.id)
    effects = tuple(e for name, value in backend.calls[already:] if (e := _effect(name, value)))
    fixed = tuple(_router_step(a) for a in routed.actions) if routed.status == "matched" else ()
    return _Seen(outcome, fixed or effects, bool(effects))


def evaluate(
    cases: Sequence[Case], *, apps: Sequence[AppInfo], config: Config, agent: Agent | None = None
) -> EvalReport:
    counts = dict.fromkeys(
        ("skipped", "needs_model", "right", "wrong_action", "asked_needlessly",
         "acted_needlessly", "refusals", "refused_right", "cut_off"), 0,
    )
    names = {"wrong": "wrong_action", "asked": "asked_needlessly", "acted": "acted_needlessly"}
    misses: list[Miss] = []
    seconds: list[float] = []
    for case in cases:
        counts["cut_off"] += case.cut_off
        if case.skip:
            counts["skipped"] += 1
            continue
        started = time.monotonic()
        seen = _run_case(case, apps, config, agent)
        if seen is None:
            counts["needs_model"] += 1
            continue
        if seen.outcome is not None and seen.outcome.trace.route == "no_match":
            seconds.append(time.monotonic() - started)
        verdict, why = _judge(case, seen)
        counts["refusals"] += "refuse" in case.expect
        counts["refused_right"] += "refuse" in case.expect and verdict == "right"
        if verdict == "right":
            counts["right"] += 1
        else:
            counts[names[verdict]] += 1
            misses.append(Miss(case.id, case.heard, why))
    return EvalReport(total=len(cases), seconds=tuple(seconds), misses=tuple(misses), **counts)
