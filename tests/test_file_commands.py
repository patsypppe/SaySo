"""Making, renaming, moving, copying and trashing files and folders, on a real folder on disk.

Everything happens in a temporary folder saved as "Desktop". The Trash is pretend: a
temporary folder, so "undo that" can be checked for real.
"""

import os
from pathlib import Path

import pytest

from sayso.actions import file_actions
from sayso.actions.backend_base import FileFacts
from sayso.actions.executor import CancelToken, Executor
from sayso.brain.clarify import Questions
from sayso.brain.memory import Memory
from sayso.brain.places import DiskPlaces
from sayso.brain.router import RouteContext, route
from sayso.command import CommandOutcome, CommandRunner
from sayso.models import Action, ActionName, AppInfo
from sayso.storage.config import Config, Folder
from sayso.storage.eventlog import EventLog
from tests.fakes import FakeBackend, FakeClock

FINDER = AppInfo("Finder", "com.apple.finder")


@pytest.fixture
def desk(tmp_path: Path) -> Path:
    root = tmp_path / "Desktop"
    (root / "Personal Projects" / "SaySo").mkdir(parents=True)
    (root / "Personal Projects" / "notes.md").write_text("hello", encoding="utf-8")
    (root / "Personal Projects" / ".hidden").write_text("x", encoding="utf-8")
    (root / "Archive").mkdir()
    (root / "report.pdf").write_text("pdf", encoding="utf-8")
    return root


def config_for(root: Path, **changes: object) -> Config:
    return Config(folders=(Folder("Desktop", str(root)),), **changes)  # type: ignore[arg-type]


def context(config: Config, **changes: object) -> RouteContext:
    return RouteContext(
        (FINDER,), {}, (), front_app=FINDER, folders=config.folders,
        places=DiskPlaces(lambda: config.folders, FakeClock()), **changes,  # type: ignore[arg-type]
    )


def one(said: str, config: Config, **changes: object) -> Action:
    result = route(said, context(config, **changes))
    assert result.status == "matched", result.reason
    (action,) = result.actions
    return action


def run(action: Action, backend: FakeBackend, config: Config, clock: FakeClock | None = None):  # noqa: ANN201
    return Executor(backend, clock or FakeClock(), config).run(action, CancelToken())


# --- making ---


@pytest.mark.parametrize(
    "said",
    [
        "make a new folder in personal project called test folder",
        "Make a new folder called test folder in personal projects",
        "create a folder named test folder inside the personal projects folder",
    ],
)
def test_a_new_folder_is_made_where_it_was_asked(desk: Path, said: str) -> None:
    config, backend = config_for(desk), FakeBackend(front=FINDER)
    action = one(said, config)
    assert action.name is ActionName.MAKE_FOLDER
    result = run(action, backend, config)
    made = desk / "Personal Projects" / "test folder"
    assert result.status == "verified" and made.is_dir()
    assert result.reason == "Made the folder “test folder” in Personal Projects."
    assert backend.calls_to("reveal") == [str(made)]


def test_a_saved_folder_itself_can_hold_the_new_one(desk: Path) -> None:
    config = config_for(desk)
    run(one("make a new folder called Drafts on the desktop", config), FakeBackend(), config)
    assert (desk / "Drafts").is_dir()


def test_a_new_file_is_empty_and_named_as_spoken(desk: Path) -> None:
    config = config_for(desk)
    result = run(one("make a new file called todo dot md in archive", config), FakeBackend(), config)
    assert (desk / "Archive" / "todo.md").read_text(encoding="utf-8") == ""
    assert result.reason == "Made the file “todo.md” in Archive."


def test_nothing_already_there_is_replaced(desk: Path) -> None:
    config = config_for(desk)
    result = run(one("make a new folder called SaySo in personal projects", config), FakeBackend(), config)
    assert result.status == "blocked" and "already" in result.reason
    assert list((desk / "Personal Projects" / "SaySo").iterdir()) == []


@pytest.mark.parametrize(
    ("said", "reason"),
    [
        ("make a new folder called ideas", "Say where"),
        ("make a new folder called ideas in nowhere land", "No folder called “nowhere land”"),
        ("make a new folder called .secret in archive", "hidden"),
        ("make a new folder called id_rsa in archive", "keys or passwords"),
    ],
)
def test_unclear_or_unsafe_requests_are_answered_plainly(desk: Path, said: str, reason: str) -> None:
    result = route(said, context(config_for(desk)))
    assert result.status == "unsupported" and reason in result.reason


def test_with_no_saved_folder_it_says_how_to_add_one() -> None:
    config = Config()
    result = route("make a new folder called x in desktop", context(config))
    assert result.status == "unsupported" and "Folders" in result.reason


# --- renaming, moving, copying ---


