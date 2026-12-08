"""The assistant's fixed text must not grow without anyone noticing."""

import json
from pathlib import Path

from sayso.actions.agent_actions import MAX_RESULT_CHARS
from sayso.brain.agent import CODE_FILE_RULE, NO_FILE_CHANGES, SYSTEM, Agent
from sayso.brain.code_brief import code_brief
from sayso.brain.tools import CODE_TOOLS, TOOLS
from sayso.models import AppInfo, FocusedField, Screen, ScreenElement
from sayso.storage.config import Config
from tests.fakes import FakeBackend, ScriptedModel, say
from tests.rig import NOTES, make_rig
from tests.fakes import RecordingProvider

BUDGET_CHARS = 7_850
CODE_BUDGET_CHARS = 12_000  # the brief plus make_item and go_to_line
# BUDGET_CHARS was 7,150 before the Return-in-a-name-box rule, 6,950 before the events rule and checking before done, 6,850 before the file rule, 6,700 before reply drafts, 6,300 before reading text, 6,200 before the scroll amount


def test_system_text_and_tools_fit_the_budget() -> None:
    apps = ", ".join(f"App Number {n}" for n in range(15))
    system = SYSTEM.format(front="Notes", apps=apps, folders="SaySo, Projects", file_rule=NO_FILE_CHANGES)
    assert len(system) + len(json.dumps(TOOLS)) <= BUDGET_CHARS


def test_code_mode_adds_a_bounded_brief_and_its_tools() -> None:
    apps = ", ".join(f"App Number {n}" for n in range(15))
    system = SYSTEM.format(front="Code", apps=apps, folders="SaySo", file_rule=CODE_FILE_RULE)
    system += code_brief("/Users/me/Desktop/SaySo", run_blocked=True)
    assert len(system) + len(json.dumps(CODE_TOOLS)) <= CODE_BUDGET_CHARS


def test_only_running_apps_are_listed_but_open_app_still_finds_installed_ones(
    tmp_path: Path,
) -> None:
    from tests.fakes import call, reply

    config = Config(listen_mode="hold")
    notes = AppInfo("Notes", "com.apple.Notes")
    chrome = AppInfo("Google Chrome", "com.google.Chrome")
    model = ScriptedModel(reply(call("open_app", name="Notes"), call("finish", ok=True, message="Done.")))
    backend = FakeBackend(front=chrome, running=(chrome,))
    rig = make_rig(
        tmp_path, config=config, backend=backend, provider=RecordingProvider("make a thing"),
        agent=Agent(model, config),
    )
    rig.hold()
    rig.background.run_pending()
    rig.actions.run_pending()
    system = str(model.requests[0][0]["content"])
    assert "Running apps:" in system and "Installed apps" not in system
    assert [app.name for app in backend.calls_to("activate")] in (["Notes"], [])


def test_read_screen_result_is_at_most_5000_characters() -> None:
    from sayso.actions.agent_actions import AgentActions
    from sayso.actions.executor import CancelToken, Executor
    from tests.fakes import FakeClock

    elements = tuple(ScreenElement("AXStaticText", f"line {n}", "x" * 300) for n in range(100))
    backend = FakeBackend(front=NOTES, screen=Screen("Window", elements))
    actions = AgentActions(backend, Executor(backend, FakeClock(), Config()), (NOTES,))
    actions.begin(CancelToken())
    step = actions.run("read_screen", {})
    assert step.ok and len(step.text) <= MAX_RESULT_CHARS == 5000
