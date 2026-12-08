"""Code Mode: only the owner switches it on, and then every request goes to the assistant,
briefed for coding, with one extra tool to make files and folders in the open project."""

from pathlib import Path

import pytest

from sayso.actions.agent_actions import AgentActions
from sayso.actions.executor import CancelToken, Executor
from sayso.brain.code_brief import NO_PROJECT, RUN_BLOCKED, code_brief
from sayso.brain.code_mode import CodeMode, parse_toggle
from sayso.brain.tools import CODE_TOOLS, MAKE_ITEM, TOOLS
from sayso.models import AppInfo, FocusedField, FrontDetails
from sayso.storage.config import Config, Folder, load_config
from tests.fakes import FakeBackend, FakeClock, RecordingProvider, ScriptedModel, call, reply
from tests.rig import make_rig

VSCODE = AppInfo("Code", "com.microsoft.VSCode")
EDITOR = FocusedField("AXTextArea", "", True, label="Editor content")


# --- on and off ---


@pytest.mark.parametrize(
    "said", ["code mode on", "code mode", "switch on code mode", "turn code mode on", "start code mode"]
)
def test_these_switch_it_on(said: str) -> None:
    assert parse_toggle(said) is True


@pytest.mark.parametrize(
    "said", ["code mode off", "switch off code mode", "turn code mode off", "exit code mode", "stop code mode"]
)
def test_these_switch_it_off(said: str) -> None:
    assert parse_toggle(said) is False


@pytest.mark.parametrize("said", ["open code", "code review mode", "go to code mode settings", ""])
def test_other_words_are_not_the_switch(said: str) -> None:
    assert parse_toggle(said) is None


def test_it_is_never_on_by_itself() -> None:
    mode = CodeMode()
    assert Config().code_mode is False and mode.is_on(Config().code_mode) is False
    mode.set(True)
    assert mode.is_on(False) is True
    mode.set(False)
    assert mode.is_on(True) is False  # "code mode off" beats the Settings switch for the session


def test_the_old_automatic_setting_is_dropped_quietly(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text('{"code_mode_auto": true}', encoding="utf-8")
    loaded = load_config(path)
    assert loaded.config.code_mode is False and loaded.warning is None


# --- the brief and the tool ---


def test_the_brief_names_only_the_project_folder() -> None:
    brief = code_brief("/Users/me/Desktop/Personal Projects/SaySo", run_blocked=False)
    assert "Project folder: SaySo." in brief and "/Users/me" not in brief
    assert "snake case user name" in brief and "cmd+p" in brief and "make_item" in brief
    assert NO_PROJECT in code_brief("", run_blocked=False)


def test_the_brief_says_when_running_code_is_blocked() -> None:
    assert RUN_BLOCKED in code_brief("", run_blocked=True)
    assert RUN_BLOCKED not in code_brief("", run_blocked=False)


def test_make_item_is_offered_only_in_code_mode() -> None:
    names = [tool["function"]["name"] for tool in CODE_TOOLS]
    assert MAKE_ITEM in names and names[-1] == "finish"
    assert MAKE_ITEM not in [tool["function"]["name"] for tool in TOOLS]


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "Desktop" / "SaySo"
    (root / "src").mkdir(parents=True)
    return root


def actions_for(project: Path, backend: FakeBackend, *, in_project: bool = True) -> AgentActions:
    config = Config(folders=(Folder("Desktop", str(project.parent)),))
    actions = AgentActions(
        backend, Executor(backend, FakeClock(), config), (VSCODE,), project=str(project) if in_project else ""
    )
    actions.begin(CancelToken())
    return actions


def test_make_item_makes_a_file_and_opens_it_in_the_editor(project: Path) -> None:
    backend = FakeBackend(front=VSCODE, field=EDITOR)
    step = actions_for(project, backend).run("make_item", {"kind": "file", "name": "test.py", "folder": "src"})
    assert step.ok and "SaySo/src/test.py" in step.text
    assert (project / "src" / "test.py").is_file()
    assert [path for path, _ in backend.calls_to("open_file")] == [str(project / "src" / "test.py")]


def test_make_item_makes_a_folder_at_the_top(project: Path) -> None:
    step = actions_for(project, FakeBackend(front=VSCODE)).run(
        "make_item", {"kind": "folder", "name": "utils", "folder": ""}
    )
    assert step.ok and (project / "utils").is_dir()


@pytest.mark.parametrize("folder", ["../..", "src/../..", ".git", "missing"])
def test_make_item_stays_inside_the_project(project: Path, folder: str) -> None:
    step = actions_for(project, FakeBackend(front=VSCODE)).run(
        "make_item", {"kind": "file", "name": "x.py", "folder": folder}
    )
    assert not step.ok and list(project.parent.parent.rglob("x.py")) == []


def test_make_item_needs_an_open_project(project: Path) -> None:
    step = actions_for(project, FakeBackend(front=VSCODE), in_project=False).run(
        "make_item", {"kind": "file", "name": "x.py", "folder": ""}
    )
    assert not step.ok


# --- end to end ---


def build(tmp_path: Path, said: str, model: ScriptedModel, *, code_mode: bool):  # noqa: ANN202
    from sayso.brain.agent import Agent

    config = Config(listen_mode="hold", code_mode=code_mode, agent_enabled=True)
    details = FrontDetails("app.py — SaySo", document=str(tmp_path / "SaySo" / "app.py"))
    backend = FakeBackend(front=VSCODE, running=(VSCODE,), field=EDITOR, details=details)
    rig = make_rig(
        tmp_path, provider=RecordingProvider(said), backend=backend, config=config,
        agent=Agent(model, config),
    )
    return rig, backend


def say(rig) -> None:  # noqa: ANN001
    rig.hold(1.0)
    rig.background.run_pending()
    rig.actions.run_pending()


def test_in_code_mode_even_a_known_phrase_goes_to_the_assistant(tmp_path: Path) -> None:
    model = ScriptedModel(reply(call("press_keys", keys="cmd+s"), call("finish", message="Saved.", ok=True)))
    rig, backend = build(tmp_path, "save the file", model, code_mode=True)
    say(rig)
    assert len(model.requests) == 1
    system = model.requests[0][0]["content"]
    assert "Code Mode is on" in system and "make_item" in system
    assert [str(p.key) for p in backend.calls_to("press")] == ["s"]


def test_with_code_mode_off_the_known_phrase_needs_no_assistant(tmp_path: Path) -> None:
    model = ScriptedModel()
    rig, _ = build(tmp_path, "save the file", model, code_mode=False)
    say(rig)
    assert model.requests == []


def test_in_code_mode_spoken_code_need_not_be_typed_word_for_word(tmp_path: Path) -> None:
    model = ScriptedModel(reply(call("type_text", text="user_name"), call("finish", message="Typed.", ok=True)))
    rig, backend = build(tmp_path, "type snake case user name", model, code_mode=True)
    say(rig)
    assert backend.calls_to("insert_text") == ["user_name"]


def test_saying_code_mode_on_explains_what_changes(tmp_path: Path) -> None:
    rig, _ = build(tmp_path, "code mode on", ScriptedModel(), code_mode=False)
    say(rig)
    assert any("Everything you say goes to the assistant" in u.text for u in rig.ui.updates if u.kind == "result")
