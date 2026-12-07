"""The real Smart Turn model on made-up sound. No microphone."""

import os

import numpy as np
import pytest

from sayso.voice.smart_turn import check_model_file, default_model_path, onnx_session
from sayso.voice.turn_features import log_mel
from tests.test_turn_audio import golden_input

pytestmark = [
    pytest.mark.mac,
    pytest.mark.skipif(
        os.environ.get("SAYSO_MAC_TESTS") != "1", reason="set SAYSO_MAC_TESTS=1 on a Mac"
    ),
    pytest.mark.skipif(not default_model_path().is_file(), reason="model not downloaded"),
]

RATE = 16_000


def probability(samples: np.ndarray) -> float:
    session = onnx_session(default_model_path())
    return float(session.run(["logits"], {"input_features": log_mel(samples)})[0][0][0])


def test_the_downloaded_file_is_the_pinned_one() -> None:
    assert check_model_file(default_model_path()) is None


def test_silence_sounds_finished() -> None:
    assert probability(np.zeros(RATE, dtype=np.float32)) > 0.9


def test_a_tone_that_stops_matches_the_reference_value() -> None:
    assert probability(golden_input()) == pytest.approx(0.02, abs=0.05)
