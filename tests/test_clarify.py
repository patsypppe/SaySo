"""Answering "Which one?"."""

import pytest

from sayso.brain.clarify import (
    CANCEL,
    QUESTION_TTL_S,
    PendingQuestion,
    Questions,
    parse_answer,
    question_text,
)
from sayso.models import Choice
from tests.fakes import FakeClock

CHOICES = (Choice("Claude"), Choice("Clock"), Choice("Cloud Mounter"))


@pytest.mark.parametrize(
    ("words", "index"),
    [
        ("one", 0), ("1", 0), ("first", 0), ("1st", 0), ("the first one", 0), ("number one", 0),
        ("Option one.", 0), ("two", 1), ("the second", 1), ("number 3", 2), ("third one please", 2),
        ("Clock", 1), ("cloud mounter", 2), ("claud", 0),
    ],
)
def test_a_choice_can_be_given_by_number_or_name(words: str, index: int) -> None:
    assert parse_answer(words, CHOICES) == index


@pytest.mark.parametrize("words", ["none", "neither", "never mind", "Cancel.", "no", "nevermind"])
def test_it_can_be_called_off(words: str) -> None:
    assert parse_answer(words, CHOICES) == CANCEL


@pytest.mark.parametrize(
    "words", ["four", "5", "open notes", "type one", "no, I meant Chrome", "one more thing"]
)
def test_other_words_are_not_an_answer(words: str) -> None:
    assert parse_answer(words, CHOICES) is None


def test_a_number_beyond_the_choices_is_not_an_answer() -> None:
    assert parse_answer("three", CHOICES[:2]) is None


def test_a_label_with_a_path_is_answered_by_its_name() -> None:
    choices = (Choice("Notes (/Applications/Notes.app)"), Choice("projects folder"))
    assert parse_answer("projects", choices) == 1


def test_the_question_numbers_the_choices() -> None:
    assert question_text(CHOICES[:2]) == "Which one? 1 Claude · 2 Clock. Say a number."
    assert question_text(CHOICES[:1], "Close which?") == "Close which? 1 Claude. Say a number."


def test_a_question_is_answered_once_and_not_after_a_minute() -> None:
    clock = FakeClock()
    questions = Questions(clock)
    assert questions.take() is None
    questions.ask("open cl", CHOICES)
    assert questions.take() == PendingQuestion(0.0, "open cl", CHOICES)
    assert questions.take() is None
    questions.ask("open cl", CHOICES)
    clock.sleep(QUESTION_TTL_S + 1)
    assert questions.take() is None
