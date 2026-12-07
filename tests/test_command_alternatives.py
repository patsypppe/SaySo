"""When the words mean nothing but one other hearing is an easy fixed command."""

from pathlib import Path

import pytest

from sayso.brain.agent import Agent
from sayso.storage.config import Config
from sayso.voice.heard import Heard
from tests.fakes import RecordingProvider, ScriptedModel, say
from tests.rig import Rig, make_rig


def spoken(tmp_path: Path, heard: Heard, agent: Agent | None = None) -> Rig:
    rig = make_rig(tmp_path, provider=RecordingProvider(heard), agent=agent)
    rig.hold()
    rig.background.run_pending()
    rig.actions.run_pending()
    return rig


def shown(rig: Rig) -> str:
    return " ".join(update.text for update in rig.ui.updates)


def event(rig: Rig, name: str) -> dict[str, object]:
    return next(item for item in rig.events() if item["event"] == name)


def test_the_other_hearing_is_used_and_said(tmp_path: Path) -> None:
    rig = spoken(tmp_path, Heard("open nodes", ("open Notes",), confidence=0.314))
    assert [name for name, _ in rig.backend.calls] == ["activate", "show_window"]
    assert '(heard "open nodes")' in shown(rig)
    assert event(rig, "route")["status"] == "matched_alternative"
    final = event(rig, "final")
    assert (final["alternatives"], final["confidence"]) == (1, 0.31)
    assert final["tuned"] is False and final["lang"] == "en-us"
    assert "nodes" not in rig.log_path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "other",
    ["quit Notes", "type hello", "search Google for notes", "close tab in Chrome", "nothing here"],
)
def test_only_easy_to_undo_commands_come_from_another_hearing(tmp_path: Path, other: str) -> None:
    rig = spoken(tmp_path, Heard("open zebra", (other,)))
    assert rig.backend.calls == []


def test_two_different_readings_are_not_guessed_between(tmp_path: Path) -> None:
    rig = spoken(tmp_path, Heard("open zebra", ("open Notes", "open Finder")))
    assert rig.backend.calls == []


def test_words_that_already_match_keep_their_own_meaning(tmp_path: Path) -> None:
    rig = spoken(tmp_path, Heard("open Finder", ("open Notes",)))
    assert event(rig, "route")["status"] == "matched"
    assert "Finder" in shown(rig) and "heard" not in shown(rig)


def test_the_assistant_gets_the_speech_notes(tmp_path: Path) -> None:
    model = ScriptedModel(say("Done nothing."))
    spoken(
        tmp_path,
        Heard("make it bigger", ("make it vigour",), marked="make it, bigger"),
        agent=Agent(model, Config()),
    )
    system = model.requests[0][0]["content"]
    assert '- Other hearings: "make it vigour"' in system
    assert '- Pauses heard as: "make it, bigger"' in system
    assert model.requests[0][1] == {"role": "user", "content": "make it bigger"}
