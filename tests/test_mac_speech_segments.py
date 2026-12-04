"""After a pause Apple closes a stretch of speech and starts afresh: nothing may be lost.

The callback sequences were recorded on macOS 26.4 on 2026-12-03. A closed stretch
is a partial result that carries metadata. No microphone or recogniser is used.
Run with SAYSO_MAC_TESTS=1.
"""

from typing import Any

import pytest

from sayso.storage.config import Config

pytestmark = pytest.mark.mac


class _Result:
    def __init__(self, text: str, final: bool = False, closed: bool = False) -> None:
        self.text, self.final, self.closed = text, final, closed

    def bestTranscription(self) -> Any:
        return self

    def formattedString(self) -> str:
        return self.text

    def isFinal(self) -> bool:
        return self.final

    def speechRecognitionMetadata(self) -> object | None:
        return object() if self.closed else None


class _NoSpeech:
    def domain(self) -> str:
        return "kAFAssistantErrorDomain"

    def code(self) -> int:
        return 1110


def feed(*callbacks: tuple[Any, Any]) -> tuple[str | None, list[str]]:
    from sayso.voice import stt_apple

    provider = stt_apple.AppleSpeechProvider(Config(), [])
    seen: list[str] = []
    provider.on_interim = lambda _id, text: seen.append(text)
    session = stt_apple._Session("r", None, None)
    for result, error in callbacks:
        provider._handle(session, result, error)
    assert session.done.is_set()
    return session.text, seen


def partial(text: str, closed: bool = False) -> tuple[Any, Any]:
    return _Result(text, closed=closed), None


def final(text: str) -> tuple[Any, Any]:
    return _Result(text, final=True, closed=bool(text)), None


def test_words_survive_a_long_silence_before_the_end() -> None:
    text, seen = feed(partial("Open a new chat"), partial("Open a new chat", closed=True), final(""))
    assert text == "Open a new chat"
    assert seen == ["Open a new chat", "Open a new chat"]  # no new words, so no new pause


def test_words_on_both_sides_of_a_pause_are_kept() -> None:
    text, seen = feed(
        partial("Open a new chat", closed=True),
        partial("Type"),
        partial("Type hello there"),
        final("Type hello there"),
    )
    assert text == "Open a new chat Type hello there"
    assert seen[-1] == "Open a new chat Type hello there"


def test_an_ordinary_result_is_unchanged() -> None:
    assert feed(partial("Open a"), final("Open a new chat"))[0] == "Open a new chat"


def test_no_speech_after_a_closed_stretch_keeps_the_words() -> None:
    assert feed(partial("Send it", closed=True), (None, _NoSpeech()))[0] == "Send it"


def test_silence_alone_is_still_empty() -> None:
    assert feed(final(""))[0] == ""


class _Segment:
    def __init__(self, word: str, start: float, confidence: float) -> None:
        self.word, self.start, self.sure = word, start, confidence

    def substring(self) -> str:
        return self.word

    def timestamp(self) -> float:
        return self.start

    def duration(self) -> float:
        return 0.3

    def confidence(self) -> float:
        return self.sure

    def alternativeSubstrings(self) -> list[str]:
        return ["Claude"] if self.word == "cloud" else []


class _Detailed(_Result):
    """A closed stretch with timed words and a second hearing."""

    def __init__(self, words: list[tuple[str, float, float]], other: str = "", **kinds: bool) -> None:
        super().__init__(" ".join(word for word, _, _ in words), **kinds)
        self._segments = [_Segment(*word) for word in words]
        self._other = other

    def segments(self) -> list[_Segment]:
        return self._segments

    def transcriptions(self) -> list[Any]:
        return [self, *([_Result(self._other)] if self._other else [])]


def test_pauses_doubts_and_other_hearings_are_kept() -> None:
    from sayso.voice import stt_apple

    first = _Detailed([("type", 0.0, 0.9), ("hello", 0.35, 0.8)], closed=True)
    last = _Detailed(
        [("open", 3.0, 0.9), ("cloud", 3.4, 0.3), ("now", 4.2, 0.9)], "open Claude now", final=True
    )
    provider = stt_apple.AppleSpeechProvider(Config(), [])
    session = stt_apple._Session("r", None, None)
    for result in (first, last):
        provider._handle(session, result, None)
    heard = session.heard()
    assert heard.text == "type hello open cloud now"
    assert heard.marked == "type hello, open cloud, now"
    assert heard.alternatives == ("type hello open Claude now",)
    assert heard.confidence == pytest.approx(0.3)
    assert [(u.word, u.instead) for u in heard.unsure] == [("cloud", ("Claude",))]
