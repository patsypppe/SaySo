from pathlib import Path

import pytest

from sayso.brain.router import RouteContext
from sayso.cli import run_cli
from sayso.models import AppInfo
from sayso.storage.config import Config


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


def context() -> RouteContext:
    claude = AppInfo("Claude", "com.anthropic.claudefordesktop")
    return RouteContext((claude,), Config().aliases, Config().sites)


def cli(*argv: str) -> int:
    return run_cli(list(argv), start_app=never_started, context=context)


def test_text_prints_route_and_actions(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli("text", "open", "claude") == 0
    assert capsys.readouterr().out.splitlines() == [
        "route: matched",
        "action: open_app bundle_id=com.anthropic.claudefordesktop name=Claude",
    ]


def test_text_no_match(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli("text", "make a sandwich") == 0
    assert capsys.readouterr().out.splitlines() == ["route: no_match"]


def test_text_prints_the_reason(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli("text", "next tab") == 0
    out = capsys.readouterr().out
    assert out.startswith("route: ambiguous\nreason: No browser")


def test_text_without_words_is_usage(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli("text") == 2
    assert "usage" in capsys.readouterr().err.lower()


def test_replay_routes_the_final_event_not_interim(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    events = tmp_path / "e.jsonl"
    events.write_text(
        '{"t": 0.1, "type": "interim", "text": "scroll down"}\n'
        '{"t": 0.2, "type": "final", "text": "open claude"}\n',
        encoding="utf-8",
    )
    assert cli("replay", str(events)) == 0
    assert "action: open_app" in capsys.readouterr().out


def test_replay_without_final(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    events = tmp_path / "e.jsonl"
    events.write_text('{"t": 0.1, "type": "interim", "text": "scroll down"}\n', encoding="utf-8")
    assert cli("replay", str(events)) == 0
    assert capsys.readouterr().out.strip() == "no final transcript; nothing would run"


def test_replay_bad_or_missing_file_exits_2_without_traceback_or_content(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli("replay", str(tmp_path / "no")) == 2
    bad = tmp_path / "bad.jsonl"
    bad.write_text("SECRET-CONTENT\n", encoding="utf-8")
    assert cli("replay", str(bad)) == 2
    err = capsys.readouterr().err
    assert "line 1" in err and "SECRET-CONTENT" not in err and "Traceback" not in err


def test_import_env_prints_what_setup_returns(capsys: pytest.CaptureFixture[str]) -> None:
    seen: list[Path] = []

    def setup(path: Path) -> str:
        seen.append(path)
        return "Saved."

    assert run_cli(["import-env", "x/.env"], start_app=never_started, setup=setup) == 0
    assert seen == [Path("x/.env")] and capsys.readouterr().out.strip() == "Saved."


def test_import_env_failure_exits_1_with_the_message(capsys: pytest.CaptureFixture[str]) -> None:
    from sayso.model_setup import SetupError

    def setup(path: Path) -> str:
        raise SetupError("MODEL is missing")

    assert run_cli(["import-env", "x"], start_app=never_started, setup=setup) == 1
    assert "MODEL is missing" in capsys.readouterr().err
