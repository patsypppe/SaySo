import json
from pathlib import Path

import pytest

from sayso.evals.cases import draft_from_records, load_cases

GOOD = {"heard": "open notes", "expect": {"do": [{"step": "open_app", "app": "Notes"}]}}


def write(tmp_path: Path, *lines: object) -> Path:
    path = tmp_path / "cases.jsonl"
    path.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
    return path


def test_cases_load_with_ids_and_defaults(tmp_path: Path) -> None:
    (case,) = load_cases(write(tmp_path, GOOD))
    assert case.id == "line-1" and case.heard == "open notes" and case.alternatives == ()
    assert case.expect == GOOD["expect"] and case.cut_off is False


@pytest.mark.parametrize(
    "bad",
    [
        {"heard": "x"},
        {"heard": 3, "expect": {"ask": True}},
        {"heard": "x", "expect": {"ask": True, "refuse": True}},
        {"heard": "x", "expect": {"do": [{"app": "Notes"}]}},
        {"heard": "x", "expect": {"ask": True}, "mac": {"running": "Notes"}},
        ["secretword"],
    ],
)
def test_a_bad_line_is_named_and_its_words_are_not_repeated(tmp_path: Path, bad: object) -> None:
    with pytest.raises(ValueError, match="line 2") as error:
        load_cases(write(tmp_path, GOOD, bad))
    assert "secretword" not in str(error.value)


def test_drafts_are_prefilled_and_wait_for_a_verdict(tmp_path: Path) -> None:
    drafts = draft_from_records(
        [
            {"v": 2, "heard": "open notes", "at": "2026-12-05T10:00:00Z", "did": ["open_app"],
             "result": "ok", "front_app": "com.apple.Notes"},
            {"heard": ""},
            {"v": 2, "heard": "open it", "result": "asked", "did": []},
        ]
    )
    assert [d["heard"] for d in drafts] == ["open notes", "open it"]
    assert drafts[0]["expect"] == {"do": [{"step": "open_app"}]} and drafts[0]["verdict"] == "?"
    assert drafts[0]["mac"] == {"front": "com.apple.Notes"}
    assert drafts[1]["expect"] == {"ask": True}
    path = write(tmp_path, *drafts)
    assert all(case.skip == "not labelled" for case in load_cases(path))


def test_before_and_unsure_and_new_mac_keys_parse(tmp_path: Path) -> None:
    mac = {
        "folders": [{"name": "SaySo", "path": "/Users/me/SaySo"}],
        "files": ["/Users/me/SaySo/a.py"],
        "document": "/Users/me/SaySo/a.py",
        "controls": [["AXButton", "Run"]],
    }
    (case,) = load_cases(write(tmp_path, {**GOOD, "before": ["type hi"], "unsure": ["Peru"], "mac": mac}))
    assert case.before == ("type hi",) and case.unsure == ("Peru",)
    assert case.mac["document"] == "/Users/me/SaySo/a.py"


@pytest.mark.parametrize(
    "mac",
    [{"folders": "SaySo"}, {"folders": [{"name": "x"}]}, {"files": [1]}, {"controls": [["one"]]}],
)
def test_bad_folders_value_names_the_line_only(tmp_path: Path, mac: dict) -> None:
    with pytest.raises(ValueError, match="line 1 is not a valid case") as error:
        load_cases(write(tmp_path, {**GOOD, "mac": mac}))
    assert "SaySo" not in str(error.value)
