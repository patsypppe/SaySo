"""The Smart Turn judge, with a fake model session."""

import hashlib
import json
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from sayso.storage.eventlog import EventLog
from sayso.voice import smart_turn
from sayso.voice.smart_turn import SmartTurnJudge, check_model_file
from tests.fakes import FakeClock

CONTENT = b"a pretend model"
WAIT_S = 2.0
RATE = 16_000.0


class Session:
    """Answers like onnxruntime: a list holding one (1, 1) array."""

    def __init__(self, probability: float = 0.9) -> None:
        self.probability = probability
        self.runs: list[np.ndarray] = []
        self.gate = threading.Event()
        self.gate.set()
        self.entered = threading.Event()
        self.error: Exception | None = None

    def run(self, outputs: list[str], inputs: dict[str, np.ndarray]) -> list[np.ndarray]:
        self.runs.append(inputs["input_features"])
        self.entered.set()
        assert self.gate.wait(WAIT_S)
        if self.error:
            raise self.error
        return [np.array([[self.probability]], dtype=np.float32)]


class Verdicts:
    def __init__(self) -> None:
        self.got: list[tuple[str, int, float]] = []
        self.arrived = threading.Semaphore(0)

    def __call__(self, request_id: str, version: int, probability: float) -> None:
        self.got.append((request_id, version, round(probability, 3)))
        self.arrived.release()

    def wait(self) -> bool:
        return self.arrived.acquire(timeout=WAIT_S)


@pytest.fixture(autouse=True)
def pretend_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(smart_turn, "MODEL_BYTES", len(CONTENT))
    monkeypatch.setattr(smart_turn, "MODEL_SHA256", hashlib.sha256(CONTENT).hexdigest())


def model_file(tmp_path: Path, content: bytes = CONTENT) -> Path:
    path = tmp_path / "model.onnx"
    path.write_bytes(content)
    return path


def build(
    tmp_path: Path, session: Session | None = None, path: Path | None = None,
    factory: Callable[[Path], Any] | None = None,
) -> tuple[SmartTurnJudge, Session]:
    the_session = session or Session()
    judge = SmartTurnJudge(
        path or model_file(tmp_path),
        EventLog(tmp_path / "events.jsonl", FakeClock(), wall=lambda: 0.0),
        session_factory=factory or (lambda _: the_session),
    )
    return judge, the_session


def events(tmp_path: Path) -> list[tuple[str, str]]:
    path = tmp_path / "events.jsonl"
    if not path.exists():
        return []
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return [(line["event"], line.get("reason", "")) for line in lines]


def listening(judge: SmartTurnJudge, request_id: str = "req1") -> None:
    judge.begin(request_id)
    judge.add(request_id, np.ones(1600, dtype=np.float32), RATE)


@pytest.mark.parametrize(
    ("content", "reason"),
    [(None, "missing"), (b"short", "hash"), (b"b pretend model", "hash")],
)
def test_a_missing_or_wrong_file_gives_no_verdicts(
    tmp_path: Path, content: bytes | None, reason: str
) -> None:
    path = tmp_path / "gone.onnx" if content is None else model_file(tmp_path, content)
    assert check_model_file(path) == reason
    judge, session = build(tmp_path, path=path)
    judge.load()
    listening(judge)
    judge.ask("req1", 1, Verdicts())
    assert not judge.ready and not session.runs
    assert events(tmp_path) == [("turn_unavailable", reason)]


def test_a_library_that_will_not_import_is_reported(tmp_path: Path) -> None:
    def broken(_: Path) -> Any:
        raise ImportError("needs macOS 14")

    judge, _ = build(tmp_path, factory=broken)
    judge.load()
    assert not judge.ready
    assert events(tmp_path) == [("turn_unavailable", "import")]


def test_nothing_is_judged_before_the_model_has_loaded(tmp_path: Path) -> None:
    judge, session = build(tmp_path)
    listening(judge)
    judge.ask("req1", 1, Verdicts())
    assert not session.runs


def test_a_verdict_comes_back_for_the_audio_of_the_request(tmp_path: Path) -> None:
    judge, session = build(tmp_path)
    judge.load()
    verdicts = Verdicts()
    listening(judge)
    judge.ask("req1", 4, verdicts)
    assert verdicts.wait()
    assert verdicts.got == [("req1", 4, 0.9)]
    features = session.runs[-1]
    assert features.shape == (1, 80, 800) and features.dtype == np.float32
    assert events(tmp_path) == [("turn_ready", "")]


def test_audio_from_another_request_is_never_judged(tmp_path: Path) -> None:
    judge, session = build(tmp_path)
    judge.load()
    warm_ups = len(session.runs)
    verdicts = Verdicts()
    listening(judge, "req1")
    judge.begin("req2")
    judge.add("req1", np.ones(1600, dtype=np.float32), RATE)  # a late buffer
    judge.ask("req2", 1, verdicts)  # nothing heard yet for req2
    judge.ask("req1", 2, verdicts)  # an old request
    assert not verdicts.arrived.acquire(timeout=0.2)
    assert len(session.runs) == warm_ups


def test_ask_never_blocks_and_only_the_newest_question_waits(tmp_path: Path) -> None:
    judge, session = build(tmp_path)
    judge.load()
    verdicts = Verdicts()
    listening(judge)
    session.gate.clear()
    session.entered.clear()
    judge.ask("req1", 1, verdicts)
    assert session.entered.wait(WAIT_S)
    judge.ask("req1", 2, verdicts)  # returns at once although the model is busy
    judge.ask("req1", 3, verdicts)
    session.gate.set()
    assert verdicts.wait() and verdicts.wait()
    assert [version for _, version, _ in verdicts.got] == [1, 3]


def test_the_verdict_is_given_without_the_judges_lock(tmp_path: Path) -> None:
    judge, _ = build(tmp_path)
    judge.load()
    done = threading.Event()

    def call_back_into_the_judge(request_id: str, version: int, probability: float) -> None:
        other = threading.Thread(target=lambda: judge.ask("req1", version + 1, lambda *_: None))
        other.start()
        other.join(WAIT_S)
        if not other.is_alive():
            done.set()

    listening(judge)
    judge.ask("req1", 1, call_back_into_the_judge)
    assert done.wait(WAIT_S)


def test_an_error_turns_it_off(tmp_path: Path) -> None:
    judge, session = build(tmp_path)
    judge.load()
    session.error = RuntimeError("boom")
    session.entered.clear()
    verdicts = Verdicts()
    listening(judge)
    judge.ask("req1", 1, verdicts)
    assert session.entered.wait(WAIT_S)
    assert judge.idle(WAIT_S)
    assert not judge.ready and not verdicts.got
    assert events(tmp_path)[-1] == ("turn_failed", "")


def test_three_slow_runs_in_a_row_turn_it_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    judge, _ = build(tmp_path)
    judge.load()
    monkeypatch.setattr(smart_turn, "SLOW_MS", -1)
    verdicts = Verdicts()
    listening(judge)
    for version in (1, 2, 3):
        assert judge.ready
        judge.ask("req1", version, verdicts)
        assert judge.idle(WAIT_S)
    assert not judge.ready
    assert events(tmp_path)[-1] == ("turn_disabled", "slow")
