"""Tap to start listening, tap to stop; each pause runs what was said."""

import json
from pathlib import Path

import pytest

from sayso.controller import State
from sayso.storage.config import Config, load_config
from sayso.voice.hotkey import HotkeySignal
from sayso.voice.stt_base import SpeechError
from tests.fakes import RecordingProvider
from tests.rig import Rig, make_rig

STOPPED = "Stopped listening."


def build(tmp_path: Path, words: str = "open notes", **options: object) -> Rig:
    return make_rig(tmp_path, config=Config(), provider=RecordingProvider(words, **options))


def tap(rig: Rig) -> None:
    rig.controller.on_signal(HotkeySignal.PRESS)
    rig.controller.on_signal(HotkeySignal.RELEASE)


def speak(rig: Rig, text: str = "open notes") -> None:
    rig.audio.emit()
    rig.provider.on_interim(rig.provider.started[-1], text)


def wait(rig: Rig, seconds: float) -> None:
    rig.clock.sleep(seconds)
    rig.controller.tick()


def finalize(rig: Rig) -> None:
    wait(rig, rig.config.audio_tail_ms / 1000)
    rig.background.run_pending()


def pause(rig: Rig) -> None:
    wait(rig, rig.config.pause_s)
    finalize(rig)


def notices(rig: Rig) -> list[str]:
    return [update.text for update in rig.ui.updates if update.kind == "notice"]


def test_toggle_is_the_default() -> None:
    assert Config().listen_mode == "toggle" and Config().pause_s == 1.5


def test_one_tap_keeps_listening_after_the_key_is_let_go(tmp_path: Path) -> None:
    rig = build(tmp_path)
    tap(rig)
    wait(rig, 5)
    assert rig.controller.state is State.LISTENING and rig.audio.open


def test_a_pause_runs_the_words_and_listens_again(tmp_path: Path) -> None:
    rig = build(tmp_path)
    tap(rig)
    speak(rig)
    pause(rig)
    rig.actions.run_pending()
    assert rig.backend.changes()
    assert rig.controller.state is State.LISTENING and rig.audio.starts == 2


def test_the_result_stays_on_screen_while_listening_again(tmp_path: Path) -> None:
    rig = build(tmp_path)
    tap(rig)
    speak(rig)
    pause(rig)
    rig.actions.run_pending()
    result = [u.text for u in rig.ui.updates if u.kind == "result"][-1]
    speak_nothing = rig.ui.updates[-1]
    assert speak_nothing.state is State.LISTENING and speak_nothing.text == result


def test_new_words_put_off_the_pause_but_repeats_do_not(tmp_path: Path) -> None:
    rig = build(tmp_path)
    tap(rig)
    speak(rig, "open")
    wait(rig, 1.0)
    speak(rig, "open notes")
    wait(rig, 1.0)
    assert rig.controller.state is State.LISTENING and rig.audio.open
    speak(rig, "open notes")
    pause_left = rig.config.pause_s - 1.0
    wait(rig, pause_left)
    finalize(rig)
    assert rig.provider.finished == 1


def test_a_second_tap_runs_what_was_said_and_stops(tmp_path: Path) -> None:
    rig = build(tmp_path)
    tap(rig)
    speak(rig)
    tap(rig)
    finalize(rig)
    rig.actions.run_pending()
    assert rig.backend.changes()
    assert rig.controller.state is State.IDLE and not rig.audio.open and rig.audio.starts == 1


def test_a_second_tap_in_silence_just_stops(tmp_path: Path) -> None:
    rig = build(tmp_path, "")
    tap(rig)
    rig.audio.emit()
    tap(rig)
    finalize(rig)
    rig.actions.run_pending()
    assert rig.backend.changes() == [] and notices(rig) == [STOPPED]
    assert rig.controller.state is State.IDLE and not rig.audio.open


def test_it_turns_itself_off_after_a_long_silence(tmp_path: Path) -> None:
    rig = build(tmp_path)
    tap(rig)
    rig.audio.emit()
    wait(rig, rig.config.max_recording_s)
    assert rig.controller.state is State.IDLE and not rig.audio.open
    assert notices(rig) == [STOPPED]


def test_noise_that_turns_out_to_be_nothing_keeps_listening(tmp_path: Path) -> None:
    rig = build(tmp_path, "")
    tap(rig)
    speak(rig, "um")
    pause(rig)
    assert rig.controller.state is State.LISTENING and notices(rig) == []


def test_a_tap_while_a_command_runs_stops_everything(tmp_path: Path) -> None:
    rig = build(tmp_path)
    tap(rig)
    speak(rig)
    pause(rig)
    tap(rig)
    rig.actions.run_pending()
    assert rig.backend.changes() == []
    assert rig.controller.state is State.IDLE and rig.audio.starts == 1


@pytest.mark.parametrize("when", ["listening", "running"])
def test_sleep_or_lock_ends_listening(tmp_path: Path, when: str) -> None:
    rig = build(tmp_path)
    tap(rig)
    if when == "running":
        speak(rig)
        pause(rig)
    rig.controller.on_signal(HotkeySignal.CANCEL)
    rig.actions.run_pending()
    assert rig.controller.state is State.IDLE and not rig.audio.open and rig.audio.starts == 1


def test_a_speech_failure_ends_listening(tmp_path: Path) -> None:
    rig = build(tmp_path, error=SpeechError("broken"))
    tap(rig)
    speak(rig)
    pause(rig)
    assert rig.controller.state is State.IDLE and not rig.audio.open and rig.audio.starts == 1


def test_it_can_be_started_again_after_stopping(tmp_path: Path) -> None:
    rig = build(tmp_path, "")
    tap(rig)
    tap(rig)
    finalize(rig)
    tap(rig)
    assert rig.controller.state is State.LISTENING and rig.audio.starts == 2


@pytest.mark.parametrize(
    "bad", [{"listen_mode": "always"}, {"listen_mode": 1}, {"pause_s": 0}]
)
def test_config_rejects_bad_listening_settings(tmp_path: Path, bad: dict[str, object]) -> None:
    path = tmp_path / "config.json"
    path.write_text(json.dumps(bad), encoding="utf-8")
    result = load_config(path)
    assert result.warning is not None and result.config == Config()


def test_words_that_come_back_empty_are_not_dropped_silently(tmp_path: Path) -> None:
    rig = build(tmp_path, "")
    tap(rig)
    speak(rig, "open notes")
    pause(rig)
    last = rig.ui.updates[-1]
    assert last.state is State.LISTENING and "again" in last.text
