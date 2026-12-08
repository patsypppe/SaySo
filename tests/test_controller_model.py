"""Wording the rules router does not know goes to the agent."""

import json
import threading
from pathlib import Path

from sayso.brain.agent import Agent
from sayso.brain.model_client import ModelError
from sayso.controller import State
from sayso.storage.config import Config
from sayso.voice.hotkey import HotkeySignal
from tests.fakes import FakeBackend, RecordingProvider, ScriptedModel, call, reply, say
from tests.rig import NOTES, Rig, make_rig

SENTINEL = "sentinelwords"


def build(tmp_path: Path, words: str, model: ScriptedModel, **options: object) -> Rig:
    backend = options.get("backend") or FakeBackend(front=NOTES)
    return make_rig(
        tmp_path,
        provider=RecordingProvider(words),
        backend=backend,
        agent=Agent(model, Config()),
    )


def run(tmp_path: Path, words: str, model: ScriptedModel, **options: object) -> Rig:
    rig = build(tmp_path, words, model, **options)
    rig.hold(1.0)
    rig.background.run_pending()
    rig.actions.run_pending()
    return rig


def texts(rig: Rig, kind: str) -> list[str]:
    return [update.text for update in rig.ui.updates if update.kind == kind]


def done(message: str, ok: bool = True) -> dict[str, object]:
    return call("finish", message=message, ok=ok)


def test_other_wording_runs_the_agent_steps(tmp_path: Path) -> None:
    model = ScriptedModel(reply(call("press_keys", keys="cmd+n"), done("Made a note.")))
    rig = run(tmp_path, "start me a fresh note", model)
    assert model.requests[0][1]["content"] == "start me a fresh note"
    assert rig.backend.changes() == ["press"]
    assert texts(rig, "result") == ["Made a note."]
    states = [(u.state, u.text) for u in rig.ui.updates if u.kind == "state"]
    assert (State.THINKING, "") in states and (State.EXECUTING, "press cmd+n") in states
    events = {e["event"]: e for e in rig.events()}
    assert events["action_start"]["action"] == "press_keys"
    assert events["agent_done"]["status"] == "ok"


def test_exact_commands_never_ask_the_model(tmp_path: Path) -> None:
    model = ScriptedModel()
    run(tmp_path, "open notes", model)
    assert model.requests == []


def test_unsupported_never_asks_the_model(tmp_path: Path) -> None:
    model = ScriptedModel()
    run(tmp_path, "quit finder", model)
    assert model.requests == []


def test_model_giving_up_is_a_notice(tmp_path: Path) -> None:
    rig = run(tmp_path, "email someone", ScriptedModel(reply(done("I can't do that.", False))))
    assert rig.backend.calls == []
    assert texts(rig, "notice") == ['"email someone": I can\'t do that.']


def test_model_error_is_shown(tmp_path: Path) -> None:
    model = ScriptedModel()
    model.error = ModelError("Could not reach the model.")
    rig = run(tmp_path, "do the thing", model)
    assert texts(rig, "notice") == ['"do the thing": Could not reach the model.']
    assert rig.controller.state is State.IDLE


def test_new_press_abandons_a_slow_model_call_at_once(tmp_path: Path) -> None:
    release = threading.Event()
    model = ScriptedModel(reply(call("press_keys", keys="cmd+n")))
    rig = build(tmp_path, "slow words", model)

    def slow() -> None:
        rig.controller.on_signal(HotkeySignal.PRESS)
        release.wait(5)

    model.hook = slow
    rig.hold(1.0)
    rig.background.run_pending()
    finished = threading.Event()
    worker = threading.Thread(target=lambda: (rig.actions.run_pending(), finished.set()))
    worker.start()
    assert finished.wait(2), "the action thread waited for the abandoned model call"
    release.set()
    worker.join()
    assert rig.backend.calls == []
    assert rig.controller.state is State.LISTENING
    assert "Stopped. Nothing had run yet." in texts(rig, "notice")


def test_press_between_steps_stops_and_says_what_was_sent(tmp_path: Path) -> None:
    model = ScriptedModel(reply(call("press_keys", keys="cmd+n")), say("never"))
    rig = build(tmp_path, "make a note", model)
    replies = []
    model.hook = lambda: replies.append(1) or (
        len(replies) == 2 and rig.controller.on_signal(HotkeySignal.PRESS)
    )
    rig.hold(1.0)
    rig.background.run_pending()
    rig.actions.run_pending()
    assert "Stopped. Already sent: press cmd+n." in texts(rig, "notice")
    assert texts(rig, "result") == []


def test_words_typed_text_and_screen_content_never_reach_the_log(tmp_path: Path) -> None:
    model = ScriptedModel(
        reply(call("type_text", text=SENTINEL), call(SENTINEL)),
        say(SENTINEL),
    )
    rig = run(tmp_path, f"please write {SENTINEL} for me", model)
    assert SENTINEL not in rig.log_path.read_text(encoding="utf-8")


def test_a_failed_run_logs_why_in_a_short_code_never_in_words(tmp_path: Path) -> None:
    rig = run(tmp_path, "email someone", ScriptedModel(reply(done("I can't do that.", False))))
    done_event = next(e for e in rig.events() if e["event"] == "agent_done")
    assert done_event["status"] == "failed" and done_event["reason"] == "gave_up"
    assert "someone" not in json.dumps(rig.events())


def test_a_good_run_logs_no_reason(tmp_path: Path) -> None:
    rig = run(tmp_path, "start me a fresh note", ScriptedModel(reply(call("press_keys", keys="cmd+n"), done("Made a note."))))
    assert "reason" not in next(e for e in rig.events() if e["event"] == "agent_done")


def test_each_assistant_step_logs_its_result_as_a_short_code(tmp_path: Path) -> None:
    model = ScriptedModel(reply(call("press_keys", keys="cmd+n"), done("Made a note.")))
    rig = run(tmp_path, "start me a fresh note", model)
    results = [e for e in rig.events() if e["event"] == "action_result" and e.get("action") == "press_keys"]
    assert [e["status"] for e in results] == ["ok"]
