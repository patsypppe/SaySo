"""How one message is laid out on the overlay card: a title, a quieter detail, a corner note."""

import pytest

from sayso.brain.clarify import question_text
from sayso.models import Choice
from sayso.ui.overlay_text import Card, card


def test_a_short_result_is_just_a_title() -> None:
    assert card("Opened Notes.") == Card("Opened Notes.")


def test_tokens_move_to_the_corner() -> None:
    assert card("Done. (1,234 tokens)") == Card("Done.", meta="1,234 tokens")


def test_the_heard_note_becomes_the_detail() -> None:
    assert card('Opened Notes (heard "nodes").') == Card("Opened Notes.", detail="Heard “nodes”")


def test_a_question_becomes_a_list_of_choices() -> None:
    text = question_text((Choice("Claude", None), Choice("Clock", None)))
    assert card(text) == Card("Which one?", detail="Say a number, or “cancel”.", choices=("Claude", "Clock"))


def test_later_lines_are_the_detail() -> None:
    assert card("“Short.”\nSay “keep it” to use it.") == Card("“Short.”", detail="Say “keep it” to use it.")


def test_a_long_line_is_split_after_its_first_sentence() -> None:
    text = "Typed, not sent. Some words may be wrong, so check it and say “send it” when it looks right."
    assert card(text) == Card("Typed, not sent.", detail=text.removeprefix("Typed, not sent. "))


@pytest.mark.parametrize("text", ["", "   ", "Working…", "Say a command"])
def test_plain_short_words_are_left_alone(text: str) -> None:
    assert card(text) == Card(text.strip())


def test_everything_at_once() -> None:
    text = 'Typed “hi” (heard "hey").\nCheck it first. (12 tokens)'
    assert card(text) == Card("Typed “hi”.", detail="Check it first. Heard “hey”", meta="12 tokens")


def test_a_refusal_leads_with_the_reason_and_shows_the_words_below() -> None:
    text = '"make a new folder called x in nowhere": No folder called “nowhere” in your saved folders.'
    assert card(text) == Card(
        "No folder called “nowhere” in your saved folders.",
        detail="You said “make a new folder called x in nowhere”",
    )
