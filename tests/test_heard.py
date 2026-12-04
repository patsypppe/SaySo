"""What speech recognition gave: the words, where the speaker paused, and the doubts."""

from sayso.voice.heard import Heard, Segment, Stretch, Unsure, heard_from, marked_text


def words(text: str, gaps: dict[int, float] | None = None, **extra: object) -> Stretch:
    """Each word lasts 0.3 s; the next starts 0.05 s later unless a gap is given."""
    start, segments = 0.0, []
    for index, word in enumerate(text.split()):
        segments.append(Segment(word, start, 0.3))
        start += 0.3 + (gaps or {}).get(index, 0.05)
    return Stretch(text, tuple(segments), **extra)  # type: ignore[arg-type]


def test_a_long_gap_between_words_is_marked_with_a_comma() -> None:
    assert marked_text([words("type hello send it", {1: 0.5})]) == "type hello, send it"


def test_a_short_gap_is_not_marked() -> None:
    assert marked_text([words("type hello send it", {1: 0.1})]) is None


def test_the_end_of_a_stretch_is_always_a_pause() -> None:
    assert marked_text([Stretch("type hello"), Stretch("send it")]) == "type hello, send it"


def test_empty_stretches_are_ignored() -> None:
    assert marked_text([words("new tab"), Stretch("")]) is None


def test_segments_that_do_not_rebuild_the_text_are_not_trusted() -> None:
    odd = Stretch("type 21 send it", (Segment("type", 0.0, 0.3), Segment("twenty", 2.0, 0.3)))
    assert marked_text([odd]) is None


def test_the_comma_goes_into_the_text_as_it_was_written() -> None:
    stretch = Stretch(
        "Type  Hello send",
        (Segment("type", 0.0, 0.3), Segment("hello", 0.35, 0.3), Segment("send", 1.4, 0.3)),
    )
    assert marked_text([stretch]) == "Type  Hello, send"


def test_other_hearings_keep_the_earlier_stretches() -> None:
    heard = heard_from(
        "open notes now open cloud",
        [Stretch("open notes now"),
         Stretch("open cloud", others=("open Claude", "open cloud", "open clout", "open crowd"))],
    )
    assert heard.alternatives == ("open notes now open Claude", "open notes now open clout")


def test_confidence_is_the_least_sure_word_and_zero_means_unknown() -> None:
    stretch = Stretch(
        "open the cloud",
        (Segment("open", 0.0, 0.3, 0.9), Segment("the", 0.35, 0.3, 0.0),
         Segment("cloud", 0.7, 0.3, 0.31, ("Claude", "clout", "crowd"))),
    )
    heard = heard_from("open the cloud", [stretch])
    assert heard.confidence == 0.31
    assert heard.unsure == (Unsure("cloud", 0.31, ("Claude", "clout")),)


def test_without_details_only_the_words_are_kept() -> None:
    assert heard_from("new tab", []) == Heard("new tab")
    assert heard_from("new tab", [Stretch("new tab")]) == Heard("new tab")


def test_the_clues_for_the_test_records_leave_out_what_is_missing() -> None:
    assert Heard("new tab").clues() == {}
    heard = Heard("open cloud", ("open Claude",), 0.314159, (Unsure("cloud", 0.3, ()),), "open, cloud")
    assert heard.clues() == {
        "alternatives": ["open Claude"], "confidence": 0.31, "unsure": ["cloud"],
        "marked": "open, cloud",
    }
