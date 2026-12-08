"""The routines page: add one by typing its steps, remove it, see what is saved."""

import json
from pathlib import Path

from sayso.models import AppInfo
from sayso.storage.config import Config
from sayso.storage.live import LiveConfig
from sayso.storage.routines import Routine, RoutineStore
from sayso.ui.settings_model import SettingsService


def service(tmp_path: Path, store: RoutineStore | None) -> SettingsService:
    return SettingsService(
        LiveConfig(Config()),
        tmp_path / "config.json",
        apps=lambda: (AppInfo("Notes", "com.apple.Notes"),),
        permissions=lambda: [],
        pick_folder=lambda: None,
        transcripts_on=lambda: False,
        set_transcripts=lambda on: None,
        delete_transcripts=lambda: None,
        open_logs=lambda: None,
        request_permission=lambda name: None,
        on_change=lambda old, new: None,
        locked=None,
        model_ready=True,
        routines=store,
    )


def send(made: SettingsService, **message: object) -> dict:
    return made.handle(json.dumps(message))


def test_adding_a_routine_from_typed_steps(tmp_path: Path) -> None:
    store = RoutineStore(tmp_path / "r.json")
    state = send(service(tmp_path, store), type="add_routine", name="Work Setup",
                 steps="slack, notes and github")
    assert state["error"] == ""
    assert state["routines"] == [
        {"name": "work setup", "steps": ["open slack", "open notes", "open github"]}
    ]


def test_a_bad_name_shows_a_sentence_and_saves_nothing(tmp_path: Path) -> None:
    store = RoutineStore(tmp_path / "r.json")
    state = send(service(tmp_path, store), type="add_routine", name="scroll down", steps="slack")
    assert "cannot start with" in state["error"] and store.all() == ()


def test_steps_that_are_not_openings_are_refused(tmp_path: Path) -> None:
    store = RoutineStore(tmp_path / "r.json")
    state = send(service(tmp_path, store), type="add_routine", name="x", steps="quit slack")
    assert state["error"] and store.all() == ()


def test_removing_and_forgetting_all(tmp_path: Path) -> None:
    store = RoutineStore(tmp_path / "r.json")
    store.add(Routine("a", ("open slack",)))
    store.add(Routine("b", ("open notes",)))
    made = service(tmp_path, store)
    assert [r["name"] for r in send(made, type="remove_routine", name="a")["routines"]] == ["b"]
    assert send(made, type="clear_routines")["routines"] == []


def test_a_damaged_file_is_reported_not_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "r.json"
    path.write_text("{bad", encoding="utf-8")
    made = service(tmp_path, RoutineStore(path))
    state = send(made, type="add_routine", name="work", steps="slack")
    assert state["error"] and state["routines_warning"]
    assert path.read_text(encoding="utf-8") == "{bad"


def test_without_a_store_the_page_is_simply_empty(tmp_path: Path) -> None:
    assert service(tmp_path, None).state()["routines"] == []


def test_the_state_lists_suggestions_from_history_only(tmp_path: Path) -> None:
    from sayso.storage.history import HistoryStore

    history = HistoryStore(tmp_path / "h.json", lambda: True)
    for _ in range(3):
        history.add("get ready for standup", result="ok", steps=["open Slack"], tokens=800)
    made = service(tmp_path, None)
    assert made.state()["suggestions"] == []
    made = SettingsService(
        LiveConfig(Config()), tmp_path / "config.json", apps=lambda: (), permissions=lambda: [],
        pick_folder=lambda: None, transcripts_on=lambda: False, set_transcripts=lambda on: None,
        delete_transcripts=lambda: None, open_logs=lambda: None, request_permission=lambda n: None,
        on_change=lambda old, new: None, locked=None, model_ready=True, history=history,
    )
    assert [s["phrase"] for s in made.state()["suggestions"]] == ["get ready for standup"]
