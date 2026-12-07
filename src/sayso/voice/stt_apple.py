"""Apple on-device speech recognition (macOS only).

Audio never leaves the Mac: recognition is required to run on the device. If the
language model is not downloaded, start() fails instead of using Apple's servers.
Results arrive on a private serial queue, never the main thread.
"""

import threading
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import Foundation
import Speech

from sayso.storage.config import Config
from sayso.voice.audio_base import AudioChunk
from sayso.voice.custom_lm import CustomSpeech
from sayso.voice.heard import Heard, Segment, Stretch, heard_from
from sayso.voice.stt_base import InterimCallback, SpeechError, SpeechTimeout

AUTHORIZED = 3  # SFSpeechRecognizerAuthorizationStatusAuthorized
ASSISTANT_ERROR_DOMAIN = "kAFAssistantErrorDomain"
NO_SPEECH_DETECTED = 1110


def _segment(segment: Any) -> Segment:
    return Segment(
        str(segment.substring()),
        float(segment.timestamp()),
        float(segment.duration()),
        float(segment.confidence()),
        tuple(str(other) for other in segment.alternativeSubstrings() or ()),
    )


def _stretch(result: Any, text: str) -> Stretch:
    """The timing and other hearings Apple gives once a stretch is closed.

    They are only clues: if reading them fails, the words are kept without them.
    """
    try:
        return Stretch(
            text,
            tuple(_segment(item) for item in result.bestTranscription().segments()),
            tuple(str(item.formattedString()) for item in list(result.transcriptions())[1:3]),
        )
    except Exception:  # noqa: BLE001 - never lose what was said over a missing detail
        return Stretch(text)


def compile_custom_model(
    asset: Path, model: Path, vocabulary: Path, done: Callable[[Any], None]
) -> None:
    """Apple builds the model on this Mac; done gets its location, or None."""
    url = Foundation.NSURL.fileURLWithPath_
    configuration = Speech.SFSpeechLanguageModelConfiguration.alloc()
    configuration = configuration.initWithLanguageModel_vocabulary_(
        url(str(model)), url(str(vocabulary))
    )

    def completed(error: Any) -> None:  # the block must return nothing
        done(configuration if error is None else None)

    Speech.SFSpeechLanguageModel.prepareCustomLanguageModelForUrl_configuration_completion_(
        url(str(asset)), configuration, completed
    )


class _Session:
    """One recording. Callbacks for an old session never reach a newer one."""

    def __init__(self, request_id: str, request: Any, recognizer: Any) -> None:
        self.request_id = request_id
        self.request = request
        self.recognizer = recognizer  # must stay alive while the task runs
        self.task: Any = None
        self.done = threading.Event()
        self.text: str | None = None
        self.error: SpeechError | None = None
        self.active = True
        self.closed: tuple[str, ...] = ()  # stretches Apple finished at a pause
        self.stretches: tuple[Stretch, ...] = ()  # their details, and the last one's
        self.tuned = False  # the experimental custom model was used

    def whole(self, latest: str = "") -> str:
        return " ".join(part for part in (*self.closed, latest) if part)

    def heard(self) -> Heard:
        return replace(heard_from(self.text or "", self.stretches), tuned=self.tuned)


def _error_for(error: Any) -> SpeechError | None:
    """None means "no speech was detected": an empty transcript, not a failure."""
    if str(error.domain()) == ASSISTANT_ERROR_DOMAIN and int(error.code()) == NO_SPEECH_DETECTED:
        return None
    return SpeechError(f"recognition failed (code {int(error.code())})")


class AppleSpeechProvider:
    def __init__(
        self, config: Config, vocabulary: Sequence[str], custom: CustomSpeech | None = None
    ) -> None:
        self._custom = custom
        self.on_interim: InterimCallback | None = None
        self._config = config
        self._vocabulary = list(vocabulary)
        self._lock = threading.Lock()
        self._session: _Session | None = None
        self._queue = Foundation.NSOperationQueue.alloc().init()
        self._queue.setMaxConcurrentOperationCount_(1)

    def _recognizer(self) -> Any:
        locale = Foundation.NSLocale.alloc().initWithLocaleIdentifier_(self._config.language)
        return Speech.SFSpeechRecognizer.alloc().initWithLocale_(locale)

    def on_device_supported(self) -> bool:
        recognizer = self._recognizer()
        return recognizer is not None and bool(recognizer.supportsOnDeviceRecognition())

    def start(self, request_id: str) -> None:
        self.abort()
        recognizer = self._recognizer()
        if recognizer is None:
            raise SpeechError("this language is not supported")
        if int(Speech.SFSpeechRecognizer.authorizationStatus()) != AUTHORIZED:
            raise SpeechError("speech recognition permission is not granted")
        if not recognizer.isAvailable():
            raise SpeechError("speech recognition is not available")
        if not recognizer.supportsOnDeviceRecognition():
            raise SpeechError("on-device recognition is not available; download the dictation language")
        recognizer.setQueue_(self._queue)
        request = Speech.SFSpeechAudioBufferRecognitionRequest.alloc().init()
        request.setRequiresOnDeviceRecognition_(True)
        request.setShouldReportPartialResults_(True)
        request.setAddsPunctuation_(False)
        request.setContextualStrings_(self._vocabulary)
        session = _Session(request_id, request, recognizer)
        tuned = None if self._custom is None else self._custom.current()
        if tuned is not None:
            request.setCustomizedLanguageModel_(tuned)
            session.tuned = True
        session.task = recognizer.recognitionTaskWithRequest_resultHandler_(
            request, lambda result, error: self._handle(session, result, error)
        )
        with self._lock:
            self._session = session

    def send(self, request_id: str, chunk: AudioChunk) -> None:
        session = self._session
        if session is not None and session.active and session.request_id == request_id:
            session.request.appendAudioPCMBuffer_(chunk)

    def finish(self, request_id: str) -> Heard:
        with self._lock:
            session = self._session  # stays set while we wait, so abort() can cancel it
        if session is None or session.request_id != request_id:
            raise SpeechError("no recording to finish")
        try:
            session.request.endAudio()
            if not session.done.wait(self._config.speech_timeout_s):
                session.active = False
                session.task.cancel()
                raise SpeechTimeout("no final result in time")
            if not session.active:
                raise SpeechError("cancelled")
            if session.error is not None:
                if session.tuned and self._custom is not None:
                    self._custom.disable()  # carry on as before from the next press
                raise session.error
            return session.heard()
        finally:
            with self._lock:
                if self._session is session:
                    self._session = None

    def abort(self) -> None:
        with self._lock:
            session, self._session = self._session, None
        if session is None:
            return
        session.active = False
        if session.task is not None:
            session.task.cancel()
        session.done.set()

    def _handle(self, session: _Session, result: Any, error: Any) -> None:
        if result is not None:
            text = str(result.bestTranscription().formattedString())
            if result.isFinal():
                session.stretches = (*session.stretches, _stretch(result, text))
                session.text = session.whole(text)
                session.done.set()
                return
            # After a pause Apple closes a stretch (a partial result with metadata) and
            # starts afresh; its final answer holds only the last one.
            if result.speechRecognitionMetadata() is not None:
                session.stretches = (*session.stretches, _stretch(result, text))
                session.closed = (*session.closed, text)
                text = ""
            callback = self.on_interim
            if session.active and callback is not None:
                callback(session.request_id, session.whole(text))
        if error is not None and not session.done.is_set():
            session.error = _error_for(error)
            session.text = session.whole() if session.error is None else None
            session.done.set()
