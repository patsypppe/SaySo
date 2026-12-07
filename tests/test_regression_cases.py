"""Every failure the owner reported is a saved case, run through the real command path."""

import json
from pathlib import Path

from sayso.evals.cases import load_cases
from sayso.evals.runner import evaluate, load_apps
from sayso.storage.config import Config

ROOT = Path(__file__).resolve().parents[1] / "evals"
CASES = ROOT / "cases.regression.jsonl"
APPS = ROOT / "regression.apps.json"


def test_regression_cases_load() -> None:
    cases = load_cases(CASES)
    assert len(cases) >= 15
    assert len({case.id for case in cases}) == len(cases)
    assert all(case.id.startswith("reg-") for case in cases)


def test_router_regression_cases_all_right() -> None:
    cases = load_cases(CASES)
    report = evaluate(cases, apps=load_apps(APPS), config=Config())
    assert report.misses == ()
    assert report.wrong_action == 0 and report.acted_needlessly == 0
    model_only = sum("model" in case.tags for case in cases)
    assert report.needs_model == model_only
    assert report.right == report.scored


def test_cases_hold_no_real_paths_or_words() -> None:
    text = CASES.read_text(encoding="utf-8")
    assert "/Users/pranav" not in text
    assert all(json.loads(line) for line in text.splitlines() if line.strip())
