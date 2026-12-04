"""Opt-in test records say what SaySo did; the event log never holds spoken words."""

import json
from pathlib import Path

from sayso.brain.agent import Agent
from sayso.storage.config import Config
from sayso.storage.transcripts import TranscriptStore
from sayso.voice.hotkey import HotkeySignal
from tests.fakes import FakeBackend, RecordingProvider, ScriptedModel, call, reply
from tests.rig import NOTES, Rig, make_rig


def records(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def say(rig: Rig, words: str) -> None:
    rig.provider.text = words
    rig.hold()
    rig.background.run_pending()
    rig.actions.run_pending()


def rig_with_store(tmp_path: Path, *replies: dict, on: bool = True) -> Rig:
    agent = Agent(ScriptedModel(*replies), Config()) if replies else None
    return make_rig(
        tmp_path, backend=FakeBackend(front=NOTES, running=[NOTES]), agent=agent,
        transcripts=TranscriptStore(tmp_path / "t.jsonl", lambda: on), provider=RecordingProvider(),
    )


def test_a_fixed_command_records_its_route_and_step_names(tmp_path: Path) -> None:
    rig = rig_with_store(tmp_path)
    say(rig, "open notes")
    (record,) = records(tmp_path / "t.jsonl")
    assert record["v"] == 2 and record["heard"] == "open notes" and record["at"].endswith("Z")
    assert record["route"] == "matched" and record["did"] == ["open_app"]
    assert record["result"] == "ok" and record["mode"] == "hold"
    assert record["front_app"] == "com.apple.Notes"


def test_an_assistant_command_records_tool_names_never_what_was_typed(tmp_path: Path) -> None:
    rig = rig_with_store(
        tmp_path,
        reply(call("type_text", text="private reply text"), call("finish", message="Done.", ok=True)),
    )
    say(rig, "put my greeting there")
    (record,) = records(tmp_path / "t.jsonl")
    assert record["route"] == "no_match" and record["did"] == ["type_text"]
    assert "private reply text" not in json.dumps(record)


def test_a_command_stopped_by_a_new_press_still_has_its_line(tmp_path: Path) -> None:
    rig = rig_with_store(tmp_path)
    rig.provider.text = "open notes"
    rig.hold()
    rig.background.run_pending()
    rig.controller.on_signal(HotkeySignal.PRESS)  # before the action thread ran it
    (record,) = records(tmp_path / "t.jsonl")
    assert record["heard"] == "open notes" and record["result"] == "stopped"


def test_nothing_is_written_when_the_switch_is_off(tmp_path: Path) -> None:
    rig = rig_with_store(tmp_path, on=False)
    say(rig, "open notes")
    assert not (tmp_path / "t.jsonl").exists()


def test_the_event_log_holds_no_spoken_words(tmp_path: Path) -> None:
    rig = rig_with_store(
        tmp_path, reply(call("finish", message="Which zebraword?", ok=False)),
    )
    for words in ("open cloud zebraword", "type my zebraword", "quit zebraword"):
        say(rig, words)
    text = rig.log_path.read_text(encoding="utf-8")
    assert "zebraword" not in text and "cloud" not in text
