"""A controller wired to fakes, shared by the controller tests."""

import json
from dataclasses import dataclass
from pathlib import Path

from sayso.controller import Controller, TranscriptSink
from sayso.storage.config import Config
from sayso.storage.eventlog import EventLog
from sayso.voice.hotkey import HotkeySignal
from tests.fakes import (
    FakeAudioSource,
    FakeClock,
    FakeUi,
    QueuedBackground,
    RecordingProvider,
)


@dataclass(frozen=True)
class Rig:
    controller: Controller
    clock: FakeClock
    provider: RecordingProvider
    audio: FakeAudioSource
    ui: FakeUi
    background: QueuedBackground
    log_path: Path
    config: Config

    def hold(self, seconds: float = 1.0, *, settle: bool = True) -> None:
        """Press, speak for `seconds`, release; with settle, wait out the tail."""
        self.controller.on_signal(HotkeySignal.PRESS)
        self.audio.emit()
        self.clock.sleep(seconds)
        self.controller.on_signal(HotkeySignal.RELEASE)
        if settle:
            self.clock.sleep(self.config.audio_tail_ms / 1000)
            self.controller.tick()

    def events(self) -> list[dict[str, object]]:
        if not self.log_path.exists():
            return []
        lines = self.log_path.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines]


def make_rig(
    tmp_path: Path,
    *,
    config: Config | None = None,
    provider: RecordingProvider | None = None,
    audio: FakeAudioSource | None = None,
    transcripts: TranscriptSink | None = None,
) -> Rig:
    clock = FakeClock()
    the_provider = provider or RecordingProvider()
    the_audio = audio or FakeAudioSource()
    ui = FakeUi()
    background = QueuedBackground()
    log_path = tmp_path / "events.jsonl"
    ids = iter(f"req{number}" for number in range(1, 1000))
    the_config = config or Config()
    controller = Controller(
        clock=clock,
        provider=the_provider,
        audio=the_audio,
        ui=ui,
        log=EventLog(log_path, clock, wall=lambda: 0.0),
        config=the_config,
        background=background,
        new_id=lambda: next(ids),
        transcripts=transcripts,
    )
    return Rig(controller, clock, the_provider, the_audio, ui, background, log_path, the_config)
