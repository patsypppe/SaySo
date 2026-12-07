"""A word heard unclearly inside typed text holds the send; the owner can say "send it"."""

from pathlib import Path

from sayso.brain.agent import Agent
from sayso.brain.literal import unsure_in
from sayso.storage.config import Config
from sayso.voice.heard import Heard, Unsure
from tests.fakes import FakeBackend, RecordingProvider, ScriptedModel, call, reply, say
from tests.rig import NOTES, make_rig
from tests.test_dictation_guard import TEXT


def test_unsure_word_inside_the_dictation_counts() -> None:
    assert unsure_in("hello wurld", ("wurld",))


def test_unsure_word_outside_the_dictation_does_not_count() -> None:
    assert not unsure_in("hello world", ("Continue",))


def test_no_dictation_or_no_unsure_words_never_hold() -> None:
    assert not unsure_in(None, ("world",))
    assert not unsure_in("hello world", ())


def test_matching_ignores_case_and_punctuation() -> None:
    assert unsure_in("Hello, World!", ("world",))


def _spoken(tmp_path: Path, heard: Heard, model: ScriptedModel) -> FakeBackend:
    config = Config(listen_mode="hold")
    backend = FakeBackend(front=NOTES, field=TEXT)
    rig = make_rig(
        tmp_path, config=config, backend=backend,
        provider=RecordingProvider(heard), agent=Agent(model, config),
    )
    rig.hold()
    rig.background.run_pending()
    rig.actions.run_pending()
    return backend


def _types_and_sends(text: str) -> ScriptedModel:
    return ScriptedModel(
        reply(
            call("type_text", text=text),
            call("press_keys", keys="return"),
            call("finish", ok=True, message="Sent."),
        ),
        say("Done."),
    )


def test_unsure_word_in_typed_text_types_but_does_not_send(tmp_path: Path) -> None:
    heard = Heard("type hello wurld and send it", unsure=(Unsure("wurld", 0.2),))
    backend = _spoken(tmp_path, heard, _types_and_sends("hello wurld"))
    assert backend.calls_to("insert_text") == ["hello wurld"]
    assert backend.calls_to("press") == []


def test_unsure_word_outside_typed_text_still_sends(tmp_path: Path) -> None:
    heard = Heard("Continue and type hello world and send it", unsure=(Unsure("Continue", 0.2),))
    backend = _spoken(tmp_path, heard, _types_and_sends("hello world"))
    assert backend.calls_to("insert_text") == ["hello world"]
    assert len(backend.calls_to("press")) == 1


def test_clear_speech_sends_normally(tmp_path: Path) -> None:
    backend = _spoken(
        tmp_path, Heard("type hello world and send it"), _types_and_sends("hello world")
    )
    assert len(backend.calls_to("press")) == 1
