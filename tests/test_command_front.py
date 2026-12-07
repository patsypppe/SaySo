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


CODE = AppInfo("Visual Studio Code", "com.microsoft.VSCode")


def _controls():
    from sayso.models import ScreenElement

    return (
        ScreenElement("AXButton", "Explorer", "", handle="h1"),
        ScreenElement("AXTextField", "Search", "", handle="h2"),
    )


def test_the_assistant_is_told_the_file_and_project(tmp_path: Path) -> None:
    backend = FakeBackend(
        front=CODE, details=FrontDetails("keys.py — SaySo", controls=_controls())
    )
    _, model = spoken(tmp_path, "what file am I in", backend, Config(listen_mode="hold"))
    user = model.requests[0][1]["content"]
    assert 'working on file "keys.py" in project "SaySo"' in user
    assert '[1] button "Explorer"' in user and '[2] textfield "Search"' in user


def test_front_read_is_logged_once_with_codes_and_counts_only(tmp_path: Path) -> None:
    backend = FakeBackend(
        front=CODE, details=FrontDetails("keys.py — SaySo", controls=_controls())
    )
    rig, _ = spoken(tmp_path, "what file am I in", backend, Config(listen_mode="hold"))
    reads = [e for e in rig.events() if e["event"] == "front_read"]
    assert len(reads) == 1
    assert (reads[0]["status"], reads[0]["kind"], reads[0]["count"]) == ("read", "editor", 2)
    text = rig.log_path.read_text(encoding="utf-8")
    assert "keys.py" not in text and "SaySo" not in text and "Explorer" not in text


def test_a_fixed_command_logs_no_front_read(tmp_path: Path) -> None:
    backend = FakeBackend(front=CODE, details=FrontDetails("keys.py — SaySo"))
    rig, _ = spoken(tmp_path, "scroll down", backend, Config(listen_mode="hold"))
    assert [e for e in rig.events() if e["event"] == "front_read"] == []
    assert backend.outline_reads == 0


def test_a_key_file_window_sends_the_title_and_nothing_else(tmp_path: Path) -> None:
    backend = FakeBackend(
        front=CODE,
        details=FrontDetails(".env — SaySo", "AXTextArea", "Editor", "TOKEN=abc", controls=_controls()),
    )
    rig, model = spoken(tmp_path, "what is in this", backend, Config(listen_mode="hold"))
    user = model.requests[0][1]["content"]
    assert "TOKEN=abc" not in user and "Explorer" not in user and '".env — SaySo"' in user
    reads = [e for e in rig.events() if e["event"] == "front_read"]
    assert reads[0]["status"] == "secret"


def test_nothing_is_read_in_a_terminal_and_the_log_says_why(tmp_path: Path) -> None:
    backend = FakeBackend(
        front=AppInfo("Terminal", "com.apple.Terminal"), details=FrontDetails("zsh")
    )
    rig, _ = spoken(tmp_path, "make that bold", backend, Config(listen_mode="hold"))
    assert [e["status"] for e in rig.events() if e["event"] == "front_read"] == ["terminal"]
    assert backend.details_reads == 0
