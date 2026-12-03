"""The agent loop, with a scripted model and a pretend Mac."""

import json
import threading

import pytest

from sayso.actions.agent_actions import AgentActions
from sayso.actions.executor import CancelToken, Executor
from sayso.brain.agent import Agent
from sayso.brain.model_client import ModelError
from sayso.models import AppInfo
from sayso.storage.config import Config
from tests.fakes import FakeBackend, FakeClock, ScriptedModel, call, reply, say

NOTES = AppInfo("Notes", "com.apple.Notes")


def run(
    model: ScriptedModel,
    backend: FakeBackend | None = None,
    config: Config | None = None,
    token: CancelToken | None = None,
):
    backend = backend or FakeBackend(front=NOTES)
    config = config or Config()
    token = token or CancelToken()
    actions = AgentActions(backend, Executor(backend, FakeClock(), config), (NOTES,))
    steps: list[str] = []
    outcome = Agent(model, config).run(
        "do it", actions, token,
        thinking=lambda: True,
        starting=lambda name, phrase: not steps.append(name),
    )
    return outcome, backend, steps


def test_steps_with_finish_need_only_one_model_call() -> None:
    model = ScriptedModel(
        reply(call("press_keys", keys="cmd+n"), call("finish", message="Made a note.", ok=True))
    )
    outcome, backend, steps = run(model)
    assert (outcome.ok, outcome.message) == (True, "Made a note.")
    assert len(model.requests) == 1 and steps == ["press_keys"]


def test_results_go_back_to_the_model_with_the_full_history() -> None:
    first = reply(call("list_menu"))
    model = ScriptedModel(first, say("Nothing to do."))
    run(model, FakeBackend(front=NOTES, menus=[("File", "Save")]))
    messages = model.requests[1]
    assert messages[2] == first  # appended unchanged
    assert messages[3]["role"] == "tool" and "File > Save" in messages[3]["content"]
    assert messages[1] == {"role": "user", "content": "do it"}
    assert messages[0]["role"] == "system" and "Notes" in messages[0]["content"]


def test_a_failed_step_stops_the_rest_of_that_reply_but_answers_every_call() -> None:
    model = ScriptedModel(
        reply(
            call("open_app", name="Nope"),
            call("press_keys", keys="cmd+n"),
            call("finish", message="done", ok=True),
        ),
        say("I could not find that app."),
    )
    outcome, backend, _ = run(model)
    assert backend.changes() == []
    assert [m["role"] for m in model.requests[1][3:]] == ["tool", "tool", "tool"]
    assert outcome.ok is False and outcome.message == "I could not find that app."


def test_plain_answer_without_steps_is_not_success() -> None:
    outcome, backend, _ = run(ScriptedModel(say("I can't do that.")))
    assert (outcome.ok, outcome.message) == (False, "I can't do that.")
    assert backend.changes() == []


def test_unknown_tool_and_bad_json_run_nothing() -> None:
    bad = {"id": "x", "type": "function", "function": {"name": "press_keys", "arguments": "{oops"}}
    model = ScriptedModel(reply(call("run_shell", command="ls")), reply(bad), say("No."))
    outcome, backend, _ = run(model)
    assert backend.changes() == [] and outcome.ok is False


def test_step_limit() -> None:
    model = ScriptedModel(*[reply(call("press_keys", keys="cmd+n")) for _ in range(10)])
    outcome, backend, _ = run(model, config=Config(agent_max_tool_calls=3))
    assert len(backend.calls_to("press")) == 3
    assert outcome.ok is False and "steps" in outcome.message


def test_time_limit() -> None:
    model = ScriptedModel(reply(call("list_menu")), say("late"))
    outcome, _, _ = run(model, config=Config(agent_command_timeout_s=0.000001))
    assert outcome.ok is False and "too long" in outcome.message


def test_model_that_never_answers_times_out() -> None:
    release = threading.Event()
    model = ScriptedModel(say("late"))
    model.hook = lambda: release.wait(5)
    outcome, _, _ = run(model, config=Config(agent_request_timeout_s=0.1))
    release.set()
    assert outcome.ok is False and "too long" in outcome.message


def test_model_error() -> None:
    model = ScriptedModel()
    model.error = ModelError("Could not reach the model.")
    outcome, _, _ = run(model)
    assert (outcome.ok, outcome.message) == (False, "Could not reach the model.")


@pytest.mark.parametrize("finish_reason", ["length", "content_filter"])
def test_cut_off_or_refused_reply_runs_nothing(finish_reason: str) -> None:
    message = reply(call("press_keys", keys="cmd+n"))
    model = ScriptedModel(message)
    model.finish_reason = finish_reason
    outcome, backend, _ = run(model)
    assert backend.changes() == [] and outcome.ok is False


def test_cancel_between_steps_runs_nothing_more() -> None:
    token = CancelToken()
    model = ScriptedModel(reply(call("press_keys", keys="cmd+n")), say("done"))
    backend = FakeBackend(front=NOTES)
    actions = AgentActions(backend, Executor(backend, FakeClock(), Config()), (NOTES,))
    outcome = Agent(model, Config()).run(
        "do it", actions, token,
        thinking=lambda: True,
        starting=lambda name, phrase: not token.cancel(),
    )
    assert outcome is None and backend.changes() == []


def test_cancel_while_waiting_for_the_model_returns_at_once() -> None:
    token, release = CancelToken(), threading.Event()
    model = ScriptedModel(reply(call("press_keys", keys="cmd+n")))

    def hook() -> None:
        token.cancel()
        release.wait(5)

    model.hook = hook
    outcome, backend, _ = run(model, token=token)
    release.set()
    assert outcome is None and backend.changes() == []


def test_long_final_message_is_shortened() -> None:
    outcome, _, _ = run(ScriptedModel(say("y" * 1000)))
    assert len(outcome.message) <= 200


def test_tool_arguments_are_valid_json_in_the_helper() -> None:
    assert json.loads(call("press_keys", keys="a")["function"]["arguments"]) == {"keys": "a"}
