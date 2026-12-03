"""Wording the rules router does not know goes to the model."""

import threading
from pathlib import Path

from sayso.brain.model_client import ModelError
from sayso.brain.rephrase import Rephraser
from sayso.controller import State
from sayso.voice.hotkey import HotkeySignal
from tests.fakes import FakeBackend, RecordingProvider
from tests.rig import NOTES, Rig, make_rig

SENTINEL = "sentinelwords"


class FakeModel:
    def __init__(self, reply: str = "NONE", error: Exception | None = None) -> None:
        self.reply = reply
        self.error = error
        self.asked: list[str] = []
        self.hook = lambda: None

    def ask(self, system: str, user: str) -> str:
        self.asked.append(user)
        self.hook()
        if self.error:
            raise self.error
        return self.reply


def run(tmp_path: Path, words: str, model: FakeModel, backend: FakeBackend | None = None) -> Rig:
    rig = make_rig(
        tmp_path,
        provider=RecordingProvider(words),
        backend=backend,
        rephraser=Rephraser(model),
    )
    rig.hold(1.0)
    rig.background.run_pending()
    rig.actions.run_pending()
    return rig


def texts(rig: Rig, kind: str) -> list[str]:
    return [update.text for update in rig.ui.updates if update.kind == kind]


def test_other_wording_runs_the_command_the_model_names(tmp_path: Path) -> None:
    model = FakeModel("open notes")
    rig = run(tmp_path, "fire up my notes thing", model)
    assert model.asked == ["fire up my notes thing"]
    assert rig.backend.changes() == ["activate"]
    assert texts(rig, "result") == ["Opened Notes."]
    states = [u.state for u in rig.ui.updates if u.kind == "state"]
    assert State.THINKING in states
    assert [e["status"] for e in rig.events() if e["event"] == "rephrase"] == ["matched"]


def test_exact_commands_never_ask_the_model(tmp_path: Path) -> None:
    model = FakeModel("quit notes")
    run(tmp_path, "open notes", model)
    assert model.asked == []


def test_ambiguous_and_unsupported_never_ask_the_model(tmp_path: Path) -> None:
    model = FakeModel("open notes")
    run(tmp_path, "quit finder", model)
    run(tmp_path, "next tab", model, FakeBackend(front=NOTES))
    assert model.asked == []


def test_model_saying_none_runs_nothing(tmp_path: Path) -> None:
    rig = run(tmp_path, "email my professor", FakeModel("NONE"))
    assert rig.backend.calls == []
    assert texts(rig, "notice") == [
        '"email my professor": That is not something SaySo can do yet.'
    ]


def test_model_cannot_make_sayso_type(tmp_path: Path) -> None:
    rig = run(tmp_path, "write a rude message", FakeModel("type you are rude"))
    assert rig.backend.calls == []


def test_model_error_is_shown(tmp_path: Path) -> None:
    rig = run(tmp_path, "do the thing", FakeModel(error=ModelError("Could not reach the model.")))
    assert texts(rig, "notice") == ['"do the thing": Could not reach the model.']
    assert rig.controller.state is State.IDLE


def test_unexpected_model_failure_returns_to_idle_without_details(tmp_path: Path) -> None:
    rig = run(tmp_path, "do the thing", FakeModel(error=RuntimeError(SENTINEL)))
    assert rig.controller.state is State.IDLE
    assert all(SENTINEL not in update.text for update in rig.ui.updates)
    assert SENTINEL not in rig.log_path.read_text(encoding="utf-8")


def test_new_press_abandons_a_slow_model_call_at_once(tmp_path: Path) -> None:
    release = threading.Event()
    model = FakeModel("open notes")
    rig = make_rig(
        tmp_path, provider=RecordingProvider("slow words"), rephraser=Rephraser(model)
    )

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


def test_model_that_never_answers_times_out(tmp_path: Path) -> None:
    from sayso.storage.config import Config

    release = threading.Event()
    model = FakeModel("open notes")
    model.hook = lambda: release.wait(5)
    rig = make_rig(
        tmp_path,
        provider=RecordingProvider("slow words"),
        rephraser=Rephraser(model),
        config=Config(agent_request_timeout_s=0.1),
    )
    rig.hold(1.0)
    rig.background.run_pending()
    rig.actions.run_pending()
    release.set()
    assert texts(rig, "notice") == ['"slow words": The model took too long.']


def test_model_words_never_reach_the_log(tmp_path: Path) -> None:
    rig = run(tmp_path, SENTINEL, FakeModel(f"search google for {SENTINEL}"))
    assert SENTINEL not in rig.log_path.read_text(encoding="utf-8")
