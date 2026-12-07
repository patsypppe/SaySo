"""Watches the live words and says when they are finished. Used under the controller's lock."""

from sayso.voice.endpoint import Wait, wait_for
from sayso.voice.turn_words import WordsKind

CHECK_AFTER_S = 0.35  # quiet this long before Smart Turn is asked about these words
MS_PER_SECOND = 1000


class PauseWatcher:
    def __init__(self) -> None:
        self._version = 0
        self.reset()

    def reset(self) -> None:
        self._words = ""
        self._words_at = 0.0
        self._kind = WordsKind.OTHER
        self._probability: float | None = None
        self._asked = False
        self._version += 1  # a verdict still on its way belongs to the old words

    @property
    def has_words(self) -> bool:
        return bool(self._words)

    def heard(self, text: str, kind: WordsKind, now: float) -> None:
        """Repeats of the same words do not restart the wait."""
        if not text.strip() or text == self._words:
            return
        self.reset()
        self._words, self._words_at, self._kind = text, now, kind

    def verdict(self, version: int, probability: float) -> None:
        if version == self._version:
            self._probability = probability

    def wanted_verdict(self, now: float) -> int | None:
        """The version to ask Smart Turn about, once for each version of the words."""
        if not self._words or self._asked or self._quiet_ms(now) < CHECK_AFTER_S * MS_PER_SECOND:
            return None
        self._asked = True
        return self._version

    def due(self, now: float, pause_s: float, *, smart: bool) -> Wait | None:
        if not self._words:
            return None
        wait = wait_for(pause_s, self._kind, self._probability, smart=smart)
        return wait if self._quiet_ms(now) >= round(wait.seconds * MS_PER_SECOND) else None

    @property
    def last(self) -> tuple[WordsKind, float | None]:
        return self._kind, self._probability

    def _quiet_ms(self, now: float) -> int:
        return round((now - self._words_at) * MS_PER_SECOND)
