"""Spoken results: listening waits for the voice, and the microphone is never open during it."""

from pathlib import Path

from sayso.controller import State
from sayso.storage.config import Config
from sayso.voice.hotkey import HotkeySignal
from sayso.voice.speak import MAX_SPEAK_S
from tests.fakes import RecordingProvider
from tests.rig import Rig, make_rig


class FakeSpeaker:
    def __init__(self, rig: list[Rig]) -> None:
        self.said: list[str] = []
        self.stops = 0
        self.busy = False
        self.mic_open_when_said: list[bool] = []
        self._rig = rig

    def say(self, text: str) -> None:
        self.said.append(text)
        self.busy = True
        self.mic_open_when_said.append(self._rig[0].audio.open)

    def speaking(self) -> bool:
        return self.busy

    def stop(self) -> None:
        self.stops += 1
        self.busy = False


def build(tmp_path: Path, *, mode: str = "toggle", speak: bool = True) -> tuple[Rig, FakeSpeaker]:
    holder: list[Rig] = []
    speaker = FakeSpeaker(holder)
    config = Config(listen_mode=mode, speak_results=speak, smart_pause=False, pause_s=1.0)
    rig = make_rig(
        tmp_path, config=config, provider=RecordingProvider("open notes"), speaker=speaker
    )
    holder.append(rig)
    return rig, speaker


def tick_for(rig: Rig, seconds: float) -> None:
    for _ in range(round(seconds / 0.05)):
        rig.clock.sleep(0.05)
        rig.controller.tick()


def one_command(rig: Rig) -> None:
    """Tap, say "open notes", wait out the pause, and let the command finish."""
    rig.controller.on_signal(HotkeySignal.PRESS)
    rig.audio.emit()
    rig.provider.on_interim(rig.provider.started[-1], "open notes")
    for _ in range(100):
        rig.clock.sleep(0.05)
        rig.controller.tick()
        if rig.controller.state is State.FINALIZING:
            break
    rig.background.run_pending()
    rig.actions.run_pending()


def test_listening_waits_until_speech_ends(tmp_path: Path) -> None:
    rig, speaker = build(tmp_path)
    one_command(rig)
    assert speaker.said == ["Opened Notes."]
    starts = rig.audio.starts
    tick_for(rig, 2.0)
    assert rig.controller.state is State.IDLE and rig.audio.starts == starts
    speaker.busy = False
    tick_for(rig, 0.5)
    assert rig.controller.state is State.LISTENING and rig.audio.starts == starts + 1


def test_listening_resumes_after_six_seconds_at_most(tmp_path: Path) -> None:
    rig, speaker = build(tmp_path)
    one_command(rig)
    starts = rig.audio.starts
    tick_for(rig, MAX_SPEAK_S - 0.5)
    assert rig.audio.starts == starts
    tick_for(rig, 1.0)
    assert rig.controller.state is State.LISTENING and speaker.stops >= 1


def test_tap_while_speaking_stops_and_listens(tmp_path: Path) -> None:
    rig, speaker = build(tmp_path)
    one_command(rig)
    rig.controller.on_signal(HotkeySignal.PRESS)
    assert speaker.busy is False
    assert rig.controller.state is State.LISTENING


def test_hold_press_stops_speech_first(tmp_path: Path) -> None:
    rig, speaker = build(tmp_path, mode="hold")
    rig.hold()
    rig.background.run_pending()
    rig.actions.run_pending()
    assert speaker.said == ["Opened Notes."]
    rig.controller.on_signal(HotkeySignal.PRESS)
    assert speaker.busy is False and speaker.stops >= 1


def test_switch_off_never_speaks(tmp_path: Path) -> None:
    rig, speaker = build(tmp_path, speak=False)
    one_command(rig)
    assert speaker.said == []
    assert rig.controller.state is State.LISTENING  # listens again straight away


def test_microphone_never_started_while_speaking(tmp_path: Path) -> None:
    rig, speaker = build(tmp_path)
    one_command(rig)
    assert speaker.mic_open_when_said == [False]
    tick_for(rig, 1.0)
    assert speaker.busy and rig.audio.open is False


def test_another_key_during_speech_stops_it_and_ends_the_session(tmp_path: Path) -> None:
    rig, speaker = build(tmp_path)
    one_command(rig)
    rig.controller.on_signal(HotkeySignal.CANCEL)
    assert speaker.busy is False
    starts = rig.audio.starts
    tick_for(rig, 1.0)
    assert rig.audio.starts == starts and rig.controller.state is State.IDLE
