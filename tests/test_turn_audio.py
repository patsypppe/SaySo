import numpy as np
import pytest

from sayso.voice.turn_audio import SampleRing
from sayso.voice.turn_features import log_mel, resample_to_16k


def chunk(start: int, length: int) -> np.ndarray:
    return np.arange(start, start + length, dtype=np.float32)


def test_the_ring_keeps_the_last_eight_seconds_in_order() -> None:
    ring = SampleRing()
    assert ring.snapshot() is None
    for start in range(0, 1000, 7):  # 8 s at 100 Hz is 800 samples
        ring.add(chunk(start, 7), 100.0)
    samples, rate = ring.snapshot()
    assert rate == 100.0 and len(samples) == 800
    assert np.array_equal(samples, chunk(1001 - 800, 800))


def test_the_ring_restarts_on_a_new_rate_and_returns_a_copy() -> None:
    ring = SampleRing()
    ring.add(chunk(0, 5), 100.0)
    ring.add(chunk(9, 3), 200.0)
    first, rate = ring.snapshot()
    assert (rate, first.tolist()) == (200.0, [9.0, 10.0, 11.0])
    ring.add(chunk(50, 3), 200.0)
    assert first.tolist() == [9.0, 10.0, 11.0]
    ring.add(chunk(0, 5000), 200.0)  # more than the ring holds
    assert ring.snapshot()[0].tolist()[-1] == 4999.0
    ring.reset()
    assert ring.snapshot() is None


@pytest.mark.parametrize("rate", [48_000.0, 44_100.0])
def test_resampling_keeps_a_tone(rate: float) -> None:
    t = np.arange(int(rate)) / rate
    out = resample_to_16k((0.5 * np.sin(2 * np.pi * 440 * t)).astype(np.float32), rate)
    assert len(out) == 16_000 and out.dtype == np.float32
    middle = out[1000:-1000]
    peak = np.fft.rfftfreq(len(middle), 1 / 16_000)[np.argmax(np.abs(np.fft.rfft(middle)))]
    assert abs(peak - 440) <= 5
    assert abs(20 * np.log10(np.abs(middle).max() / 0.5)) <= 0.5


def test_resampling_removes_what_16_khz_cannot_hold() -> None:
    t = np.arange(48_000) / 48_000
    out = resample_to_16k((0.5 * np.sin(2 * np.pi * 9000 * t)).astype(np.float32), 48_000.0)
    assert np.abs(out[1000:-1000]).max() < 0.5 / 100


def golden_input() -> np.ndarray:
    t = np.arange(16_000) / 16_000
    return np.concatenate([0.5 * np.sin(2 * np.pi * 440 * t), np.zeros(8000)]).astype(np.float32)


def test_features_match_the_reference_values() -> None:
    # From transformers 4.57.6 WhisperFeatureExtractor(chunk_length=8), do_normalize=True.
    features = log_mel(golden_input())
    assert features.shape == (1, 80, 800) and features.dtype == np.float32
    got = (features.mean(), features.min(), features.max(), features[0, 10, 700], features[0, 0, 0])
    assert got == pytest.approx((-0.09459, -0.110252, 1.889748, 1.800282, -0.110252), abs=1e-4)


def test_silence_does_not_divide_by_zero() -> None:
    assert np.isfinite(log_mel(np.zeros(100, dtype=np.float32))).all()