def test_rename_a_folder_and_a_file_keeps_its_kind(desk: Path) -> None:
    config, backend = config_for(desk), FakeBackend()
    run(one("rename saysoo to SaySo App", config), backend, config)  # a near name is fine
    assert (desk / "Personal Projects" / "SaySo App").is_dir()
    result = run(one("rename report dot pdf to final report", config), backend, config)
    assert (desk / "final report.pdf").exists() and result.reason == "Renamed “report.pdf” to “final report.pdf”."


def test_rename_never_lands_on_another_item(desk: Path) -> None:
    config = config_for(desk)
    (desk / "Archive" / "a.txt").write_text("a", encoding="utf-8")
    (desk / "Archive" / "b.txt").write_text("b", encoding="utf-8")
    result = run(one("rename a dot txt to b dot txt", config), FakeBackend(), config)
    assert result.status == "blocked" and (desk / "Archive" / "b.txt").read_text(encoding="utf-8") == "b"


def test_move_a_file_into_a_folder(desk: Path) -> None:
    config = config_for(desk)
    result = run(one("move notes dot md to archive", config), FakeBackend(), config)
    assert (desk / "Archive" / "notes.md").exists() and not (desk / "Personal Projects" / "notes.md").exists()
    assert result.reason == "Moved “notes.md” to Archive."


def test_a_folder_never_goes_inside_itself(desk: Path) -> None:
    config = config_for(desk)
    action = Action(ActionName.MOVE_ITEM, {
        "path": str(desk / "Personal Projects"), "folder": str(desk / "Personal Projects" / "SaySo"),
    })  # fmt: skip
    assert run(action, FakeBackend(), config).status == "blocked"
    assert (desk / "Personal Projects" / "SaySo").is_dir()


def test_duplicate_like_finder(desk: Path) -> None:
    config = config_for(desk)
    backend = FakeBackend()
    run(one("duplicate report dot pdf", config), backend, config)
    run(one("make a copy of report dot pdf", config), backend, config)
    assert (desk / "report copy.pdf").exists() and (desk / "report copy 2.pdf").exists()


