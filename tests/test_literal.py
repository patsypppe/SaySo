"""When words after "type" are dictation, and when the owner wants text composed."""

import pytest

from sayso.brain.literal import (
    find_dictation,
    find_search,
    is_literal,
    may_send,
    plain,
    wants_compose,
)


def typed(text: str) -> str | None:
    found = find_dictation(text)
    return None if found is None else found.text


def test_plain_type_types_the_rest():
    found = find_dictation("type hello world")
    assert found is not None and found.whole and found.text == "hello world"


def test_now_type_types_the_rest():
    found = find_dictation("Now type answer for lead code 145")
    assert found is not None and found.whole and found.text == "answer for lead code 145"


def test_can_you_type_types_the_rest():
    assert typed("can you type hello there") == "hello there"


def test_three_lead_words_then_type():
    assert typed("okay so now type buy milk") == "buy milk"


def test_four_lead_words_is_not_dictation():
    assert find_dictation("okay so now also well type buy milk") is None


def test_one_misheard_word_before_a_capital_type_still_types():
    found = find_dictation("Were Type what's the answer")
    assert found is not None and found.whole and found.text == "what's the answer"


@pytest.mark.parametrize(
    "words",
    ["change type to bold", "what type of file is this", "blood type o", "Change the font type to bold"],
)
def test_type_in_the_middle_of_other_words_is_not_dictation(words):
    assert find_dictation(words) is None


@pytest.mark.parametrize("words", ["I Type fast", "What Type is this", "The Type is wrong"])
def test_pronoun_or_article_before_a_capital_type_is_not_dictation(words):
    assert find_dictation(words) is None


def test_mid_sentence_and_type_is_a_partial_dictation():
    found = find_dictation("Continue from the previous message and type what's the answer for lead code 145")
    assert found is not None
    assert not found.whole
    assert found.text == "what's the answer for lead code 145"


def test_send_clause_is_cut_and_remembered():
    found = find_dictation("type hello and send it")
    assert found is not None and found.text == "hello" and found.send


def test_place_clause_is_cut_and_remembered():
    found = find_dictation("type hello in the search bar")
    assert found is not None and found.text == "hello" and found.place


def test_new_message_is_an_instruction():
    found = find_dictation("type a new message to Sam")
    assert found is not None and found.instruction


def test_terminal_place_is_flagged():
    found = find_dictation("now type ls in the terminal")
    assert found is not None and found.terminal


@pytest.mark.parametrize("words", ["compose an answer for leetcode 145", "please draft a reply", "now compose a poem"])
def test_compose_and_draft_are_never_dictation(words):
    assert wants_compose(words)
    assert find_dictation(words) is None


def test_type_compose_a_song_is_dictation():
    assert typed("type compose a song") == "compose a song"
    assert not wants_compose("type compose a song")


def test_question_words_are_still_dictation():
    assert typed("type give me the answer for leetcode 145") == "give me the answer for leetcode 145"


def test_plain_ignores_case_and_punctuation():
    assert plain("What's the  Answer?!") == plain("what's the answer")


def test_may_send_only_counts_words_outside_the_dictation():
    assert may_send("ask Claude what is two plus two")
    assert may_send("type hello and send it")
    assert not may_send("type go into GPU programming")
    assert not may_send("now type please send help")
    assert not may_send("type hello")


def test_search_accepts_lead_words():
    assert find_search("now search google for cats") == "cats"
    assert find_search("search google for cats") == "cats"
    assert find_search("search for cats") is None


def test_is_literal():
    assert is_literal("now type hi")
    assert is_literal("search google for cats")
    assert not is_literal("open notes")
