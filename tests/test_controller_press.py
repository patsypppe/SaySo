from pathlib import Path

from sayso.controller import State
from sayso.voice.audio_base import AudioError
from sayso.voice.hotkey import HotkeySignal
from sayso.voice.stt_base import SpeechError
from tests.fakes import FakeAudioSource, RecordingProvider
from tests.rig import make_rig

PRESS = HotkeySignal.PRESS
RELEASE = HotkeySignal.RELEASE
CANCEL = HotkeySignal.CANCEL


def test_press_starts_audio_and_provider_with_new_id(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.controller.on_signal(PRESS)
    assert rig.controller.state is State.LISTENING
    assert rig.provider.started == ["req1"]
    assert rig.audio.starts == 1
    assert rig.audio.open


def test_each_press_gets_a_different_request_id(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.controller.on_signal(PRESS)
    rig.controller.on_signal(CANCEL)
    rig.controller.on_signal(PRESS)
    assert rig.provider.started == ["req1", "req2"]


def test_listening_is_shown_only_when_first_audio_arrives(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.controller.on_signal(PRESS)
    assert "listening" not in rig.ui.kinds()
    rig.audio.emit()
    rig.audio.emit()
    assert rig.ui.kinds().count("listening") == 1


def test_release_after_min_press_moves_to_finalizing(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.hold(1.0)
    assert rig.controller.state is State.FINALIZING
    assert not rig.audio.open
    assert len(rig.background.pending) == 1


def test_press_shorter_than_min_press_only_cancels(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.hold(0.1)
    assert rig.controller.state is State.IDLE
    assert rig.provider.aborted == ["req1"]
    assert not rig.audio.open
    assert rig.background.pending == []
    assert "heard" not in rig.ui.kinds()


def test_new_press_cancels_previous_request_and_stops_its_audio(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.controller.on_signal(PRESS)
    rig.controller.on_signal(PRESS)
    assert rig.provider.aborted == ["req1"]
    assert rig.provider.started == ["req1", "req2"]
    assert rig.audio.starts == 2
    assert rig.audio.stops == 1
    assert rig.audio.open


def test_press_during_finalizing_cancels_and_starts_new(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.hold(1.0)
    rig.controller.on_signal(PRESS)
    assert rig.provider.aborted == ["req1"]
    assert rig.controller.state is State.LISTENING
    rig.background.run_pending()  # the old finish() completes late
    assert rig.controller.state is State.LISTENING


def test_interim_for_old_id_is_dropped(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.controller.on_signal(PRESS)
    rig.controller.on_signal(PRESS)
    rig.controller.on_interim("req1", "stale words")
    rig.controller.on_interim("req2", "fresh words")
    shown = [update.text for update in rig.ui.updates if update.kind == "interim"]
    assert shown == ["fresh words"]


def test_provider_interim_callback_is_wired_to_the_controller(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.controller.on_signal(PRESS)
    assert rig.provider.on_interim is not None
    rig.provider.on_interim("req1", "open")
    assert [u.text for u in rig.ui.updates if u.kind == "interim"] == ["open"]


def test_cancel_signal_returns_to_idle_with_audio_stopped(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.controller.on_signal(PRESS)
    rig.controller.on_signal(CANCEL)
    assert rig.controller.state is State.IDLE
    assert not rig.audio.open
    assert rig.provider.aborted == ["req1"]


def test_release_and_cancel_in_idle_are_ignored(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.controller.on_signal(RELEASE)
    rig.controller.on_signal(CANCEL)
    assert rig.controller.state is State.IDLE
    assert rig.provider.aborted == []
    assert rig.ui.updates == []


def test_audio_chunks_are_forwarded_to_provider_only_while_listening(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.controller.on_signal(PRESS)
    rig.audio.emit(b"one")
    rig.controller.on_signal(CANCEL)
    rig.audio.emit(b"two")
    assert rig.provider.sent == [b"one"]


def test_provider_start_failure_shows_notice_and_returns_to_idle(tmp_path: Path) -> None:
    rig = make_rig(tmp_path, provider=RecordingProvider(start_error=SpeechError("down")))
    rig.controller.on_signal(PRESS)
    assert rig.controller.state is State.IDLE
    assert rig.audio.starts == 0
    assert "notice" in rig.ui.kinds()


def test_audio_start_failure_shows_no_microphone_notice_and_aborts_provider(
    tmp_path: Path,
) -> None:
    rig = make_rig(tmp_path, audio=FakeAudioSource(start_error=AudioError("none")))
    rig.controller.on_signal(PRESS)
    assert rig.controller.state is State.IDLE
    assert rig.provider.aborted == ["req1"]
    notices = [u.text for u in rig.ui.updates if u.kind == "notice"]
    assert len(notices) == 1
    assert "microphone" in notices[0].lower()


def test_microphone_lost_while_listening_cancels_with_notice(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.controller.on_signal(PRESS)
    rig.audio.fail()
    assert rig.controller.state is State.IDLE
    assert rig.provider.aborted == ["req1"]
    notices = [u.text for u in rig.ui.updates if u.kind == "notice"]
    assert len(notices) == 1
    assert "microphone" in notices[0].lower()


def test_microphone_lost_during_the_tail_cancels_too(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.hold(1.0, settle=False)
    rig.audio.fail()
    assert rig.controller.state is State.IDLE
    assert rig.background.pending == []


def test_microphone_failure_when_idle_is_ignored(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.controller.on_signal(PRESS)
    rig.controller.on_signal(CANCEL)
    rig.ui.updates.clear()
    rig.audio.fail()
    assert rig.ui.updates == []


def test_stale_microphone_failure_does_not_cancel_a_newer_request(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.controller.on_signal(PRESS)
    rig.controller.on_signal(PRESS)  # request 2 is now listening
    rig.controller.on_audio_failed("req1")
    assert rig.controller.state is State.LISTENING


def test_audio_callback_never_waits_for_the_controller_lock(tmp_path: Path) -> None:
    """On a Mac, stopping the microphone can wait for an audio callback that is still
    running. If that callback waited for the controller lock, which is held while
    stopping, the app would freeze. So the callback must not take it."""
    import threading

    rig = make_rig(tmp_path)
    rig.controller.on_signal(PRESS)
    worker = threading.Thread(target=rig.audio.emit, daemon=True)
    with rig.controller._lock:
        worker.start()
        worker.join(timeout=1.0)
        finished = not worker.is_alive()
    worker.join()
    assert finished
    assert rig.provider.sent == [b"\x00"]
