"""An experiment: teach Apple's recogniser the owner's command phrases.

SaySo writes the training file itself, in the layout Apple's Swift exporter uses.
That layout is not documented, so it is off by default and any failure only means
recognition runs as before. No macOS imports here.
"""

import json
import threading
import zipfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from sayso.storage.config import Config
from sayso.storage.eventlog import EventLog
from sayso.voice.vocabulary import COMMAND_WORDS

LANGUAGE = "en-US"
MAX_PHRASES, MAX_PHRASE_CHARS = 1000, 100
PHRASE_WEIGHT = 100
ASSET_INFO = {
    "locale": "en_US",
    "version": "local.sayso.commands:1",
    "supported_locales": ["eng-USA"],
    "content-list": ["custom-prons", "phrase-count"],
}
# No pronunciations of our own: an empty W3C lexicon.
LEXICON = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<lexicon version="1.0" xmlns="http://www.w3.org/2005/01/pronunciation-lexicon" '
    'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
    'xsi:schemaLocation="http://www.w3.org/2005/01/pronunciation-lexicon '
    'http://www.w3.org/TR/2007/CR-pronunciation-lexicon-20071212/pls.xsd" '
    'alphabet="xsampa" xml:lang="en_US">\n\n</lexicon>'
)
APP_COMMANDS = ("open {}", "switch to {}", "quit {}", "close {}")

# compile(asset, model, vocabulary, done): done gets what a request needs, or None.
Compile = Callable[[Path, Path, Path, Callable[[Any], None]], None]


def default_speech_cache() -> Path:
    return Path.home() / "Library" / "Caches" / "SaySo" / "speech"


def _clean(phrase: str) -> str:
    """One line with no tabs, or nothing."""
    text = " ".join(phrase.split())
    return text if text.isprintable() and len(text) <= MAX_PHRASE_CHARS else ""


def command_phrases(config: Config, app_names: Sequence[str]) -> list[str]:
    apps = [name for raw in (*config.aliases, *app_names) if (name := _clean(raw))]
    raw = [
        *COMMAND_WORDS,
        *(f"open {name}" for site in config.sites for name in site.names),
        *(f"open {folder.name} folder" for folder in config.folders),
        *(command.format(app) for command in APP_COMMANDS for app in apps),
    ]
    return list(dict.fromkeys(text for phrase in raw if (text := _clean(phrase))))[:MAX_PHRASES]


def training_zip(path: Path, phrases: Sequence[str]) -> None:
    counts = "".join(f"{PHRASE_WEIGHT}\t{' '.join(phrase.split())}\n" for phrase in phrases)
    members = {
        "asset_info.json": json.dumps(ASSET_INFO, indent=2),
        "custom-prons": LEXICON,
        "phrase-count": counts,
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as made:
        for name, content in members.items():
            made.writestr(zipfile.ZipInfo(name), content)


def _in_background(job: Callable[[], None]) -> None:
    threading.Thread(target=job, daemon=True, name="sayso-speech-model").start()


class CustomSpeech:
    """Prepares the model once per run, and only while the switch is on."""

    def __init__(
        self,
        config: Config,
        folder: Path,
        phrases: Callable[[], Sequence[str]],
        compile_model: Compile,
        log: EventLog,
        *,
        start: Callable[[Callable[[], None]], None] = _in_background,
    ) -> None:
        self._config = config
        self._folder = folder
        self._phrases = phrases
        self._compile = compile_model
        self._log = log
        self._start = start
        self._lock = threading.Lock()
        self._started = False
        self._failed = False
        self._model: Any = None

    def current(self) -> Any:
        """What a recognition request needs, or None. Never waits."""
        if not self._config.custom_speech_model or self._config.language != LANGUAGE:
            return None
        with self._lock:
            first, self._started = not self._started, True
        if first:
            self._start(self._prepare)
        return None if self._failed else self._model

    def disable(self) -> None:
        with self._lock:
            already, self._failed = self._failed, True
        if not already:
            self._log.log(None, "custom_lm_failed")

    def _prepare(self) -> None:
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            asset = self._folder / "commands.bin"
            training_zip(asset, self._phrases())
            self._compile(asset, self._folder / "model", self._folder / "vocabulary", self._done)
        except Exception:  # noqa: BLE001 - a thread boundary: SaySo works without the model
            self.disable()

    def _done(self, model: Any) -> None:
        if model is None:
            self.disable()
            return
        self._model = model
        self._log.log(None, "custom_lm_ready")
