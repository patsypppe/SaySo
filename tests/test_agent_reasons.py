"""When the assistant fails, the event log can say why with a short code. Never any words."""

from typing import Any

import pytest

from sayso.brain.model_client import BAD_ANSWER, TOO_SLOW, UNREACHABLE, ModelError
from sayso.storage.config import Config
from tests.fakes import FakeBackend, ScriptedModel, call, reply, say
from tests.test_agent import NOTES, run


class Failing:
    def __init__(self, message: str) -> None:
        self._message = message

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]):  # noqa: ANN201
        raise ModelError(self._message)


@pytest.mark.parametrize(
    ("message", "reason"),
    [
        (TOO_SLOW, "model_slow"),
        (BAD_ANSWER, "model_bad"),
        (UNREACHABLE, "model_down"),
        ("The model service returned an error.", "model_error"),
    ],
)
def test_a_model_problem_says_which_kind(message: str, reason: str) -> None:
    outcome, _, _ = run(Failing(message))  # type: ignore[arg-type]
    assert not outcome.ok and outcome.reason == reason


def test_a_finished_command_has_no_reason() -> None:
    outcome, _, _ = run(ScriptedModel(reply(call("list_menu"), call("finish", message="Done.", ok=True))))
    assert outcome.ok and outcome.reason == ""


def test_giving_up_and_asking_are_told_apart() -> None:
    gave_up, _, _ = run(ScriptedModel(reply(call("finish", message="Not possible.", ok=False))))
    asked, _, _ = run(
        ScriptedModel(reply(call("finish", message="Which one?", ok=False, choices=["A", "B"])))
    )
    assert (gave_up.reason, asked.reason) == ("gave_up", "asked")


def test_too_many_steps_and_circling_have_their_own_codes() -> None:
    capped, _, _ = run(
        ScriptedModel(*[reply(call("list_menu")) for _ in range(5)]),
        FakeBackend(front=NOTES, menus=[("File", "Save")]),
        Config(agent_max_tool_calls=2),
    )
    circling, _, _ = run(ScriptedModel(*[reply(call("read_screen")) for _ in range(8)]))
    assert (capped.reason, circling.reason) == ("step_cap", "stalled")


def test_a_reply_with_no_steps_and_no_finish_is_called_no_action() -> None:
    outcome, _, _ = run(ScriptedModel(say("I am not sure.")))
    assert not outcome.ok and outcome.reason == "no_action"


class Flaky:
    """Fails the first request, then answers from a script."""

    def __init__(self, first: str, then: ScriptedModel) -> None:
        self._first, self._then, self.failed = first, then, False

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]):  # noqa: ANN201
        if not self.failed:
            self.failed = True
            raise ModelError(self._first)
        return self._then.chat(messages, tools)


def test_a_busy_model_is_tried_once_more_before_anything_is_done(monkeypatch) -> None:  # noqa: ANN001
    from sayso.brain import agent

    monkeypatch.setattr(agent, "RETRY_PAUSE_S", 0)
    model = Flaky(UNREACHABLE, ScriptedModel(reply(call("scroll", direction="down", amount="page"), call("finish", message="Scrolled.", ok=True))))
    outcome, _, steps = run(model)  # type: ignore[arg-type]
    assert outcome.ok and steps == ["scroll"]


def test_a_wrong_key_is_never_retried() -> None:
    model = Flaky("The model service rejected the key.", ScriptedModel(say("x")))
    outcome, _, _ = run(model)  # type: ignore[arg-type]
    assert not outcome.ok and outcome.reason == "model_error"


def test_a_second_failure_is_shown(monkeypatch) -> None:  # noqa: ANN001
    from sayso.brain import agent

    monkeypatch.setattr(agent, "RETRY_PAUSE_S", 0)
    outcome, _, _ = run(Failing(UNREACHABLE))  # type: ignore[arg-type]
    assert not outcome.ok and outcome.reason == "model_down"
