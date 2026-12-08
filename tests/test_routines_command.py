"""Saving a setup by voice, running it, and forgetting it."""

from pathlib import Path

import pytest

from sayso.brain.routines import parse_forget, parse_save
from sayso.storage.routines import Routine, RoutineStore
from tests.fakes import FakeBackend, RecordingProvider
from tests.rig import CHROME, FINDER, NOTES, Rig, make_rig

SENTINEL = "sentinelname"


def build(tmp_path: Path, said: str, store: RoutineStore | None, running=(CHROME, NOTES, FINDER)) -> Rig:  # noqa: ANN001
    backend = FakeBackend(front=NOTES, running=running)
    return make_rig(tmp_path, provider=RecordingProvider(said), backend=backend, routines=store)


def say(rig: Rig) -> None:
    rig.hold(1.0)
    rig.background.run_pending()
    rig.actions.run_pending()


def texts(rig: Rig, kind: str) -> list[str]:
    return [update.text for update in rig.ui.updates if update.kind == kind]


# --- what counts as asking ---


@pytest.mark.parametrize(
    ("said", "name"),
    [
        ("save this setup as work setup", "work setup"),
        ("save my workspace as the study layout", "study layout"),
        ("remember these apps as morning", "morning"),
        ("save the current setup as my work setup", "work setup"),
    ],
)
def test_these_save_a_setup(said: str, name: str) -> None:
    assert parse_save(said) == name


@pytest.mark.parametrize(
    "said",
    ["save as report", "save this as report", "save this file as notes", "save the document"],
)
def test_save_as_for_a_file_is_not_a_routine(said: str) -> None:
    assert parse_save(said) is None


def test_forgetting_is_asked_with_the_word_routine_or_setup() -> None:
    assert parse_forget("forget the work setup routine") == "work setup"
    assert parse_forget("delete my morning workspace") == "morning"
    assert parse_forget("forget it") is None


# --- saving and running ---


def test_saving_keeps_the_open_apps_except_system_ones(tmp_path: Path) -> None:
    store = RoutineStore(tmp_path / "routines.json")
    rig = build(tmp_path, "save this setup as work setup", store)
    say(rig)
    assert store.all() == (Routine("work setup", ("open google chrome", "open notes")),)
    assert texts(rig, "result") and "Saved" in texts(rig, "result")[0]
    assert rig.backend.changes() == []  # nothing was opened or pressed


def test_saying_the_name_then_opens_everything(tmp_path: Path) -> None:
    store = RoutineStore(tmp_path / "routines.json")
    store.add(Routine("work setup", ("open google chrome", "open notes")))
    rig = build(tmp_path, "work setup", store, running=())
    say(rig)
    assert rig.backend.changes().count("activate") == 2


def test_a_name_that_clashes_with_a_built_in_phrase_is_refused(tmp_path: Path) -> None:
    store = RoutineStore(tmp_path / "routines.json")
    rig = build(tmp_path, "save this setup as scroll down", store)
    say(rig)
    assert store.all() == () and texts(rig, "notice")


def test_nothing_to_save_when_only_system_apps_are_open(tmp_path: Path) -> None:
    store = RoutineStore(tmp_path / "routines.json")
    rig = build(tmp_path, "save this setup as work setup", store, running=(FINDER,))
    say(rig)
    assert store.all() == () and "No other apps" in texts(rig, "notice")[0]


def test_forgetting_removes_it_and_says_so(tmp_path: Path) -> None:
    store = RoutineStore(tmp_path / "routines.json")
    store.add(Routine("work setup", ("open notes",)))
    rig = build(tmp_path, "forget the work setup routine", store)
    say(rig)
    assert store.all() == ()


def test_forgetting_something_that_is_not_saved_is_not_swallowed(tmp_path: Path) -> None:
    store = RoutineStore(tmp_path / "routines.json")
    rig = build(tmp_path, "forget the other thing routine", store)
    say(rig)
    assert "No routine" in "".join(texts(rig, "notice") + texts(rig, "result"))


def test_the_name_never_reaches_the_event_log(tmp_path: Path) -> None:
    store = RoutineStore(tmp_path / "routines.json")
    rig = build(tmp_path, f"save this setup as {SENTINEL}", store)
    say(rig)
    assert SENTINEL not in rig.log_path.read_text(encoding="utf-8")
    assert any(e["event"] == "routine_saved" for e in rig.events())


def test_without_a_store_the_words_are_left_to_the_normal_route(tmp_path: Path) -> None:
    rig = build(tmp_path, "save this setup as work setup", None)
    say(rig)
    assert rig.backend.changes() == []
