"""Optional whisper words: Apple still listens live; the finished audio may go to the model service."""

import io
import json
import urllib.error
import wave

import numpy as np
import pytest

from sayso.voice.heard import Heard
from sayso.voice.stt_base import SpeechError
from sayso.voice.stt_cloud import (
    MAX_SECONDS,
    TARGET_RATE,
    CloudFinish,
    TranscribeError,
    Transcriber,
    clean,
    wav_bytes,
)

KEY = "sk-secret-key"
BASE = "https://models.example.org/v1"


# --- the words whisper gives back ---


@pytest.mark.parametrize(
    ("said", "kept"),
    [
        ("Make a file called utils.py inside the src folder.", "Make a file called utils.py inside the src folder"),
        ("Open the third result, and then scroll down.", "Open the third result and then scroll down"),
        ("  what time is it?  ", "what time is it"),
        ("Done!", "Done"),
        ("Wait...", "Wait"),
        ("", ""),
    ],
)
def test_whisper_text_is_made_like_apples(said: str, kept: str) -> None:
    assert clean(said) == kept


# --- the audio sent ---


def test_audio_becomes_16k_mono_wav() -> None:
    one_second_48k = np.zeros(48_000, dtype=np.float32)
    data = wav_bytes([(one_second_48k, 48_000.0)])
    with wave.open(io.BytesIO(data)) as clip:
        assert (clip.getnchannels(), clip.getsampwidth(), clip.getframerate()) == (1, 2, TARGET_RATE)
        assert clip.getnframes() == TARGET_RATE


def test_loud_audio_is_clipped_not_wrapped() -> None:
    data = wav_bytes([(np.array([2.0, -2.0] * 8000, dtype=np.float32), 16_000.0)])
    with wave.open(io.BytesIO(data)) as clip:
        frames = np.frombuffer(clip.readframes(clip.getnframes()), dtype=np.int16)
    assert frames.max() == 32767 and frames.min() == -32767


def test_parts_at_different_rates_are_joined() -> None:
    parts = [(np.zeros(16_000, dtype=np.float32), 16_000.0), (np.zeros(44_100, dtype=np.float32), 44_100.0)]
    with wave.open(io.BytesIO(wav_bytes(parts))) as clip:
        assert clip.getnframes() == 2 * TARGET_RATE


# --- the request to the service ---


class Opener:
    def __init__(self, reply: object = None, error: Exception | None = None) -> None:
        self.reply, self.error = reply, error
        self.requests: list[object] = []

    def open(self, request: object, timeout: float) -> io.BytesIO:
        self.requests.append((request, timeout))
        if self.error is not None:
            raise self.error
        raw = self.reply if isinstance(self.reply, bytes) else json.dumps(self.reply).encode()
        return io.BytesIO(raw)


def test_the_clip_goes_to_the_transcription_address_with_the_key() -> None:
    opener = Opener({"text": "open notes"})
    got = Transcriber(BASE, KEY, language="en-US", timeout_s=4.0, opener=opener).transcribe(b"RIFFdata")
    assert got == "open notes"
    [(request, timeout)] = opener.requests
    assert request.full_url == BASE + "/audio/transcriptions" and timeout == 4.0
    assert request.get_header("Authorization") == f"Bearer {KEY}"
    body = request.data
    assert b'name="model"\r\n\r\nwhisper\r\n' in body and b'name="language"\r\n\r\nen\r\n' in body
    assert b"RIFFdata" in body and b'filename="speech.wav"' in body


def test_an_unsafe_address_is_refused() -> None:
    with pytest.raises(ValueError):
        Transcriber("http://models.example.org/v1", KEY, language="en-US", timeout_s=4.0)


@pytest.mark.parametrize(
    "opener",
    [
        Opener(error=urllib.error.HTTPError(BASE, 401, "no", {}, None)),
        Opener(error=urllib.error.URLError("down")),
        Opener(error=TimeoutError()),
        Opener(b"not json"),
        Opener({"no_text": 1}),
        Opener({"text": 5}),
        Opener(b"x" * 2_000_000),
    ],
)
def test_failures_never_repeat_server_text(opener: Opener) -> None:
    with pytest.raises(TranscribeError) as caught:
        Transcriber(BASE, KEY, language="en-US", timeout_s=4.0, opener=opener).transcribe(b"RIFF")
    assert KEY not in str(caught.value) and "down" not in str(caught.value)


# --- the speech provider around Apple's ---


