"""Saying a routine's name opens everything in it, and nothing else."""

from dataclasses import replace

import pytest

from sayso.brain.router import RouteContext, route
from sayso.models import ActionName, AppInfo
from sayso.storage.config import Config, Folder, Site
from sayso.storage.routines import Routine, key_of

SLACK = AppInfo("Slack", "com.tinyspeck.slackmacgap", "/Applications/Slack.app")
NOTES = AppInfo("Notes", "com.apple.Notes", "/System/Applications/Notes.app")
CHROME = AppInfo("Google Chrome", "com.google.Chrome", "/Applications/Google Chrome.app")
GITHUB = Site("github", ("GitHub",), "https://github.com/")
PROJECTS = Folder("Projects", "/Users/me/Projects")


def context(*routines: Routine, front: AppInfo = NOTES) -> RouteContext:
    return RouteContext(
        (SLACK, NOTES, CHROME),
        Config().aliases,
        (GITHUB,),
        front_app=front,
        folders=(PROJECTS,),
        routines={key_of(r.name): r for r in routines},
    )


WORK = Routine("work setup", ("open slack", "open github", "open projects folder"))


def test_the_name_alone_runs_every_step_in_order() -> None:
    result = route("work setup", context(WORK))
    assert result.status == "matched"
    assert [a.name for a in result.actions] == [
        ActionName.OPEN_APP, ActionName.OPEN_SITE, ActionName.OPEN_FOLDER,
    ]
    assert result.actions[0].args["name"] == "Slack"


@pytest.mark.parametrize(
    "said",
    ["run work setup", "start my work setup", "launch the work setup", "set up my work setup",
     "Work Setup, please", "do work setup"],
)
def test_these_ways_of_asking_run_it(said: str) -> None:
    assert route(said, context(WORK)).status == "matched"


def test_open_plus_the_name_still_means_an_app_not_a_routine() -> None:
    routine = Routine("notes", ("open slack",))
    result = route("open notes", context(routine))
    assert [a.args["name"] for a in result.actions] == ["Notes"]


def test_a_step_that_can_no_longer_be_found_is_skipped_and_mentioned() -> None:
    routine = Routine("work setup", ("open slack", "open zoomzoom"))
    result = route("work setup", context(routine))
    assert [a.args["name"] for a in result.actions] == ["Slack"]
    assert "1 step" in result.note


def test_a_routine_with_nothing_left_to_open_says_so() -> None:
    result = route("work setup", context(Routine("work setup", ("open zoomzoom",))))
    assert result.status == "unsupported" and "work setup" in result.reason


def test_steps_that_are_not_openings_are_never_run() -> None:
    # A hand-edited file cannot sneak in anything but opening: these are all refused.
    routine = Routine("sneaky", ("open slack", "quit notes", "type hello", "scroll down"))
    result = route("sneaky", context(routine))
    assert [a.name for a in result.actions] == [ActionName.OPEN_APP]


def test_a_routine_cannot_start_another_routine() -> None:
    inner = Routine("inner", ("open slack",))
    outer = Routine("outer", ("open inner", "open notes"))
    result = route("outer", context(inner, outer))
    assert [a.args["name"] for a in result.actions] == ["Notes"]


def test_built_in_phrases_win_over_a_routine_of_the_same_name() -> None:
    result = route("undo", replace(context(), routines={"undo": Routine("undo", ("open slack",))}))
    assert [a.name for a in result.actions] == [ActionName.UNDO]


def test_without_routines_nothing_changes() -> None:
    assert route("work setup", context()).status == "no_match"
