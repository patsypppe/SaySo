"""Routines: a name the owner says that opens several apps, sites or folders."""

from pathlib import Path

import pytest

from sayso.storage.routines import (
    MAX_STEPS,
    Routine,
    RoutineError,
    RoutineStore,
    checked,
    parse_steps,
)


def make(tmp_path: Path) -> RoutineStore:
    return RoutineStore(tmp_path / "routines.json")


def test_a_saved_routine_is_there_after_a_restart(tmp_path: Path) -> None:
    store = make(tmp_path)
    assert store.add(Routine("work setup", ("open slack", "open projects folder")))
    again = make(tmp_path)
    assert again.all() == (Routine("work setup", ("open slack", "open projects folder")),)


def test_the_same_name_replaces_the_old_routine(tmp_path: Path) -> None:
    store = make(tmp_path)
    store.add(Routine("Work Setup", ("open slack",)))
    store.add(Routine("work setup", ("open notes",)))
    assert [r.steps for r in store.all()] == [("open notes",)]


def test_remove_and_clear(tmp_path: Path) -> None:
    store = make(tmp_path)
    store.add(Routine("a", ("open slack",)))
    store.add(Routine("b", ("open notes",)))
    assert store.remove("A")
    assert [r.name for r in store.all()] == ["b"]
    store.clear()
    assert store.all() == ()


@pytest.mark.parametrize(
    "steps",
    [
        (),
        ("quit slack",),
        ("type hello",),
        ("open " + "x" * 80,),
        ("open slack",) * (MAX_STEPS + 1),
        ("press enter",),
    ],
)
def test_only_short_open_steps_are_allowed(steps: tuple[str, ...]) -> None:
    with pytest.raises(RoutineError):
        checked(Routine("work", steps))


@pytest.mark.parametrize("name", ["", "x" * 50, "one two three four five six", "undo", "scroll down"])
def test_names_must_be_short_and_not_a_built_in_phrase(name: str) -> None:
    with pytest.raises(RoutineError):
        checked(Routine(name, ("open slack",)))


def test_switch_to_counts_as_an_open_step() -> None:
    assert checked(Routine("work", ("Switch to Slack",))).steps == ("switch to slack",)


def test_steps_are_one_per_line_or_separated_by_commas_and_and() -> None:
    assert parse_steps("slack\nopen notes\nprojects folder") == (
        "open slack", "open notes", "open projects folder",
    )
    assert parse_steps("slack, notes and github") == ("open slack", "open notes", "open github")


def test_a_damaged_file_is_left_alone_and_routines_are_off(tmp_path: Path) -> None:
    path = tmp_path / "routines.json"
    path.write_text("{nope", encoding="utf-8")
    store = RoutineStore(path)
    assert store.warning is not None and store.all() == ()
    assert not store.add(Routine("work", ("open slack",)))
    assert path.read_text(encoding="utf-8") == "{nope"


def test_the_file_is_private_to_the_owner(tmp_path: Path) -> None:
    store = make(tmp_path)
    store.add(Routine("work", ("open slack",)))
    assert (tmp_path / "routines.json").stat().st_mode & 0o077 == 0
