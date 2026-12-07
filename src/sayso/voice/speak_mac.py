"""Says a short sentence with the Mac's own voice (macOS only).

AVSpeechSynthesizer is only touched on the main thread, so say() and stop() may be called from
any thread: they hop there. `speaking()` is a flag set at once by say() and cleared when the
voice ends or is cut, so it is true from the moment SaySo asks.
"""

from collections.abc import Callable

import AVFoundation
import objc
from Foundation import NSObject
from PyObjCTools import AppHelper

VOLUME = 0.8


class _Delegate(NSObject):  # type: ignore[misc]
    def initWithOwner_(self, owner: "MacSpeaker") -> "_Delegate | None":
        self = objc.super(_Delegate, self).init()
        if self is None:
            return None
        self._owner = owner
        return self

    def speechSynthesizer_didFinishSpeechUtterance_(self, _synth: object, utterance: object) -> None:
        self._owner.ended(utterance)

    def speechSynthesizer_didCancelSpeechUtterance_(self, _synth: object, utterance: object) -> None:
        self._owner.ended(utterance)


class MacSpeaker:
    def __init__(self, language: Callable[[], str]) -> None:
        self._language = language
        self._synth = AVFoundation.AVSpeechSynthesizer.alloc().init()
        self._delegate = _Delegate.alloc().initWithOwner_(self)
        self._synth.setDelegate_(self._delegate)
        self._busy = False
        self._current: object | None = None

    def say(self, text: str) -> None:
        self._busy = True
        AppHelper.callAfter(self._speak, text)

    def speaking(self) -> bool:
        return self._busy

    def stop(self) -> None:
        self._busy = False
        AppHelper.callAfter(self._cut)

    def ended(self, utterance: object) -> None:
        if utterance == self._current:
            self._busy = False

    def _speak(self, text: str) -> None:
        utterance = AVFoundation.AVSpeechUtterance.speechUtteranceWithString_(text)
        voice = AVFoundation.AVSpeechSynthesisVoice.voiceWithLanguage_(self._language())
        if voice is not None:
            utterance.setVoice_(voice)
        utterance.setVolume_(VOLUME)
        self._current = utterance
        self._synth.speakUtterance_(utterance)

    def _cut(self) -> None:
        self._synth.stopSpeakingAtBoundary_(AVFoundation.AVSpeechBoundaryImmediate)
