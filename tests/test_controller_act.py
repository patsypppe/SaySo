"""Routing and running a command after release, and stopping it."""

from collections.abc import Callable
from pathlib import Path

import pytest

from sayso.command import context_from
from sayso.controller import State
from sayso.storage.config import Config
from sayso.models import AppInfo, FocusedField
from sayso.voice.hotkey import HotkeySignal
from tests.fakes import FakeBackend, RecordingProvider
from tests.rig import CHROME, NOTES, Rig, make_rig

SENTINEL = "sentinelwords"


def texts(rig: Rig, kind: str) -> list[str]:
    return [update.text for update in rig.ui.updates if update.kind == kind]


def say(tmp_path: Path, words: str, backend: FakeBackend | None = None) -> Rig:
    rig = make_rig(tmp_path, provider=RecordingProvider(words), backend=backend)
    rig.hold(1.0)
    rig.background.run_pending()
    return rig


class HookBackend(FakeBackend):
    """Calls `hook` when activate() runs, to act in the middle of a command."""

    hook: Callable[[], None] = staticmethod(lambda: None)

    def activate(self, app: AppInfo) -> None:
        super().activate(app)
        self.hook()


def test_matched_command_runs_after_release_and_shows_result(tmp_path: Path) -> None:
    rig = say(tmp_path, "open notes")
    assert rig.controller.state is State.ROUTING
    rig.actions.run_pending()
    assert rig.backend.changes() == ["activate", "show_window"]
    assert texts(rig, "result") == ["Opened Notes."]
    assert rig.controller.state is State.IDLE
    states = [u.state for u in rig.ui.updates if u.kind == "state"]
    assert states[-3:] == [State.ROUTING, State.EXECUTING, State.IDLE]


def test_log_has_route_and_action_events(tmp_path: Path) -> None:
    rig = say(tmp_path, "open notes")
    rig.clock.sleep(0.1)
    rig.actions.run_pending()
    events = {event["event"]: event for event in rig.events()}
    assert events["route"]["status"] == "matched"
    assert events["action_start"]["action"] == "open_app"
    assert events["action_start"]["duration_ms"] >= 250  # tail plus the wait
    assert events["action_result"]["status"] == "verified"


def test_nothing_runs_before_release(tmp_path: Path) -> None:
    rig = make_rig(tmp_path, provider=RecordingProvider("open notes"))
    rig.controller.on_signal(HotkeySignal.PRESS)
    rig.audio.emit()
    rig.provider.on_interim("req1", "open notes")
    rig.clock.sleep(1.0)
    rig.controller.tick()
    assert rig.actions.pending == [] and rig.backend.calls == []


def test_no_match_shows_not_supported_yet_and_runs_nothing(tmp_path: Path) -> None:
    rig = say(tmp_path, "make me a sandwich")
    rig.actions.run_pending()
    assert texts(rig, "notice") == [
        '"make me a sandwich": Not supported yet. Only the fixed commands work so far.'
    ]
    assert rig.backend.calls == [] and rig.controller.state is State.IDLE


@pytest.mark.parametrize(("words", "part"), [("next tab", "browser"), ("quit finder", "Finder")])
def test_ambiguous_and_unsupported_show_reason(tmp_path: Path, words: str, part: str) -> None:
    rig = say(tmp_path, words, FakeBackend(front=NOTES))
    rig.actions.run_pending()
    notice = texts(rig, "notice")[0]
    assert notice.startswith(f'"{words}": ') and part in notice
    assert rig.backend.calls == []


def test_failed_action_is_a_notice(tmp_path: Path) -> None:
    rig = say(tmp_path, "quit notes")
    rig.actions.run_pending()
    assert texts(rig, "notice") == ["Notes is not running."]
    assert texts(rig, "result") == []


def test_press_during_routing_runs_nothing(tmp_path: Path) -> None:
    rig = say(tmp_path, "open notes")
    rig.controller.on_signal(HotkeySignal.PRESS)
    assert "Stopped. Nothing had run yet." in texts(rig, "notice")
    rig.actions.run_pending()
    assert rig.backend.calls == []
    assert rig.controller.state is State.LISTENING


def test_press_during_execution_cancels_the_token(tmp_path: Path) -> None:
    backend = HookBackend(front=CHROME, running=[CHROME, NOTES], activate_works=False)
    rig = say(tmp_path, "open notes", backend)
    backend.hook = lambda: rig.controller.on_signal(HotkeySignal.PRESS)
    rig.actions.run_pending()
    assert backend.changes() == ["activate"]  # no force_front after the press
    assert "Stopped. Already sent: open Notes." in texts(rig, "notice")
    assert texts(rig, "result") == []
    assert rig.controller.state is State.LISTENING
    assert "late_result" in [event["event"] for event in rig.events()]


