"""Chunks for keystrokes, and which "type ..." phrases are instructions, not dictation."""

import pytest

from sayso.actions.keys import text_chunks
from sayso.brain.router import RouteContext, route

CONTEXT = RouteContext((), {}, ())


@pytest.mark.parametrize("text", ["", "a", "x" * 45, "a" + "\N{GRINNING FACE}" * 30])
def test_chunks_rebuild_the_text_without_splitting_a_character(text: str) -> None:
    chunks = text_chunks(text)
    assert "".join(chunks) == text
    assert all(0 < len(chunk.encode("utf-16-le")) // 2 <= 20 for chunk in chunks)


@pytest.mark.parametrize(
    "words",
    [
        "type a new message what's today's date",
        "Type new chat and ask about the weather",
        "type out a new message saying hi",
        "type hello and send it",
        "type see you soon and press enter",
        "type hello and send.",
        "type hello then send",
        "type hello and then send it",
        "Type hello, send it.",
        "type hello. Send.",
        "type hello and send the message",
        "type hello and send it to Claude",
        "type hello and submit",
        "type hello and hit send",
        "type hello and then press enter",
    ],
)
def test_instructions_go_to_the_agent(words: str) -> None:
    assert route(words, CONTEXT).status == "no_match"


@pytest.mark.parametrize(
    "words",
    [
        "type hello",
        "type new year resolutions",
        "type a newer message",
        "type I will send it tomorrow",
        "type what is today's date",
        "type can you send it",
        "type we should talk and send them an invite",
        "type the form is ready to submit",
        "type then we left",
    ],
)
def test_plain_dictation_is_still_typed_at_once(words: str) -> None:
    result = route(words, CONTEXT)
    assert result.status == "matched"
    assert result.actions[0].args["text"] == words.removeprefix("type ")


def test_the_assistant_is_told_that_asking_means_sending() -> None:
    from sayso.brain.agent import SYSTEM

    rules = " ".join(SYSTEM.split())
    assert "To ask or tell someone" in rules and "press return" in rules
    assert "do not send it" in rules


def test_after_plain_typing_the_result_says_how_to_send() -> None:
    from sayso.actions.describe import describe
    from sayso.models import Action, ActionName, ActionResult

    action = Action(ActionName.TYPE_TEXT, {"text": "private words"})
    for status in ("verified", "sent_unconfirmed"):
        said = describe(action, ActionResult(status))
        assert said.startswith("Typed, not sent.") and "send it" in said
        assert "private words" not in said


@pytest.mark.parametrize(
    ("words", "marked", "typed"),
    [
        ("type hello send it", "type hello, send it", None),
        ("type hello send it", "type, hello, send it", None),
        ("type can you send it", "type can you send it", "can you send it"),
        ("type hello and send it", None, None),
        ("type hello send it", None, "hello send it"),
        ("type hello there friend", "type hello, there friend", "hello there friend"),
    ],
)
def test_a_pause_before_send_it_makes_it_an_instruction(
    words: str, marked: str | None, typed: str | None
) -> None:
    result = route(words, CONTEXT, marked=marked)
    if typed is None:
        assert result.status == "no_match"
    else:
        assert result.actions[0].args["text"] == typed  # never any commas that were not said


def test_utf16_units_match_the_codec_without_loading_it() -> None:
    from sayso.actions.keys import utf16_units

    for text in ("hello", "café", "日本語", "👍🏽 ok", "", "a\u200db"):
        assert utf16_units(text) == len(text.encode("utf-16-le")) // 2
