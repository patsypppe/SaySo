import json
from pathlib import Path

import pytest

from sayso.scoring import load_heard, load_phrases, normalize, score

PHRASES_FILE = Path(__file__).parents[1] / "evals" / "phrases.jsonl"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Open Chrome.", "open chrome"),
        ("  open   a  NEW tab ", "open a new tab"),
        ("Switch to tab 3!", "switch to tab 3"),
        ("", ""),
        ("   ", ""),
        ("don't", "dont"),
    ],
)
def test_normalize(raw: str, expected: str) -> None:
    assert normalize(raw) == expected


def test_score_counts_exact_matches_and_lists_misses() -> None:
    report = score(["open claude", "next tab"], ["Open Claude.", "next tap"])
    assert report.exact == 1
    assert report.total == 2
    assert report.misses == (("next tab", "next tap"),)


def test_score_word_error_rate_known_values() -> None:
    report = score(["open a new tab"], ["open a new prime"])
    assert report.word_error_rate == pytest.approx(0.25)
    assert score(["open a new tab"], ["open a new tab"]).word_error_rate == 0.0
    assert score(["open a new tab"], [""]).word_error_rate == pytest.approx(1.0)


def test_score_unequal_lengths_reports_missing_as_misses() -> None:
    report = score(["one", "two", "three"], ["one"])
    assert report.exact == 1
    assert report.total == 3
    assert report.misses == (("two", ""), ("three", ""))


def test_score_extra_heard_lines_are_counted_not_scored() -> None:
    report = score(["one"], ["one", "stray", "more"])
    assert report.exact == 1
    assert report.extra == 2


def test_score_with_no_phrases_is_empty() -> None:
    report = score([], [])
    assert (report.exact, report.total, report.word_error_rate) == (0, 0, 0.0)


def test_load_phrases_reads_expected_field(tmp_path: Path) -> None:
    path = tmp_path / "p.jsonl"
    path.write_text('{"expected": "open claude"}\n{"expected": "next tab"}\n', encoding="utf-8")
    assert load_phrases(path) == ["open claude", "next tab"]


def test_load_heard_reads_heard_field(tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl"
    path.write_text('{"heard": "open claude"}\n{"heard": ""}\n', encoding="utf-8")
    assert load_heard(path) == ["open claude", ""]


def test_bad_line_names_the_line_number_without_echoing_content(tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl"
    path.write_text('{"heard": "ok"}\nSECRET-CONTENT not json\n', encoding="utf-8")
    with pytest.raises(ValueError, match="line 2") as error:
        load_heard(path)
    assert "SECRET-CONTENT" not in str(error.value)


def test_missing_field_is_a_value_error(tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl"
    path.write_text('{"other": 1}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="line 1"):
        load_heard(path)


def test_phrases_file_is_valid_jsonl_with_unique_phrases() -> None:
    phrases = load_phrases(PHRASES_FILE)
    assert 25 <= len(phrases) <= 100
    normalized = [normalize(phrase) for phrase in phrases]
    assert all(normalized)
    assert len(set(normalized)) == len(normalized)
    for line in PHRASES_FILE.read_text(encoding="utf-8").splitlines():
        assert set(json.loads(line)) == {"expected"}


def test_run_reports_counts_rate_and_misses(tmp_path: Path) -> None:
    from sayso.scoring import run

    phrases = tmp_path / "p.jsonl"
    heard = tmp_path / "t.jsonl"
    phrases.write_text('{"expected": "next tab"}\n{"expected": "open claude"}\n', encoding="utf-8")
    heard.write_text('{"heard": "next tap"}\n{"heard": "open claude"}\n', encoding="utf-8")
    report = run(phrases, heard)
    assert "1 of 2" in report
    assert "next tab" in report
    assert "next tap" in report
