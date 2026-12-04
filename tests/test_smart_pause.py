"""The wait before running depends on what has been said so far."""

from pathlib import Path

import pytest

from sayso.controller import State
from sayso.storage.config import Config
from sayso.voice.heard import Heard
from sayso.voice.hotkey import HotkeySignal
from sayso.voice.turn_base import VerdictCallback
from tests.fakes import RecordingProvider
from tests.rig import Rig, make_rig


def build(tmp_path: Path, **config: object) -> Rig:
    return make_rig(
        tmp_path, config=Config(pause_s=3.0, **config), provider=RecordingProvider("open notes")
    )


def tap(rig: Rig) -> None:
    rig.controller.on_signal(HotkeySignal.PRESS)
    rig.controller.on_signal(HotkeySignal.RELEASE)


def speak(rig: Rig, words: str) -> None:
    rig.audio.emit()
    rig.provider.on_interim(rig.provider.started[-1], words)


def quiet(rig: Rig, seconds: float) -> None:
    for _ in range(round(seconds / 0.05)):
        rig.clock.sleep(0.05)
        rig.controller.tick()


def ended(rig: Rig) -> bool:
    return any(event["event"] == "release" for event in rig.events())


@pytest.mark.parametrize(
    ("words", "seconds"),
    [("type hello and", 5.0), ("ask claude what is the weather in", 5.0),
     ("type hello there", 4.0), ("new tab", 3.0), ("quit notes", 3.0), ("make it bigger", 3.0)],
)
def test_the_wait_follows_the_words(tmp_path: Path, words: str, seconds: float) -> None:
    rig = build(tmp_path)
    tap(rig)
    speak(rig, words)
    quiet(rig, seconds - 0.2)
    assert not ended(rig)
    quiet(rig, 0.3)
    assert ended(rig)


def test_switched_off_every_wait_is_the_owners_pause(tmp_path: Path) -> None:
    rig = build(tmp_path, smart_pause=False)
    tap(rig)
    speak(rig, "type hello and")
    quiet(rig, 3.05)
    assert ended(rig)


def test_new_words_start_the_wait_again(tmp_path: Path) -> None:
    rig = build(tmp_path)
    tap(rig)
    speak(rig, "open the")
    quiet(rig, 4.0)
    speak(rig, "open the notes app")
    quiet(rig, 2.8)
    assert not ended(rig)


def test_a_tap_still_runs_at_once_and_hold_mode_is_unchanged(tmp_path: Path) -> None:
    rig = build(tmp_path)
    tap(rig)
    speak(rig, "type hello and")
    tap(rig)
    assert ended(rig) and rig.controller.state is State.LISTENING
    held = make_rig(tmp_path / "hold", config=Config(listen_mode="hold"))
    held.controller.on_signal(HotkeySignal.PRESS)
    speak(held, "type hello and")
    quiet(held, 6.0)
    assert not ended(held)


def test_the_end_is_logged_with_codes_only(tmp_path: Path) -> None:
    rig = build(tmp_path)
    tap(rig)
    speak(rig, "type zebraword and")
    quiet(rig, 5.1)
    (event,) = [e for e in rig.events() if e["event"] == "end_of_words"]
    assert (event["end"], event["wait_ms"], event["kind"]) == ("unfinished", 5000, "unfinished")
    assert "zebraword" not in rig.log_path.read_text(encoding="utf-8")


class FakeJudge:
    """Answers at once with a fixed probability, or keeps the callback for later."""

    def __init__(self, probability: float | None) -> None:
        self.probability = probability
        self.asked: list[tuple[str, int, VerdictCallback]] = []

    def begin(self, request_id: str) -> None:
        return

    def add(self, request_id: str, samples: object, rate: float) -> None:
        return

    def ask(self, request_id: str, version: int, on_verdict: VerdictCallback) -> None:
        self.asked.append((request_id, version, on_verdict))


def judged(tmp_path: Path, probability: float | None) -> tuple[Rig, FakeJudge]:
    judge = FakeJudge(probability)
    rig = make_rig(
        tmp_path, config=Config(pause_s=3.0), provider=RecordingProvider("open notes"), judge=judge
    )
    return rig, judge


def answering_quiet(rig: Rig, judge: FakeJudge, seconds: float) -> None:
    """Like quiet(), answering each question the way the worker thread would."""
    answered = 0
    for _ in range(round(seconds / 0.05)):
        quiet(rig, 0.05)
        for request_id, version, on_verdict in judge.asked[answered:]:
            assert judge.probability is not None
            on_verdict(request_id, version, judge.probability)
        answered = len(judge.asked)


@pytest.mark.parametrize(
    ("words", "probability", "seconds"),
    [
        ("new tab", 0.9, 0.9),
        ("new tab", 0.1, 4.0),
        ("open the", 0.95, 5.0),
        ("quit notes", 0.99, 3.0),
        ("make it bigger", 0.95, 1.5),
    ],
)
def test_the_verdict_changes_the_wait_within_the_word_rules(
    tmp_path: Path, words: str, probability: float, seconds: float
) -> None:
    rig, judge = judged(tmp_path, probability)
    tap(rig)
    speak(rig, words)
    answering_quiet(rig, judge, seconds - 0.2)
    assert not ended(rig)
    answering_quiet(rig, judge, 0.3)
    assert ended(rig)
    assert len(judge.asked) == 1


def test_a_verdict_for_old_words_is_ignored(tmp_path: Path) -> None:
    rig, judge = judged(tmp_path, 0.9)
    tap(rig)
    speak(rig, "new tab")
    quiet(rig, 0.4)
    ((request_id, version, on_verdict),) = judge.asked
    speak(rig, "new window")
    on_verdict(request_id, version, 0.99)
    quiet(rig, 2.8)
    assert not ended(rig)


def test_where_the_speaker_paused_reaches_the_router_and_the_records(tmp_path: Path) -> None:
    saved: list[dict[str, object]] = []

    class Records:
        def add(self, record: dict[str, object]) -> None:
            saved.append(record)

    heard = Heard("type hello send it", ("type yellow send it",), marked="type hello, send it")
    rig = make_rig(
        tmp_path, provider=RecordingProvider(heard), transcripts=Records()  # type: ignore[arg-type]
    )
    rig.hold()
    rig.background.run_pending()
    rig.actions.run_pending()
    assert rig.backend.calls == []  # not typed: it asks to send, which needs the assistant
    assert saved[-1]["marked"] == "type hello, send it"
    assert saved[-1]["alternatives"] == ["type yellow send it"]
    assert saved[-1]["route"] == "no_match"