class Apple:
    def __init__(self, heard: Heard | Exception = Heard("open notes")) -> None:
        self.heard = heard
        self.on_interim = None
        self.calls: list[str] = []

    def start(self, request_id: str) -> None:
        self.calls.append(f"start {request_id}")

    def send(self, request_id: str, chunk: object) -> None:
        self.calls.append(f"send {request_id}")

    def finish(self, request_id: str) -> Heard:
        self.calls.append(f"finish {request_id}")
        if isinstance(self.heard, Exception):
            raise self.heard
        return self.heard

    def abort(self) -> None:
        self.calls.append("abort")


class Rig:
    def __init__(self, apple: Apple | None = None, on: bool = True, reply: str | Exception = "Open Notes.") -> None:
        self.apple = apple or Apple()
        self.on = on
        self.reply = reply
        self.sent: list[bytes] = []
        self.events: list[tuple[str, str]] = []
        self.provider = CloudFinish(
            self.apple,
            self.transcribe,
            lambda: self.on,
            lambda chunk: chunk,  # test chunks are already (samples, rate)
            lambda status, reason="": self.events.append((status, reason)),
        )

    def transcribe(self, clip: bytes) -> str:
        self.sent.append(clip)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply

    def speak(self, request_id: str = "r1", seconds: float = 1.0) -> Heard:
        self.provider.start(request_id)
        self.provider.send(request_id, (np.zeros(int(16_000 * seconds), dtype=np.float32), 16_000.0))
        return self.provider.finish(request_id)


def test_off_keeps_apples_words_and_sends_nothing() -> None:
    rig = Rig(on=False)
    assert rig.speak() == Heard("open notes")
    assert rig.sent == [] and rig.events == []


def test_on_uses_whispers_words_and_keeps_apples_as_another_hearing() -> None:
    rig = Rig(reply="Open the third result, please.")
    heard = rig.speak()
    assert heard.text == "Open the third result please"
    assert heard.alternatives == ("open notes",)
    assert len(rig.sent) == 1 and rig.sent[0].startswith(b"RIFF")
    assert rig.events == [("used", "")]


def test_the_same_words_are_not_listed_twice() -> None:
    assert Rig(reply="Open notes.").speak().alternatives == ()


def test_a_failure_falls_back_to_apple() -> None:
    rig = Rig(reply=TranscribeError("The model service returned an error."))
    assert rig.speak() == Heard("open notes")
    assert rig.events == [("failed", "service")]


def test_an_empty_answer_falls_back_to_apple() -> None:
    rig = Rig(reply="  ")
    assert rig.speak() == Heard("open notes")
    assert rig.events == [("failed", "empty")]


def test_nothing_heard_is_never_sent() -> None:
    rig = Rig(Apple(Heard("")))
    assert rig.speak() == Heard("") and rig.sent == []


def test_too_long_stays_with_apple() -> None:
    rig = Rig()
    assert rig.speak(seconds=MAX_SECONDS + 1) == Heard("open notes")
    assert rig.sent == [] and rig.events == [("failed", "too_long")]


def test_apple_errors_pass_through() -> None:
    rig = Rig(Apple(SpeechError("gone")))
    with pytest.raises(SpeechError):
        rig.speak()
    assert rig.sent == []


def test_audio_from_another_recording_is_not_kept() -> None:
    rig = Rig()
    rig.provider.start("r1")
    rig.provider.send("old", (np.ones(16_000, dtype=np.float32), 16_000.0))
    rig.provider.send("r1", (np.zeros(16_000, dtype=np.float32), 16_000.0))
    rig.provider.finish("r1")
    with wave.open(io.BytesIO(rig.sent[0])) as clip:
        assert clip.getnframes() == TARGET_RATE


def test_each_recording_starts_empty() -> None:
    rig = Rig()
    rig.speak("r1")
    rig.speak("r2", seconds=0.5)
    with wave.open(io.BytesIO(rig.sent[1])) as clip:
        assert clip.getnframes() == TARGET_RATE // 2


def test_abort_forgets_the_audio() -> None:
    rig = Rig()
    rig.provider.start("r1")
    rig.provider.send("r1", (np.zeros(16_000, dtype=np.float32), 16_000.0))
    rig.provider.abort()
    assert rig.apple.calls[-1] == "abort"
    assert rig.provider.finish("r1") == Heard("open notes") and rig.sent == []


def test_live_words_still_come_from_apple() -> None:
    rig = Rig()
    show = object()
    rig.provider.on_interim = show
    assert rig.apple.on_interim is show and rig.provider.on_interim is show


def test_audio_is_not_kept_while_off() -> None:
    rig = Rig(on=False)
    rig.provider.start("r1")
    rig.provider.send("r1", (np.zeros(16_000, dtype=np.float32), 16_000.0))
    rig.on = True  # switched on mid-command: nothing was kept, so Apple's words stand
    assert rig.provider.finish("r1") == Heard("open notes") and rig.sent == []
