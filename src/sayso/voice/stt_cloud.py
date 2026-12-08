"""Optional whisper words: the finished command's audio goes to the model service.

Apple still listens live: its words show while you speak and decide when you have
finished. Only when the owner switches this on, and only after Apple heard something,
is that command's audio sent, to the same service and key as the assistant. If it fails,
is slow or answers nothing, Apple's words are used. The audio is held in memory for one
command and never saved; the event log gets only whether whisper was used.
"""

import io
import json
import re
import threading
import urllib.error
import urllib.request
import uuid
import wave
from collections.abc import Callable
from typing import Any

import numpy as np

from sayso.brain.model_client import Opener, default_opener
from sayso.safety import is_safe_base_url
from sayso.voice.audio_base import AudioChunk
from sayso.voice.heard import Heard
from sayso.voice.stt_base import InterimCallback, SpeechProvider

MODEL = "whisper"
TARGET_RATE = 16_000
MAX_SECONDS = 30.0  # whisper hears at most 30 seconds at a time
TIMEOUT_S = 5.0
MAX_REPLY_BYTES = 100_000
USER_AGENT = "sayso"
SERVICE_FAILED = "The speech service did not answer."
BAD_ANSWER = "The speech service's answer could not be read."

type Part = tuple[Any, float]  # float32 samples and their rate
_TRAILING = re.compile(r"[\s.!?…]+$")


class TranscribeError(Exception):
    """Safe to show: never repeats the key, the address or what the server said."""


def clean(text: str) -> str:
    """Like Apple's words: no commas or closing punctuation. Dots inside words (utils.py) stay."""
    text = text.replace(",", " ")
    return " ".join(_TRAILING.sub("", text.strip()).split())


def _at_target(samples: Any, rate: float) -> Any:
    samples = np.asarray(samples, dtype=np.float32)
    if rate == TARGET_RATE or not len(samples):
        return samples
    count = max(1, round(len(samples) * TARGET_RATE / rate))
    times = np.arange(count) * (rate / TARGET_RATE)
    return np.interp(times, np.arange(len(samples)), samples).astype(np.float32)


def wav_bytes(parts: list[Part]) -> bytes:
    """One 16 kHz mono 16-bit WAV clip, in memory."""
    joined = np.concatenate([_at_target(s, r) for s, r in parts]) if parts else np.zeros(0, np.float32)
    pcm = (np.clip(joined, -1.0, 1.0) * 32767).astype("<i2")
    out = io.BytesIO()
    with wave.open(out, "wb") as clip:
        clip.setnchannels(1)
        clip.setsampwidth(2)
        clip.setframerate(TARGET_RATE)
        clip.writeframes(pcm.tobytes())
    return out.getvalue()


class Transcriber:
    """One clip to an OpenAI-compatible /audio/transcriptions address."""

    def __init__(
        self, base_url: str, key: str, *, language: str, timeout_s: float, opener: Opener | None = None
    ) -> None:
        if not is_safe_base_url(base_url):
            raise ValueError("the model address must be an https URL")
        self._url = base_url.rstrip("/") + "/audio/transcriptions"
        self._key = key
        self._language = language.split("-")[0].lower()
        self._timeout_s = timeout_s
        self._opener = opener or default_opener()

    def transcribe(self, clip: bytes) -> str:
        boundary = uuid.uuid4().hex
        fields = (("model", MODEL), ("language", self._language), ("response_format", "json"))
        body = b"".join(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
            for name, value in fields
        )
        body += (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="speech.wav"\r\n'
            "Content-Type: audio/wav\r\n\r\n"
        ).encode() + clip + f"\r\n--{boundary}--\r\n".encode()
        request = urllib.request.Request(
            self._url,
            data=body,
            headers={
                "Authorization": f"Bearer {self._key}",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "User-Agent": USER_AGENT,
            },
        )
        # "from None": the original error may carry the address, headers or server text.
        try:
            with self._opener.open(request, timeout=self._timeout_s) as response:
                raw = response.read(MAX_REPLY_BYTES + 1)
        except (urllib.error.URLError, TimeoutError, OSError):
            raise TranscribeError(SERVICE_FAILED) from None
        except Exception:  # noqa: BLE001 - any other network or protocol failure
            raise TranscribeError(SERVICE_FAILED) from None
        try:
            if len(raw) > MAX_REPLY_BYTES:
                raise ValueError("too large")
            text = json.loads(raw)["text"]
            if not isinstance(text, str):
                raise TypeError("not text")
        except (ValueError, KeyError, TypeError, RecursionError):
            raise TranscribeError(BAD_ANSWER) from None
        return text


class CloudFinish:
    """Apple's provider, with whisper's words at the end when switched on."""

    def __init__(
        self,
        apple: SpeechProvider,
        transcribe: Callable[[bytes], str] | None,
        enabled: Callable[[], bool],
        audio_of: Callable[[AudioChunk], Part | None],
        on_event: Callable[..., None],
    ) -> None:
        self._apple = apple
        self._transcribe = transcribe
        self._enabled = enabled
        self._audio_of = audio_of
        self._on_event = on_event  # (status, reason="")
        self._lock = threading.Lock()
        self._request_id: str | None = None
        self._parts: list[Part] = []
        self._seconds = 0.0

    @property
    def on_interim(self) -> InterimCallback | None:
        return self._apple.on_interim

    @on_interim.setter
    def on_interim(self, callback: InterimCallback | None) -> None:
        self._apple.on_interim = callback

    def _forget(self, request_id: str | None) -> None:
        with self._lock:
            self._request_id, self._parts, self._seconds = request_id, [], 0.0

    def start(self, request_id: str) -> None:
        self._forget(request_id)
        self._apple.start(request_id)

    def send(self, request_id: str, chunk: AudioChunk) -> None:
        self._apple.send(request_id, chunk)  # Apple first: its live words must not wait
        if self._transcribe is None or not self._enabled():
            return
        part = self._audio_of(chunk)
        if part is None:
            return
        samples, rate = part
        with self._lock:
            if request_id != self._request_id or rate <= 0:
                return
            self._seconds += len(samples) / rate
            if self._seconds <= MAX_SECONDS:
                self._parts.append((np.array(samples, dtype=np.float32), rate))

    def finish(self, request_id: str) -> Heard:
        heard = self._apple.finish(request_id)
        with self._lock:
            mine = request_id == self._request_id
            parts, seconds = self._parts, self._seconds
            self._request_id, self._parts, self._seconds = None, [], 0.0
        if not mine or self._transcribe is None or not heard.text.strip():
            return heard
        if seconds > MAX_SECONDS:
            self._on_event("failed", "too_long")
            return heard
        if not parts:
            return heard
        try:
            text = clean(self._transcribe(wav_bytes(parts)))
        except Exception:  # noqa: BLE001 - whatever went wrong, Apple's words still work
            self._on_event("failed", "service")
            return heard
        if not text:
            self._on_event("failed", "empty")
            return heard
        self._on_event("used")
        other = () if text.casefold() == heard.text.strip().casefold() else (heard.text,)
        return Heard(text, alternatives=other, tuned=heard.tuned)

    def abort(self) -> None:
        self._forget(None)
        self._apple.abort()
