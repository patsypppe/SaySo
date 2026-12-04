"""What Smart Turn listens to: Whisper log-mel features, computed with numpy alone.

The last 8 s at 16 kHz, zeros added at the start, as in pipecat-ai/smart-turn.
Matches transformers' WhisperFeatureExtractor without needing it or torch.
"""

import numpy as np

from sayso.voice.turn_base import Samples

TARGET_RATE, SECONDS, N_FFT, HOP, N_MELS = 16_000, 8, 400, 160, 80
FIR_TAPS, FIR_CUTOFF_HZ = 101, 7_600.0
N_SAMPLES = TARGET_RATE * SECONDS
TOP_HZ = 8000.0
FLOOR = 1e-10


def resample_to_16k(samples: Samples, rate: float) -> Samples:
    """A windowed-sinc low pass, then straight lines between samples."""
    if rate == TARGET_RATE:
        return samples
    if rate > TARGET_RATE:
        cutoff = FIR_CUTOFF_HZ / rate
        n = np.arange(FIR_TAPS) - (FIR_TAPS - 1) / 2
        taps = 2 * cutoff * np.sinc(2 * cutoff * n) * np.hamming(FIR_TAPS)
        samples = np.convolve(samples, taps / taps.sum(), mode="same")
    count = int(len(samples) * TARGET_RATE / rate)
    grid = np.arange(count) * (rate / TARGET_RATE)
    return np.interp(grid, np.arange(len(samples)), samples).astype(np.float32)


def _hz_to_mel(hz: float) -> float:
    if hz < 1000.0:
        return 3.0 * hz / 200.0
    return 15.0 + float(np.log(hz / 1000.0)) * (27.0 / float(np.log(6.4)))


def _mel_to_hz(mel: Samples) -> Samples:
    log_part = 1000.0 * np.exp((np.log(6.4) / 27.0) * (mel - 15.0))
    return np.where(mel >= 15.0, log_part, 200.0 * mel / 3.0)


def _mel_filters() -> Samples:
    """Slaney-style triangles, shaped (frequency bins, mels)."""
    bins = np.linspace(0, TARGET_RATE // 2, N_FFT // 2 + 1)
    edges = _mel_to_hz(np.linspace(_hz_to_mel(0.0), _hz_to_mel(TOP_HZ), N_MELS + 2))
    widths = np.diff(edges)
    slopes = edges[None, :] - bins[:, None]
    down = -slopes[:, :-2] / widths[:-1]
    up = slopes[:, 2:] / widths[1:]
    triangles = np.maximum(0.0, np.minimum(down, up))
    return triangles * (2.0 / (edges[2 : N_MELS + 2] - edges[:N_MELS]))[None, :]


_FILTERS = _mel_filters()
_WINDOW = np.hanning(N_FFT + 1)[:-1]


def log_mel(samples_16k: Samples) -> Samples:
    """Shaped (1, 80, 800), float32."""
    audio = np.asarray(samples_16k, dtype=np.float32)[-N_SAMPLES:]
    audio = np.pad(audio, (N_SAMPLES - len(audio), 0))
    audio = (audio - audio.mean()) / np.sqrt(audio.var() + 1e-7)
    padded = np.pad(audio.astype(np.float64), N_FFT // 2, mode="reflect")
    frames = 1 + (len(padded) - N_FFT) // HOP
    index = np.arange(N_FFT)[None, :] + HOP * np.arange(frames)[:, None]
    power = np.abs(np.fft.rfft(padded[index] * _WINDOW, n=N_FFT)) ** 2
    mel = np.maximum(power @ _FILTERS, FLOOR).T
    log = np.log10(mel)[:, :-1]
    log = np.maximum(log, log.max() - 8.0)
    return ((log + 4.0) / 4.0).astype(np.float32)[None]