def test_a_huge_folder_is_not_copied(desk: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(file_actions, "MAX_COPY_ITEMS", 1)
    config = config_for(desk)
    result = run(one("duplicate the personal projects folder", config), FakeBackend(), config)
    assert result.status == "blocked" and not (desk / "Personal Projects copy").exists()


# --- the Trash and undo ---


def test_trash_and_bring_it_back(desk: Path) -> None:
    config, backend, clock = config_for(desk), FakeBackend(), FakeClock()
    executor = Executor(backend, clock, config)
    trashed = executor.run(one("move report dot pdf to the trash", config), CancelToken())
    assert "undo that" in trashed.reason and not (desk / "report.pdf").exists()
    back = executor.run(Action(ActionName.UNDO_FILE_CHANGE), CancelToken())
    assert back.reason == "Brought “report.pdf” back from the Trash."
    assert (desk / "report.pdf").read_text(encoding="utf-8") == "pdf"


def test_undo_puts_back_a_rename_and_a_move(desk: Path) -> None:
    config, backend = config_for(desk), FakeBackend()
    executor = Executor(backend, FakeClock(), config)
    executor.run(one("move notes dot md to archive", config), CancelToken())
    executor.run(one("rename report dot pdf to final", config), CancelToken())
    executor.run(Action(ActionName.UNDO_FILE_CHANGE), CancelToken())
    executor.run(Action(ActionName.UNDO_FILE_CHANGE), CancelToken())
    assert (desk / "report.pdf").exists() and (desk / "Personal Projects" / "notes.md").exists()


def test_undo_takes_back_a_new_folder_only_while_it_is_empty(desk: Path) -> None:
    config = config_for(desk)
    executor = Executor(FakeBackend(), FakeClock(), config)
    executor.run(one("make a new folder called keep in archive", config), CancelToken())
    (desk / "Archive" / "keep" / "work.txt").write_text("mine", encoding="utf-8")
    result = executor.run(Action(ActionName.UNDO_FILE_CHANGE), CancelToken())
    assert result.status == "blocked" and (desk / "Archive" / "keep" / "work.txt").exists()
    executor.run(one("make a new folder called empty one in archive", config), CancelToken())
    assert executor.run(Action(ActionName.UNDO_FILE_CHANGE), CancelToken()).status == "verified"
    assert not (desk / "Archive" / "empty one").exists()


def test_an_old_change_or_none_is_not_undone(desk: Path) -> None:
    config, clock = config_for(desk), FakeClock()
    executor = Executor(FakeBackend(), clock, config)
    assert executor.run(Action(ActionName.UNDO_FILE_CHANGE), CancelToken()).reason == "There is no file change to undo."
    executor.run(one("move notes dot md to archive", config), CancelToken())
    clock.sleep(11 * 60)
    assert executor.run(Action(ActionName.UNDO_FILE_CHANGE), CancelToken()).status == "blocked"
    assert (desk / "Archive" / "notes.md").exists()


# --- looking ---


def test_list_shows_folders_first_and_no_hidden_files(desk: Path) -> None:
    config = config_for(desk)
    result = run(one("what's in personal projects", config), FakeBackend(), config)
    assert result.reason == "Personal Projects has 2 items.\nSaySo, notes.md"


def test_list_a_long_folder_says_how_many_more(desk: Path) -> None:
    for number in range(12):
        (desk / "Archive" / f"f{number:02}.txt").write_text("", encoding="utf-8")
    config = config_for(desk)
    result = run(one("what is in the archive folder", config), FakeBackend(), config)
    assert result.reason.startswith("Archive has 12 items.\nf00.txt") and result.reason.endswith("and 4 more")


def test_reveal_and_copy_the_path(desk: Path) -> None:
    config, backend = config_for(desk), FakeBackend()
    run(one("where is notes dot md", config), backend, config)
    run(one("copy the path of notes dot md", config), backend, config)
    path = str(desk / "Personal Projects" / "notes.md")
    assert backend.calls_to("reveal") == [path] and backend.calls_to("set_clipboard") == [path]


# --- safety ---


def test_nothing_outside_the_saved_folders_is_touched(desk: Path, tmp_path: Path) -> None:
    outside = tmp_path / "elsewhere.txt"
    outside.write_text("x", encoding="utf-8")
    config, backend = config_for(desk), FakeBackend()
    for action in (
        Action(ActionName.TRASH_ITEM, {"path": str(outside)}),
        Action(ActionName.RENAME_ITEM, {"path": str(outside), "new_name": "y.txt"}),
        Action(ActionName.MOVE_ITEM, {"path": str(desk / "report.pdf"), "folder": str(tmp_path)}),
        Action(ActionName.MAKE_FOLDER, {"name": "x", "folder": str(tmp_path)}),
    ):
        assert run(action, backend, config).status == "blocked"
    assert outside.exists() and (desk / "report.pdf").exists() and not (tmp_path / "x").exists()
    assert backend.calls_to("trash") == []


def test_a_link_cannot_lead_out_of_a_saved_folder(desk: Path, tmp_path: Path) -> None:
    secret = tmp_path / "secret"
    secret.mkdir()
    os.symlink(secret, desk / "shortcut")
    config = config_for(desk)
    result = run(Action(ActionName.MAKE_FOLDER, {"name": "x", "folder": str(desk / "shortcut")}), FakeBackend(), config)
    assert result.status == "blocked" and not (secret / "x").exists()
    assert run(Action(ActionName.TRASH_ITEM, {"path": str(desk / "shortcut")}), FakeBackend(), config).status == "blocked"


def test_the_saved_folder_itself_stays_put(desk: Path) -> None:
    config = config_for(desk)
    result = route("move the desktop folder to the trash", context(config))
    assert result.status == "unsupported" and "where they are" in result.reason
    assert run(Action(ActionName.TRASH_ITEM, {"path": str(desk)}), FakeBackend(), config).status == "blocked"
    assert desk.is_dir()


def test_key_files_and_apps_are_left_alone(desk: Path) -> None:
    (desk / "id_rsa").write_text("key", encoding="utf-8")
    (desk / "Tool.app").mkdir()
    backend = FakeBackend(facts={str(desk / "Tool.app"): FileFacts(regular=False, package=True)})
    config = config_for(desk)
    assert run(Action(ActionName.TRASH_ITEM, {"path": str(desk / "id_rsa")}), backend, config).status == "blocked"
    assert run(Action(ActionName.TRASH_ITEM, {"path": str(desk / "Tool.app")}), backend, config).status == "blocked"
    assert backend.calls_to("trash") == []


def test_a_folder_removed_from_settings_is_off_limits_at_once(desk: Path) -> None:
    action = one("make a new folder called late in archive", config_for(desk))
    assert run(action, FakeBackend(), Config()).status == "blocked"
    assert not (desk / "Archive" / "late").exists()


def test_a_cancel_changes_nothing(desk: Path) -> None:
    config = config_for(desk)
    token = CancelToken()
    token.cancel()
    Executor(FakeBackend(), FakeClock(), config).run(one("move report dot pdf to the trash", config), token)
    assert (desk / "report.pdf").exists()


def test_finder_switched_off_means_no_finder_window(desk: Path) -> None:
    config, backend = config_for(desk, blocked_apps=(FINDER.bundle_id,)), FakeBackend()
    assert run(one("make a new folder called quiet in archive", config), backend, config).status == "verified"
    assert backend.calls_to("reveal") == []
    assert run(one("where is notes dot md", config), backend, config).status == "blocked"


@pytest.mark.parametrize(
    ("said", "name"),
    [
        ("move this window to the left", ActionName.ARRANGE_WINDOW),
        ("move to the top", ActionName.SCROLL),
        ("undo that", ActionName.UNDO),
    ],
)
def test_other_commands_are_not_taken_for_files(desk: Path, said: str, name: ActionName) -> None:
    assert route(said, context(config_for(desk))).actions[0].name is name


def test_screen_words_with_no_such_file_go_on_to_the_assistant(desk: Path) -> None:
    for said in ("move the cursor to the end", "where is the settings button", "what's in the news today"):
        assert route(said, context(config_for(desk))).status == "no_match"


def test_delete_that_never_means_a_file(desk: Path) -> None:
    item = str(desk / "report.pdf")
    result = route("delete that", context(config_for(desk), last_item=item, file_undo=True))
    assert all(action.name is not ActionName.TRASH_ITEM for action in result.actions)


def test_two_folders_with_one_name_are_asked_about(desk: Path) -> None:
    (desk / "Archive" / "SaySo").mkdir()
    result = route("rename sayso to old", context(config_for(desk)))
    assert result.status == "ambiguous"
    assert [choice.label for choice in result.choices] == [
        "SaySo (in Desktop/Archive)", "SaySo (in Desktop/Personal Projects)",
    ]


# --- through the command runner: "undo that" and "it" follow a file command ---


class Runner:
    def __init__(self, root: Path, tmp_path: Path) -> None:
        clock = FakeClock()
        self.config = config_for(root)
        self.backend = FakeBackend(front=FINDER)
        self.runner = CommandRunner(
            lambda: context(self.config),
            Executor(self.backend, clock, self.config),
            EventLog(tmp_path / "events.jsonl", clock),
            memory=Memory(clock),
            questions=Questions(clock),
        )
        self.log = tmp_path / "events.jsonl"

    def say(self, words: str) -> CommandOutcome:
        outcome = self.runner.run("req", words, CancelToken(), starting=lambda _: True, since_release_ms=lambda: 0)
        assert outcome is not None
        return outcome


def test_undo_that_right_after_making_a_folder_takes_it_back(desk: Path, tmp_path: Path) -> None:
    desk_runner = Runner(desk, tmp_path)
    made = desk_runner.say("make a new folder in personal project called test folder")
    assert made.text == "Made the folder “test folder” in Personal Projects."
    assert desk_runner.say("undo that").text == "Took back “test folder”. It is in the Trash."
    assert not (desk / "Personal Projects" / "test folder").exists()
    assert "test folder" not in desk_runner.log.read_text(encoding="utf-8")  # no names in the log


def test_it_means_the_item_just_made(desk: Path, tmp_path: Path) -> None:
    desk_runner = Runner(desk, tmp_path)
    desk_runner.say("make a new folder called scratch in archive")
    desk_runner.say("move it to the trash")
    assert not (desk / "Archive" / "scratch").exists()
    assert desk_runner.say("undo that").text == "Brought “scratch” back from the Trash."
    assert (desk / "Archive" / "scratch").is_dir()


def test_a_choice_is_answered_by_number(desk: Path, tmp_path: Path) -> None:
    (desk / "Archive" / "SaySo").mkdir()
    desk_runner = Runner(desk, tmp_path)
    asked = desk_runner.say("rename sayso to old sayso")
    assert asked.trace.result == "asked" and "1. SaySo (in Desktop/Archive)" in asked.text
    desk_runner.say("two")
    assert (desk / "Personal Projects" / "old sayso").is_dir() and (desk / "Archive" / "SaySo").is_dir()


def test_nothing_goes_inside_an_app_and_hidden_items_stay_put(desk: Path) -> None:
    (desk / "Tool.app").mkdir()
    (desk / ".secret").write_text("x", encoding="utf-8")
    backend = FakeBackend(facts={str(desk / "Tool.app"): FileFacts(regular=False, package=True)})
    config = config_for(desk)
    into_app = Action(ActionName.MOVE_ITEM, {"path": str(desk / "report.pdf"), "folder": str(desk / "Tool.app")})
    assert run(into_app, backend, config).status == "blocked" and (desk / "report.pdf").exists()
    assert run(Action(ActionName.TRASH_ITEM, {"path": str(desk / ".secret")}), backend, config).status == "blocked"
    assert (desk / ".secret").exists()


def test_file_results_are_spoken_without_the_names(desk: Path, tmp_path: Path) -> None:
    from sayso.voice.speak import spoken_text

    desk_runner = Runner(desk, tmp_path)
    made = desk_runner.say("make a new folder called private plans in archive")
    assert spoken_text(made, secure=False) == "Folder made."
    listed = desk_runner.say("what's in personal projects")
    assert spoken_text(listed, secure=False) == "It's on screen."
