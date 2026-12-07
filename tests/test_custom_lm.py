"""The tuned speech model experiment: the training file and when it is used."""

import json
import zipfile
from pathlib import Path

import pytest

from sayso.models import AppInfo
from sayso.storage.config import Config, Folder, Site
from sayso.storage.eventlog import EventLog
from sayso.voice.custom_lm import (
    MAX_PHRASE_CHARS,
    MAX_PHRASES,
    CustomSpeech,
    command_phrases,
    training_zip,
)
from tests.fakes import FakeClock

CONFIG = Config(
    sites=(Site("git", ("github",), "https://github.com"),),
    aliases={"chrome": "Google Chrome"},
    folders=(Folder("Projects", "/tmp/projects"),),
)


def test_the_phrases_use_the_owners_apps_sites_and_folders() -> None:
    phrases = command_phrases(CONFIG, ["Claude", "Notes"])
    for wanted in ("new tab", "open Claude", "switch to Notes", "open chrome",
                   "open github", "open Projects folder"):  # fmt: skip
        assert wanted in phrases
    assert len(phrases) == len(set(phrases))


def test_phrases_are_cleaned_and_limited() -> None:
    odd = ["Bad\tName\nHere", "x" * 300, "nul\x00name", ""]
    phrases = command_phrases(Config(), [*odd, *(f"App {n}" for n in range(2000))])
    assert len(phrases) == MAX_PHRASES
    assert "open Bad Name Here" in phrases
    for phrase in phrases:
        assert phrase.isprintable() and len(phrase) <= MAX_PHRASE_CHARS


def test_the_training_file_is_a_stored_zip_like_apples_own(tmp_path: Path) -> None:
    path = tmp_path / "commands.bin"
    training_zip(path, ["open Claude", "new\ttab"])
    with zipfile.ZipFile(path) as made:
        assert made.namelist() == ["asset_info.json", "custom-prons", "phrase-count"]
        assert {item.compress_type for item in made.infolist()} == {zipfile.ZIP_STORED}
        info = json.loads(made.read("asset_info.json"))
        lexicon = made.read("custom-prons").decode()
        lines = made.read("phrase-count").decode().splitlines()
    assert info == {
        "locale": "en_US",
        "version": "local.sayso.commands:1",
        "supported_locales": ["eng-USA"],
        "content-list": ["custom-prons", "phrase-count"],
    }
    assert 'alphabet="xsampa"' in lexicon and lexicon.rstrip().endswith("</lexicon>")
    assert lines == ["100\topen Claude", "100\tnew tab"]


class Compiler:
    """Stands in for Apple's prepare step; answers when told to."""

    def __init__(self, result: object = "model", error: Exception | None = None) -> None:
        self.result, self.error = result, error
        self.assets: list[Path] = []

    def __call__(self, asset: Path, model: Path, vocabulary: Path, done) -> None:
        self.assets.append(asset)
        assert asset.exists() and model.parent == asset.parent == vocabulary.parent
        if self.error:
            raise self.error
        done(self.result)


def custom(tmp_path: Path, compiler: Compiler, config: Config) -> CustomSpeech:
    return CustomSpeech(
        config,
        tmp_path / "speech",
        lambda: ["open Claude"],
        compiler,
        EventLog(tmp_path / "events.jsonl", FakeClock(), wall=lambda: 0.0),
        start=lambda job: job(),
    )


def events(tmp_path: Path) -> list[str]:
    path = tmp_path / "events.jsonl"
    return [json.loads(line)["event"] for line in path.read_text().splitlines()] if path.exists() else []


def test_it_is_prepared_once_and_then_used(tmp_path: Path) -> None:
    compiler = Compiler()
    made = custom(tmp_path, compiler, Config(custom_speech_model=True))
    assert made.current() == "model"
    assert made.current() == "model"
    assert len(compiler.assets) == 1 and events(tmp_path) == ["custom_lm_ready"]


@pytest.mark.parametrize(
    "config", [Config(), Config(custom_speech_model=True, language="en-GB")]
)
def test_switched_off_or_another_language_does_nothing(tmp_path: Path, config: Config) -> None:
    compiler = Compiler()
    assert custom(tmp_path, compiler, config).current() is None
    assert not compiler.assets and not (tmp_path / "speech").exists()


@pytest.mark.parametrize("compiler", [Compiler(result=None), Compiler(error=ValueError("no"))])
def test_a_failure_is_logged_once_and_speech_carries_on(
    tmp_path: Path, compiler: Compiler
) -> None:
    made = custom(tmp_path, compiler, Config(custom_speech_model=True))
    assert made.current() is None and made.current() is None
    assert len(compiler.assets) == 1 and events(tmp_path) == ["custom_lm_failed"]


def test_a_model_that_breaks_recognition_is_dropped(tmp_path: Path) -> None:
    made = custom(tmp_path, Compiler(), Config(custom_speech_model=True))
    assert made.current() == "model"
    made.disable()
    assert made.current() is None
    assert events(tmp_path) == ["custom_lm_ready", "custom_lm_failed"]
