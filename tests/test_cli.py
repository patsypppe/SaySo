from pathlib import Path

import pytest

from sayso.cli import run_cli


def never_started() -> int:
    raise AssertionError("the app must not start")


def test_check_flag_prints_imports_ok_and_does_not_start_the_app(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run_cli(["--check"], start_app=never_started, check_modules=("sayso.models",)) == 0
    assert "imports ok" in capsys.readouterr().out


def test_check_flag_fails_when_a_module_cannot_be_imported(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = run_cli(["--check"], start_app=never_started, check_modules=("sayso.does_not_exist",))
    assert code == 1
    assert "sayso.does_not_exist" in capsys.readouterr().err


def test_no_arguments_starts_the_app_and_returns_its_exit_code() -> None:
    assert run_cli([], start_app=lambda: 7) == 7


def test_unknown_arguments_exit_with_code_2_and_usage(capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cli(["bogus"], start_app=never_started) == 2
    assert "usage" in capsys.readouterr().err.lower()


def test_score_prints_the_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    phrases, heard = tmp_path / "p.jsonl", tmp_path / "t.jsonl"
    phrases.write_text('{"expected": "next tab"}\n', encoding="utf-8")
    heard.write_text('{"heard": "next tab"}\n', encoding="utf-8")
    assert run_cli(["score", str(phrases), str(heard)], start_app=never_started) == 0
    assert "1 of 1" in capsys.readouterr().out


def test_score_with_wrong_argument_count_exits_2(capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cli(["score", "only-one"], start_app=never_started) == 2
    assert "usage" in capsys.readouterr().err.lower()


def test_score_with_missing_file_exits_2_without_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = run_cli(["score", str(tmp_path / "no"), str(tmp_path / "no2")], start_app=never_started)
    assert code == 2
    assert "Traceback" not in capsys.readouterr().err


def test_score_with_bad_file_reports_the_line_not_the_content(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    phrases, heard = tmp_path / "p.jsonl", tmp_path / "t.jsonl"
    phrases.write_text('{"expected": "next tab"}\n', encoding="utf-8")
    heard.write_text("SECRET-CONTENT\n", encoding="utf-8")
    assert run_cli(["score", str(phrases), str(heard)], start_app=never_started) == 2
    err = capsys.readouterr().err
    assert "line 1" in err
    assert "SECRET-CONTENT" not in err
