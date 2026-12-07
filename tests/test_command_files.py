"""Opening files by voice, end to end through the command runner, with a pretend Mac."""

from pathlib import Path

from sayso.actions.executor import CancelToken, Executor
from sayso.brain.agent import Agent
from sayso.brain.clarify import Questions
from sayso.brain.files import ListedFiles
from sayso.brain.memory import Memory
from sayso.brain.router import RouteContext
from sayso.command import CommandOutcome, CommandRunner
from sayso.models import AppInfo
from sayso.storage.config import Config, Folder
from sayso.storage.eventlog import EventLog
from tests.fakes import FakeBackend, FakeClock, ScriptedModel, call, reply

CODE = AppInfo("Visual Studio Code", "com.microsoft.VSCode", "/Applications/Visual Studio Code.app")
CHROME = AppInfo("Google Chrome", "com.google.Chrome")
FOLDER = Folder("SaySo", "/Users/me/SaySo")
PATHS = (
    "/Users/me/SaySo/src/sayso/storage/keys.py",
    "/Users/me/SaySo/tests/keys.py",
    "/Users/me/SaySo/src/sayso/brain/router.py",
)


class Desk:
    def __init__(self, tmp_path: Path, model: ScriptedModel | None = None) -> None:
        self.clock = FakeClock()
        self.backend = FakeBackend(front=CHROME, running=(CODE, CHROME))
        config = Config(folders=(FOLDER,))
        self.saved = config.folders
        self.model = model or ScriptedModel()
        self.runner = CommandRunner(
            lambda: RouteContext(
                (CODE, CHROME), {}, (), front_app=self.backend.front, folders=self.saved,
                files=ListedFiles(self.saved, PATHS),
            ),
            Executor(self.backend, self.clock, config),
            EventLog(tmp_path / "events.jsonl", self.clock),
            Agent(self.model, config),
            Memory(self.clock),
            questions=Questions(self.clock),
        )

    def say(self, words: str) -> CommandOutcome:
        outcome = self.runner.run(
            "req", words, CancelToken(), starting=lambda _: True, since_release_ms=lambda: 0
        )
        assert outcome is not None
        return outcome

    def opened(self) -> list[str]:
        return [path for path, _ in self.backend.calls_to("open_file")]  # type: ignore[misc]


def test_open_a_file_in_vs_code_needs_no_model(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    outcome = desk.say("open router py in VS Code")
    assert outcome.text == "Opened router.py in Visual Studio Code."
    assert desk.opened() == ["/Users/me/SaySo/src/sayso/brain/router.py"]
    assert desk.model.requests == []


def test_two_matches_ask_and_a_number_opens_one(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    asked = desk.say("open keys dot py in VS Code")
    assert asked.trace.result == "asked" and desk.opened() == []
    assert desk.say("two").kind == "result"
    assert len(desk.opened()) == 1


def test_the_other_one_opens_the_file_not_picked(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.say("open keys dot py in VS Code")
    desk.say("one")
    first = desk.opened()[0]
    desk.say("the other one")
    assert len(desk.opened()) == 2 and desk.opened()[1] != first


def test_a_removed_folder_means_the_choice_is_gone(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.say("open keys dot py in VS Code")
    desk.saved = ()
    assert "no longer there" in desk.say("one").text
    assert desk.opened() == []


def test_the_assistant_can_open_a_file_too(tmp_path: Path) -> None:
    model = ScriptedModel(
        reply(call("open_file", name="router py", app="VS Code"), call("finish", ok=True, message="Opened.")),
    )
    desk = Desk(tmp_path, model)
    desk.say("please pull up the router module")
    assert desk.opened() == ["/Users/me/SaySo/src/sayso/brain/router.py"]


def test_the_assistant_gets_choices_when_several_files_match(tmp_path: Path) -> None:
    model = ScriptedModel(
        reply(call("open_file", name="keys py", app="")),
        reply(call("finish", ok=False, message="Which keys.py?", choices=["storage", "tests"])),
    )
    desk = Desk(tmp_path, model)
    desk.say("please pull up the keys module")
    assert desk.opened() == []
    assert "Several files match" in str(model.requests[1][-1]["content"])