def test_short_press_keeps_the_stopped_message(tmp_path: Path) -> None:
    rig = say(tmp_path, "open notes")
    rig.controller.on_signal(HotkeySignal.PRESS)
    rig.clock.sleep(0.1)
    rig.controller.on_signal(HotkeySignal.RELEASE)
    assert texts(rig, "notice")[-1] == "Stopped. Nothing had run yet."
    assert rig.controller.state is State.IDLE


def test_short_press_when_idle_has_no_old_stopped_message(tmp_path: Path) -> None:
    rig = say(tmp_path, "open notes")
    rig.controller.on_signal(HotkeySignal.PRESS)
    rig.clock.sleep(0.1)
    rig.controller.on_signal(HotkeySignal.RELEASE)
    before = len(texts(rig, "notice"))
    rig.controller.on_signal(HotkeySignal.PRESS)
    rig.clock.sleep(0.1)
    rig.controller.on_signal(HotkeySignal.RELEASE)
    assert len(texts(rig, "notice")) == before


def test_late_action_result_is_dropped(tmp_path: Path) -> None:
    rig = say(tmp_path, "open notes")
    rig.controller.on_signal(HotkeySignal.PRESS)
    rig.actions.run_pending()
    assert texts(rig, "result") == []


def test_speech_timeout_does_not_fire_while_routing_or_executing(tmp_path: Path) -> None:
    backend = HookBackend()
    rig = say(tmp_path, "open notes", backend)
    rig.clock.sleep(30.0)
    rig.controller.tick()
    assert rig.controller.state is State.ROUTING

    def slow_launch() -> None:
        rig.clock.sleep(30.0)
        rig.controller.tick()
        assert rig.controller.state is State.EXECUTING

    backend.hook = slow_launch
    rig.actions.run_pending()
    assert texts(rig, "result") == ["Opened Notes."]
    assert texts(rig, "notice") == []


def test_unexpected_backend_error_returns_to_idle_with_notice(tmp_path: Path) -> None:
    rig = say(tmp_path, "open notes", FakeBackend(errors={"activate": RuntimeError(SENTINEL)}))
    rig.actions.run_pending()
    assert rig.controller.state is State.IDLE
    assert texts(rig, "notice") == ["Something went wrong while doing that."]
    assert SENTINEL not in rig.log_path.read_text(encoding="utf-8")


def test_a_part_that_cannot_be_loaded_says_to_reopen_sayso(tmp_path: Path) -> None:
    """A rebuild replaced the app while it was open: a late import fails (bad local file header)."""
    from zipimport import ZipImportError

    rig = say(tmp_path, "open notes", FakeBackend(errors={"activate": ZipImportError("bad local file header")}))
    rig.actions.run_pending()
    assert texts(rig, "notice") == ["SaySo was updated while it was open. Quit SaySo and open it again."]
    logged = rig.log_path.read_text(encoding="utf-8")
    assert '"kind": "zipimporterror"' in logged and '"code": "' in logged


@pytest.mark.parametrize(
    "words",
    [f"type {SENTINEL}", f"search google for {SENTINEL}", f"open {SENTINEL}", SENTINEL],
)
def test_command_text_never_reaches_the_log(tmp_path: Path, words: str) -> None:
    backend = FakeBackend(front=NOTES, field=FocusedField("AXTextArea", "", True))
    rig = say(tmp_path, words, backend)
    rig.actions.run_pending()
    assert SENTINEL not in rig.log_path.read_text(encoding="utf-8")


def test_executing_update_names_the_step_but_never_typed_text(tmp_path: Path) -> None:
    backend = FakeBackend(front=NOTES, field=FocusedField("AXTextArea", "", True))
    rig = say(tmp_path, f"type {SENTINEL}", backend)
    rig.actions.run_pending()
    executing = [u.text for u in rig.ui.updates if u.state is State.EXECUTING]
    assert executing == ["typing"]


def test_context_merges_installed_and_running_apps() -> None:
    finder = AppInfo("Finder", "com.apple.finder")
    backend = FakeBackend(front=NOTES, running=[finder], default_browser=CHROME)
    context = context_from(Config(), lambda: (NOTES,), backend)()
    assert context.apps == (NOTES, finder)
    assert (context.front_app, context.default_browser) == (NOTES, CHROME)
