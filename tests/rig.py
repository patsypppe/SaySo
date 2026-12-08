"""A controller wired to fakes, shared by the controller tests."""

import json
from dataclasses import dataclass
from pathlib import Path

from sayso.actions.executor import Executor
from sayso.brain.agent import Agent
from sayso.brain.router import RouteContext
from sayso.controller import Controller
from sayso.models import AppInfo
from sayso.storage.config import Config
from sayso.storage.eventlog import EventLog
from sayso.storage.history import HistoryStore, UsageMeter
from sayso.storage.routines import RoutineStore
from sayso.storage.snippets import SnippetStore
from sayso.extras import Extras
from sayso.storage.transcripts import TranscriptSink
from sayso.voice.hotkey import HotkeySignal
from sayso.voice.speak import Speaker
from sayso.voice.turn_base import TurnJudge
from tests.fakes import (
    FakeAudioSource,
    FakeBackend,
    FakeClock,
    FakeUi,
    QueuedBackground,
    RecordingProvider,
)

CHROME = AppInfo("Google Chrome", "com.google.Chrome")
NOTES = AppInfo("Notes", "com.apple.Notes")
FINDER = AppInfo("Finder", "com.apple.finder")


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
    backend: FakeBackend
    actions: QueuedBackground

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
    backend: FakeBackend | None = None,
    agent: Agent | None = None,
    judge: TurnJudge | None = None,
    history: HistoryStore | None = None,
    meter: UsageMeter | None = None,
    speaker: Speaker | None = None,
    routines: RoutineStore | None = None,
    extras: "Extras | None" = None,
    snippets: "SnippetStore | None" = None,
) -> Rig:
    clock = FakeClock()
    the_provider = provider or RecordingProvider()
    the_audio = audio or FakeAudioSource()
    ui = FakeUi()
    background = QueuedBackground()
    log_path = tmp_path / "events.jsonl"
    ids = iter(f"req{number}" for number in range(1, 1000))
    the_config = config or Config(listen_mode="hold")
    the_backend = backend or FakeBackend()
    actions = QueuedBackground()

    def context() -> RouteContext:
        return RouteContext(
            (CHROME, NOTES, FINDER),
            the_config.aliases,
            the_config.sites,
            front_app=the_backend.front_app(),
        )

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
        executor=Executor(the_backend, clock, the_config),
        context=context,
        actions=actions,
        agent=agent,
        judge=judge,
        history=history,
        meter=meter,
        speaker=speaker,
        routines=routines,
        extras=extras,
        snippets=snippets,
        names=lambda: RouteContext((CHROME, NOTES, FINDER), the_config.aliases, the_config.sites),
    )
    return Rig(
        controller, clock, the_provider, the_audio, ui, background, log_path, the_config,
        the_backend, actions,
    )
