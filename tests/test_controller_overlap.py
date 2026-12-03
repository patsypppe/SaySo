"""A new press that arrives while the previous recording is still finishing."""

from pathlib import Path

from sayso.controller import State
from sayso.voice.hotkey import HotkeySignal
from tests.fakes import RecordingProvider
from tests.rig import make_rig


def test_late_finish_job_does_not_take_over_the_next_recording(tmp_path: Path) -> None:
    rig = make_rig(tmp_path, provider=RecordingProvider("second words"))
    rig.hold(1.0)  # the first finish job is queued but has not run yet
    rig.controller.on_signal(HotkeySignal.PRESS)
    rig.audio.emit()
    rig.background.run_pending()  # the first job runs now, during the second press
    rig.clock.sleep(1.0)
    rig.controller.on_signal(HotkeySignal.RELEASE)
    rig.clock.sleep(rig.config.audio_tail_ms / 1000)
    rig.controller.tick()
    rig.background.run_pending()
    assert [u.text for u in rig.ui.updates if u.kind == "heard"] == ["second words"]
    assert [u.text for u in rig.ui.updates if u.kind == "notice"] == []
    assert rig.controller.state is State.ROUTING


def test_audio_from_an_earlier_recording_is_not_sent_to_the_next(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    rig.hold(1.0)
    rig.controller.on_signal(HotkeySignal.PRESS)
    rig.audio.chunk_callbacks[0](b"late")  # still in flight from the first recording
    assert b"late" not in rig.provider.sent
    assert [e["request_id"] for e in rig.events() if e["event"] == "first_audio"] == ["req1"]
