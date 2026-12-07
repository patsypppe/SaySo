"""Names that were nearly heard right."""

import pytest

from sayso.brain.fuzzy import compact, pick, rank, similarity, sound_key

APPS = ("Claude", "ChatGPT", "1Password", "Notes", "Google Chrome", "Finder", "Safari", "Mail")
NAMES = tuple((name, name) for name in APPS)


def winner(spoken: str, names: tuple[tuple[str, str], ...] = NAMES) -> str | None:
    best = pick(rank(spoken, names))
    return None if best is None else best.target


@pytest.mark.parametrize(
    ("spoken", "name"),
    [("cloud", "Claude"), ("chat gpt", "ChatGPT"), ("one password", "1Password"),
     ("the notes app", "Notes"), ("note", "Notes"), ("safary", "Safari")],
)
def test_a_clear_near_miss_is_picked(spoken: str, name: str) -> None:
    assert winner(spoken) == name


def test_compact_and_sound_forms() -> None:
    assert compact("The One Password app") == "1password"
    assert sound_key("cloud") == sound_key("claude") == "klt"
    assert sound_key("phone") == sound_key("fone")
    assert similarity("cloud", "Claude") == pytest.approx(0.92)
    assert similarity("Notes", "notes") == 1.0


def test_two_close_names_are_offered_not_picked() -> None:
    names = (("Claude", "a"), ("Clawed", "b"))
    assert winner("cloud", names) is None
    assert {item.target for item in rank("cloud", names)} == {"a", "b"}


def test_one_choice_per_target_and_at_most_three() -> None:
    names = tuple((name, "same") for name in ("Notes", "Note"))
    assert len(rank("notes", names)) == 1
    many = tuple((f"Notes {n}", n) for n in range(9))
    assert len(rank("notes", many)) <= 3


@pytest.mark.parametrize(
    "spoken",
    ["nt", "notes and mail", "mail then notes", "notes in chrome", "my favourite notes app please",
     "a new window", "new document", "another one"],
)
def test_short_words_and_sentences_are_not_guessed_at(spoken: str) -> None:
    assert rank(spoken, NAMES) == ()


def test_something_quite_different_matches_nothing() -> None:
    assert rank("the weather today", NAMES) == ()


@pytest.mark.parametrize(
    ("spoken", "name"), [("code", "Xcode"), ("slack", "Clock"), ("email", "Mail")]
)
def test_a_different_first_letter_is_not_a_near_miss(spoken: str, name: str) -> None:
    assert rank(spoken, ((name, name),)) == ()


def test_sounding_the_same_counts_whatever_the_first_letter() -> None:
    assert winner("fotos", (("Photos", "Photos"),)) == "Photos"
