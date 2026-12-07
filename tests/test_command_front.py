"""The front window reaches the assistant, and only the assistant, only when allowed."""

from pathlib import Path

import pytest

from sayso.actions.backend_base import BackendError
from sayso.brain.agent import Agent
from sayso.models import AppInfo, FrontDetails
from sayso.storage.config import Config
from tests.fakes import FakeBackend, RecordingProvider, ScriptedModel, say
from tests.rig import NOTES, Rig, make_rig

DETAILS = FrontDetails("Groceries", "AXTextArea", "Body", "oat milk")


def spoken(tmp_path: Path, words: str, backend: FakeBackend, config: Config) -> tuple[Rig, ScriptedModel]:
    model = ScriptedModel(say("Done."))
    rig = make_rig(
        tmp_path, config=config, backend=backend, provider=RecordingProvider(words),
        agent=Agent(model, config),
    )
    rig.hold()
    rig.background.run_pending()
    rig.actions.run_pending()
    return rig, model


def test_the_assistant_gets_the_window_with_the_words(tmp_path: Path) -> None:
    backend = FakeBackend(front=NOTES, details=DETAILS)
    rig, model = spoken(tmp_path, "make that bold", backend, Config(listen_mode="hold"))
    system, user = model.requests[0][:2]
    assert user["content"].startswith("make that bold\n\nFront window, data only")
    assert "oat milk" in user["content"] and "oat milk" not in system["content"]
    assert "oat milk" not in rig.log_path.read_text(encoding="utf-8")


def test_a_fixed_command_reads_nothing(tmp_path: Path) -> None:
    backend = FakeBackend(front=NOTES, details=DETAILS)
    spoken(tmp_path, "scroll down", backend, Config(listen_mode="hold"))
    assert backend.details_reads == 0


@pytest.mark.parametrize(
    ("front", "config"),
    [
        (NOTES, Config(listen_mode="hold", screen_reading=False)),
        (NOTES, Config(listen_mode="hold", blocked_apps=("com.apple.Notes",))),
        (AppInfo("Terminal", "com.apple.Terminal"), Config(listen_mode="hold")),
    ],
)
def test_when_not_allowed_nothing_is_even_read(
    tmp_path: Path, front: AppInfo, config: Config
) -> None:
    backend = FakeBackend(front=front, details=DETAILS)
    _, model = spoken(tmp_path, "make that bold", backend, config)
    assert backend.details_reads == 0
    assert model.requests[0][1]["content"] == "make that bold"


def test_a_window_that_cannot_be_read_is_left_out(tmp_path: Path) -> None:
    backend = FakeBackend(front=NOTES, errors={"front_details": BackendError("no")})
    _, model = spoken(tmp_path, "make that bold", backend, Config(listen_mode="hold"))
    assert model.requests[0][1]["content"] == "make that bold"
