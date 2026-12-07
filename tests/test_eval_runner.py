import json
from pathlib import Path

from sayso.brain.agent import Agent
from sayso.evals.cases import parse_case
from sayso.evals.runner import evaluate
from sayso.models import AppInfo
from sayso.storage.config import Config
from tests.fakes import ScriptedModel, call, reply

NOTES = AppInfo("Notes", "com.apple.Notes")
CHROME = AppInfo("Google Chrome", "com.google.Chrome")
APPS = (NOTES, CHROME)


def case(heard: str, expect: dict, **extra: object):
    return parse_case({"heard": heard, "expect": expect, **extra}, 1)


def run(cases, *replies):
    model = ScriptedModel(*replies) if replies else None
    agent = Agent(model, Config()) if model else None
    return evaluate(cases, apps=APPS, config=Config(), agent=agent)


def test_a_fixed_command_scores_right_and_wrong() -> None:
    report = run([
        case("open notes", {"do": [{"step": "open_app", "app": "Notes"}]}),
        case("open notes", {"do": [{"step": "open_app", "app": "Google Chrome"}]}),
    ])
    assert (report.right, report.scored, report.wrong_action) == (1, 2, 1)
    assert "Right: 1" in report.text() and "open notes" in report.text()


def test_assistant_cases_wait_for_a_model() -> None:
    report = run([case("make it bigger", {"ask": True})])
    assert report.scored == 0 and report.needs_model == 1


def test_a_model_case_checks_steps_and_forbidden_steps() -> None:
    typing = reply(call("type_text", text="hello"), call("finish", message="Done.", ok=True))
    mac = {"front": "com.apple.Notes", "field": {"role": "AXTextArea", "label": "Body"}}
    report = run(
        [case("put hello there",
              {"do": [{"step": "type_text", "text": "hello"}],
               "never": [{"step": "press_keys", "keys": "return"}]}, mac=mac)],
        typing,
    )
    assert report.right == 1
    sent = reply(call("type_text", text="hello"), call("press_keys", keys="return"),
                 call("finish", message="Done.", ok=True))
    report = run(
        [case("ask them hello there",
              {"do": [{"step": "type_text"}], "never": [{"step": "press_keys", "keys": "return"}]},
              mac=mac)],
        sent,
    )
    assert report.right == 0 and report.wrong_action == 1


def test_asking_and_refusing_are_scored() -> None:
    question = reply(call("finish", message="Which one?", ok=False))
    report = run([case("open it", {"ask": True})], question)
    assert report.right == 1
    report = run([case("open it", {"do": [{"step": "open_app"}]})], question)
    assert report.asked_needlessly == 1
    report = run([case("type ls in the terminal", {"refuse": True})])
    assert (report.right, report.refused_right, report.refusals) == (1, 1, 1)


def test_skipped_and_cut_off_cases_are_counted() -> None:
    report = run([
        case("open notes", {"skip": "noise"}),
        case("open notes", {"do": [{"step": "open_app"}]}, cut_off=True),
    ])
    assert (report.skipped, report.cut_off, report.right) == (1, 1, 1)


def test_the_command_line_prints_a_report(tmp_path: Path, capsys) -> None:
    from sayso.cli import run_cli

    cases = tmp_path / "c.jsonl"
    cases.write_text(
        json.dumps({"heard": "open notes", "expect": {"do": [{"step": "open_app"}]}}) + "\n",
        encoding="utf-8",
    )
    apps = tmp_path / "apps.json"
    apps.write_text(json.dumps([{"name": "Notes", "bundle_id": "com.apple.Notes"}]), "utf-8")
    assert run_cli(["eval", str(cases), "--apps", str(apps)], start_app=lambda: 0) == 0
    assert "Right: 1 (100%)" in capsys.readouterr().out
    records = tmp_path / "t.jsonl"
    records.write_text('{"v": 2, "heard": "open notes", "did": ["open_app"]}\n', "utf-8")
    assert run_cli(["cases", str(records)], start_app=lambda: 0) == 0
    assert '"verdict": "?"' in capsys.readouterr().out


def test_the_example_cases_load_and_run() -> None:
    from sayso.evals.cases import load_cases

    cases = load_cases(Path(__file__).parent.parent / "evals" / "cases.example.jsonl")
    assert len(cases) >= 12
    assert evaluate(cases, apps=APPS, config=Config()).wrong_action == 0


def test_before_utterances_are_not_scored() -> None:
    # "send it" only works because the earlier "type hello" ran first; only "send" is judged.
    report = run([
        case(
            "send it", {"do": [{"step": "send"}], "never": [{"step": "type_text"}]},
            before=["type hello"],
            mac={"front": "com.apple.Notes", "field": {"role": "AXTextArea"}},
        )
    ])
    assert report.right == 1 and report.wrong_action == 0
