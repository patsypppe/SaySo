"""Asking which one, and doing what is picked."""

from pathlib import Path

import pytest

from sayso.actions.executor import CancelToken, Executor
from sayso.brain.agent import Agent
from sayso.brain.clarify import Questions
from sayso.brain.router import RouteContext
from sayso.command import CommandOutcome, CommandRunner
from sayso.models import AppInfo
from sayso.storage.config import Config
from sayso.storage.eventlog import EventLog
from tests.fakes import FakeBackend, FakeClock, ScriptedModel, call, reply

CLAUDE = AppInfo("Claude", "id.claude")
CLAWED = AppInfo("Clawed", "id.clawed")
ASKED = "Which one?\n1. Claude\n2. Clawed\nSay a number, or “cancel”."


class Desk:
    def __init__(self, tmp_path: Path, agent: Agent | None = None) -> None:
        self.clock = FakeClock()
        self.apps: tuple[AppInfo, ...] = (CLAUDE, CLAWED)
        self.backend = FakeBackend(front=CLAUDE)
        self.log_path = tmp_path / "events.jsonl"
        config = Config()
        self.runner = CommandRunner(
            lambda: RouteContext(self.apps, {}, (), front_app=self.backend.front),
            Executor(self.backend, self.clock, config),
            EventLog(self.log_path, self.clock),
            agent,
            questions=Questions(self.clock),
        )

    def say(self, words: str) -> CommandOutcome:
        outcome = self.runner.run(
            "req", words, CancelToken(), starting=lambda _: True, since_release_ms=lambda: 0
        )
        assert outcome is not None
        return outcome

    def opened(self) -> list[str]:
        return [app.name for app in self.backend.calls_to("activate")]  # type: ignore[union-attr]


def test_two_close_names_are_numbered_and_a_number_opens_one(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    asked = desk.say("open cloud")
    assert (asked.kind, asked.text, asked.trace.result) == ("notice", ASKED, "asked")
    assert desk.opened() == []
    assert desk.say("two").kind == "result"
    assert desk.opened() == ["Clawed"]
    logged = desk.log_path.read_text(encoding="utf-8")
    assert "question_asked" in logged and "question_answered" in logged
    assert "cloud" not in logged and "Clawed" not in logged


def test_never_mind_does_nothing(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.say("open cloud")
    assert desk.say("never mind").text == "OK, nothing done."
    assert desk.opened() == []


def test_other_words_drop_the_question_and_run(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.say("open cloud")
    desk.say("scroll down")
    assert [name for name, _ in desk.backend.calls] == ["scroll"]
    desk.say("two")
    assert desk.opened() == []


def test_an_app_that_has_gone_is_not_opened(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.say("open cloud")
    desk.apps = (CLAUDE,)
    outcome = desk.say("two")
    assert outcome.kind == "notice" and "no longer" in outcome.text
    assert desk.opened() == []


def test_the_answer_runs_through_the_executor_with_a_fresh_check(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.say("open cloud")
    started: list[str] = []
    desk.runner.run(
        "req", "one", CancelToken(), starting=lambda step: not started.append(step),
        since_release_ms=lambda: 0,
    )
    assert len(started) == 1 and desk.opened() == ["Claude"]


def test_quitting_is_never_offered_as_a_choice(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    assert "Say a number" not in desk.say("quit cloud").text
    desk.say("one")
    assert desk.backend.calls == []


def finish(message: str, choices: list[str], ok: bool = False) -> dict[str, object]:
    return reply(call("finish", message=message, ok=ok, choices=choices))


def test_the_assistants_choices_are_shown_and_only_the_pick_goes_back(tmp_path: Path) -> None:
    model = ScriptedModel(
        finish("Send which draft?", ["Mail draft\x00", "x" * 200, "Chat draft", "A fourth"]),
        reply(call("press_keys", keys="cmd+n"), call("finish", message="Sent it.", ok=True, choices=[])),
    )
    desk = Desk(tmp_path, Agent(model, Config()))
    asked = desk.say("send the draft")
    assert asked.trace.result == "asked"
    assert asked.text.startswith("Send which draft?\n1. Mail draft\n2. " + "x" * 60 + "\n3. Chat draft\n")
    assert "fourth" not in asked.text
    assert desk.backend.calls == []
    assert desk.say("three").text == "Sent it."
    assert model.requests[1][1]["content"].startswith(
        'send the draft\nThe owner picked: "Chat draft"'
    )


@pytest.mark.parametrize("choices", [None, "yes", [1, 2], []])
def test_choices_that_are_not_a_list_of_words_are_ignored(tmp_path: Path, choices: object) -> None:
    model = ScriptedModel(reply(call("finish", message="Which?", ok=False, choices=choices)))
    desk = Desk(tmp_path, Agent(model, Config()))
    assert "Say a number" not in desk.say("do the thing").text


def test_a_finished_task_never_leaves_a_question_behind(tmp_path: Path) -> None:
    model = ScriptedModel(
        reply(call("press_keys", keys="cmd+n"), call("finish", message="Done.", ok=True, choices=["One", "Two"]))
    )
    desk = Desk(tmp_path, Agent(model, Config()))
    assert desk.say("do the thing").text == "Done."
    assert desk.runner.questions is not None and desk.runner.questions.take() is None


def test_the_assistant_is_told_when_to_ask(tmp_path: Path) -> None:
    from sayso.brain.agent import SYSTEM
    from sayso.brain.tools import TOOLS

    rules = " ".join(SYSTEM.split())
    assert "send, submit, delete, buy, quit or close" in rules
    assert "Never ask whether to go ahead" in rules
    ending = next(t["function"] for t in TOOLS if t["function"]["name"] == "finish")
    assert "choices" in ending["parameters"]["required"]
