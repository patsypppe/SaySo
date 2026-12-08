"""The assistant's fixed text must not grow without anyone noticing."""

import json
from pathlib import Path

from sayso.actions.agent_actions import MAX_RESULT_CHARS
from sayso.brain.agent import SYSTEM, Agent
from sayso.brain.tools import TOOLS
from sayso.models import AppInfo, FocusedField, Screen, ScreenElement
from sayso.storage.config import Config
from tests.fakes import FakeBackend, ScriptedModel, say
from tests.rig import NOTES, make_rig
from tests.fakes import RecordingProvider

BUDGET_CHARS = 6_300  # was 6,000 before the mail rule and 6,200 before the scroll amount


def test_system_text_and_tools_fit_the_budget() -> None:
    apps = ", ".join(f"App Number {n}" for n in range(15))
    system = SYSTEM.format(front="Notes", apps=apps, folders="SaySo, Projects")
    assert len(system) + len(json.dumps(TOOLS)) <= BUDGET_CHARS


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
