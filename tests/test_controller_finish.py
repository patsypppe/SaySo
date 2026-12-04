from pathlib import Path

from sayso.controller import State
from sayso.storage.config import Config
from sayso.voice.hotkey import HotkeySignal
from sayso.voice.stt_base import SpeechError, SpeechTimeout
from tests.fakes import FakeAudioSource, RecordingProvider
from tests.rig import Rig, make_rig

PRESS = HotkeySignal.PRESS
SENTINEL = "SENTINEL-TEXT"


def heard(rig: Rig) -> list[str]:
    return [update.text for update in rig.ui.updates if update.kind == "heard"]


def notices(rig: Rig) -> list[str]:
    return [update.text for update in rig.ui.updates if update.kind == "notice"]


def test_audio_stops_only_after_tail(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.hold(1.0, settle=False)
    assert rig.audio.open
    assert rig.controller.state is State.LISTENING
    rig.clock.sleep(0.149)
    rig.controller.tick()
    assert rig.audio.open
    rig.clock.sleep(0.001)
    rig.controller.tick()
    assert not rig.audio.open
    assert rig.controller.state is State.FINALIZING


def test_audio_during_tail_still_reaches_the_provider(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.hold(1.0, settle=False)
    rig.audio.emit(b"tail")
    assert b"tail" in rig.provider.sent


def test_press_during_tail_cancels_and_starts_new(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.hold(1.0, settle=False)
    rig.controller.on_signal(PRESS)
    assert rig.provider.started == ["req1", "req2"]
    assert rig.audio.stops == 1
    assert rig.audio.open


def test_final_text_is_shown_as_heard(tmp_path: Path) -> None:
    rig = make_rig(tmp_path, provider=RecordingProvider("open claude"))
    rig.hold(1.0)
    rig.background.run_pending()
    assert heard(rig) == ["open claude"]
    assert rig.controller.state is State.ROUTING
    rig.actions.run_pending()
    assert rig.controller.state is State.IDLE


def test_recording_over_max_seconds_is_discarded_with_notice(tmp_path: Path) -> None:
    rig = make_rig(tmp_path, provider=RecordingProvider("never shown"))
    rig.controller.on_signal(PRESS)
    rig.clock.sleep(30.0)
    rig.controller.tick()
    assert rig.controller.state is State.IDLE
    assert not rig.audio.open
    assert rig.provider.aborted == ["req1"]
    assert len(notices(rig)) == 1
    assert "30" in notices(rig)[0]
    rig.controller.on_signal(HotkeySignal.RELEASE)  # the late release does nothing
    assert rig.background.pending == []
    assert heard(rig) == []


def test_recording_just_under_max_seconds_continues(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.controller.on_signal(PRESS)
    rig.clock.sleep(29.9)
    rig.controller.tick()
    assert rig.controller.state is State.LISTENING


def test_no_final_within_speech_timeout_shows_notice_and_nothing_heard(tmp_path: Path) -> None:
    rig = make_rig(tmp_path, provider=RecordingProvider("too late"))
    rig.hold(1.0, settle=False)
    rig.clock.sleep(1.9)
    rig.controller.tick()
    assert rig.controller.state is State.FINALIZING
    rig.clock.sleep(0.1)
    rig.controller.tick()
    assert rig.controller.state is State.IDLE
    assert len(notices(rig)) == 1
    rig.background.run_pending()  # finish() finally returns, too late
    assert heard(rig) == []


def test_empty_final_shows_heard_nothing(tmp_path: Path) -> None:
    rig = make_rig(tmp_path, provider=RecordingProvider(""))
    rig.hold(1.0)
    rig.background.run_pending()
    assert heard(rig) == []
    assert len(notices(rig)) == 1
    assert rig.controller.state is State.IDLE


def test_whitespace_only_final_shows_heard_nothing(tmp_path: Path) -> None:
    rig = make_rig(tmp_path, provider=RecordingProvider("  \n "))
    rig.hold(1.0)
    rig.background.run_pending()
    assert heard(rig) == []
    assert len(notices(rig)) == 1


def test_speech_timeout_error_from_provider_shows_heard_nothing(tmp_path: Path) -> None:
    rig = make_rig(tmp_path, provider=RecordingProvider(error=SpeechTimeout("slow")))
    rig.hold(1.0)
    rig.background.run_pending()
    assert heard(rig) == []
    assert len(notices(rig)) == 1
    assert rig.controller.state is State.IDLE


def test_speech_error_shows_unavailable_notice(tmp_path: Path) -> None:
    rig = make_rig(tmp_path, provider=RecordingProvider(error=SpeechError("down")))
    rig.hold(1.0)
    rig.background.run_pending()
    assert heard(rig) == []
    assert "not available" in notices(rig)[0]
    assert rig.controller.state is State.IDLE


def test_unexpected_error_in_finish_still_returns_to_idle(tmp_path: Path) -> None:
    rig = make_rig(tmp_path, provider=RecordingProvider(error=RuntimeError(SENTINEL)))
    rig.hold(1.0)
    rig.background.run_pending()
    assert rig.controller.state is State.IDLE
    assert SENTINEL not in rig.log_path.read_text(encoding="utf-8")
    assert all(SENTINEL not in update.text for update in rig.ui.updates)


def test_late_final_for_old_id_is_dropped(tmp_path: Path) -> None:
    rig = make_rig(tmp_path, provider=RecordingProvider("old words"))
    rig.hold(1.0)
    rig.controller.on_signal(PRESS)
    rig.background.run_pending()
    assert heard(rig) == []
    assert rig.controller.state is State.LISTENING


def test_new_press_during_finish_drops_its_result(tmp_path: Path) -> None:
    rig = make_rig(tmp_path, provider=RecordingProvider("old words"))
    rig.hold(1.0)
    rig.controller.on_signal(PRESS)
    rig.controller.on_signal(HotkeySignal.CANCEL)
    rig.background.run_pending()
    assert heard(rig) == []


def test_log_has_timings_and_statuses_but_no_text(tmp_path: Path) -> None:
    rig = make_rig(tmp_path, provider=RecordingProvider(SENTINEL.lower()))
    rig.hold(1.0)
    rig.background.run_pending()
    log_text = rig.log_path.read_text(encoding="utf-8")
    assert SENTINEL.lower() not in log_text.lower()
    names = [event["event"] for event in rig.events()]
    assert names == ["press", "first_audio", "release", "audio_stopped", "final"]
    final = rig.events()[-1]
    assert final["status"] == "heard"
    assert isinstance(final["duration_ms"], int)
    assert [u.text for u in rig.ui.updates if SENTINEL.lower() in u.text] == [SENTINEL.lower()]


def test_peak_level_logged_per_request(tmp_path: Path) -> None:
    rig = make_rig(tmp_path, audio=FakeAudioSource(peak=0.42))
    rig.hold(1.0)
    stopped = next(e for e in rig.events() if e["event"] == "audio_stopped")
    assert stopped["peak_level"] == 0.42
    assert stopped["chunks"] == 1
    assert stopped["request_id"] == "req1"


def test_first_audio_delay_is_logged(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.controller.on_signal(PRESS)
    rig.clock.sleep(0.25)
    rig.audio.emit()
    first = next(e for e in rig.events() if e["event"] == "first_audio")
    assert first["duration_ms"] == 250


def test_fifty_presses_stop_audio_exactly_once_each(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    for number in range(50):
        rig.hold(0.1 if number % 3 == 0 else 0.5)
        rig.background.run_pending()
    assert rig.audio.starts == 50
    assert rig.audio.stops == 50
    assert not rig.audio.open
    assert rig.controller.state is State.IDLE


def test_custom_timing_values_from_config_are_used(tmp_path: Path) -> None:
    config = Config(listen_mode="hold", audio_tail_ms=400, max_recording_s=5.0)
    rig = make_rig(tmp_path, config=config)
    rig.hold(1.0, settle=False)
    rig.clock.sleep(0.39)
    rig.controller.tick()
    assert rig.audio.open
    rig.clock.sleep(0.01)
    rig.controller.tick()
    assert not rig.audio.open
