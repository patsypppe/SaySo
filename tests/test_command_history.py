"""Each command is remembered with its cost; words that may be secret are not."""

from pathlib import Path

import pytest

from sayso.brain.agent import Agent
from sayso.storage.config import Config
from sayso.storage.history import HistoryStore, UsageMeter
from tests.fakes import FakeBackend, RecordingProvider, ScriptedModel, call, reply, say
from tests.rig import NOTES, Rig, make_rig

HIDDEN = "(words not saved)"


class Counting(ScriptedModel):
    """Uses up tokens like the real client does."""

    def __init__(self, meter: UsageMeter, *replies: dict[str, object]) -> None:
        super().__init__(*replies)
        self._meter = meter

    def chat(self, messages, tools):  # type: ignore[no-untyped-def]
        self._meter.add(2000, 100)
        return super().chat(messages, tools)


def spoken(
    tmp_path: Path, words: str, *replies: dict[str, object], backend: FakeBackend | None = None
) -> tuple[Rig, HistoryStore]:
    meter = UsageMeter(tmp_path / "usage.json", lambda: "2026-12-04")
    history = HistoryStore(tmp_path / "history.json", lambda: True)
    config = Config(listen_mode="hold")
    agent = Agent(Counting(meter, *replies), config) if replies else None
    rig = make_rig(
        tmp_path, config=config, provider=RecordingProvider(words), agent=agent,
        backend=backend, history=history, meter=meter,
    )
    rig.hold()
    rig.background.run_pending()
    rig.actions.run_pending()
    return rig, history


def test_a_fixed_command_is_remembered_and_costs_nothing(tmp_path: Path) -> None:
    rig, history = spoken(tmp_path, "open notes")
    (entry,) = history.entries()
    assert (entry["heard"], entry["result"], entry["tokens"]) == ("open notes", "ok", 0)
    assert entry["steps"] == ["open_app"]
    assert not any("tokens" in update.text for update in rig.ui.updates)


def test_an_assistant_command_shows_what_it_cost(tmp_path: Path) -> None:
    rig, history = spoken(tmp_path, "make it bigger", say("Nothing to change."))
    assert history.entries()[0]["tokens"] == 2100
    assert any(update.text.endswith("(2,100 tokens)") for update in rig.ui.updates)


def test_the_models_reply_is_not_written_down(tmp_path: Path) -> None:
    spoken(tmp_path, "what is on screen", say("Your balance is zebraword."))
    assert "zebraword" not in (tmp_path / "history.json").read_text(encoding="utf-8")


def test_typing_that_worked_is_remembered(tmp_path: Path) -> None:
    from sayso.models import FocusedField

    backend = FakeBackend(front=NOTES, field=FocusedField("AXTextArea", "", True))
    _, history = spoken(tmp_path, "type hello there", backend=backend)
    assert history.entries()[0]["heard"] == "type hello there"


@pytest.mark.parametrize("backend", [FakeBackend(front=NOTES), FakeBackend(front=NOTES, secure=True)])
def test_words_that_could_not_be_typed_are_not_kept(tmp_path: Path, backend: FakeBackend) -> None:
    _, history = spoken(tmp_path, "type hunter2", backend=backend)
    assert history.entries()[0]["heard"] == HIDDEN
    assert "hunter2" not in (tmp_path / "history.json").read_text(encoding="utf-8")


def test_nothing_said_during_password_entry_is_kept(tmp_path: Path) -> None:
    _, history = spoken(tmp_path, "open notes", backend=FakeBackend(secure=True))
    assert history.entries()[0]["heard"] == HIDDEN


def test_the_assistant_failing_to_type_hides_the_words(tmp_path: Path) -> None:
    _, history = spoken(
        tmp_path,
        "put hunter2 in the box",
        reply(call("type_text", text="hunter2")),
        say("Could not."),
        backend=FakeBackend(front=NOTES),
    )
    assert history.entries()[0]["heard"] == HIDDEN
