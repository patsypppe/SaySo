"""Teach it once, and it is used where names are looked up."""

from pathlib import Path

from sayso.actions.executor import CancelToken, Executor
from sayso.brain.agent import Agent
from sayso.brain.lessons import Corrections
from sayso.brain.router import RouteContext
from sayso.command import CommandOutcome, CommandRunner
from sayso.models import AppInfo
from sayso.storage.config import Config
from sayso.storage.eventlog import EventLog
from sayso.storage.lessons import LessonStore
from tests.fakes import FakeBackend, FakeClock, ScriptedModel, call, reply

CLAUDE = AppInfo("Claude", "id.claude")
CLAWED = AppInfo("Clawed", "id.clawed")
TERMINAL = AppInfo("Terminal", "com.apple.Terminal")
CHROME = AppInfo("Google Chrome", "com.google.Chrome")
LEARNED = 'Learned: "cloud" means Claude.'


class Desk:
    def __init__(
        self, tmp_path: Path, *, agent: Agent | None = None, config: Config | None = None,
        backend: FakeBackend | None = None,
    ) -> None:
        self.clock = FakeClock()
        self.backend = backend or FakeBackend(front=CHROME)
        self.log_path = tmp_path / "events.jsonl"
        self.lessons = LessonStore(tmp_path / "lessons.json", lambda: "2026-12-04")
        config = config or Config()
        self.runner = CommandRunner(
            lambda: RouteContext(
                (CLAUDE, CLAWED, TERMINAL, CHROME), {}, (), front_app=self.backend.front
            ),
            Executor(self.backend, self.clock, config),
            EventLog(self.log_path, self.clock),
            agent,
            lessons=self.lessons,
            corrections=Corrections(self.clock),
        )

    def say(self, words: str) -> CommandOutcome:
        outcome = self.runner.run(
            "req", words, CancelToken(), starting=lambda _: True, since_release_ms=lambda: 0
        )
        assert outcome is not None
        return outcome

    def opened(self) -> list[str]:
        return [app.name for app in self.backend.calls_to("activate")]  # type: ignore[union-attr]

    def routes(self) -> list[str]:
        import json

        lines = self.log_path.read_text(encoding="utf-8").splitlines()
        return [e["status"] for e in map(json.loads, lines) if e["event"] == "route"]


def test_a_correction_is_learned_opened_and_used_next_time(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.say("open cloud")  # two close names: asked
    outcome = desk.say("no I meant Claude")
    assert outcome.text.endswith(LEARNED) and desk.opened() == ["Claude"]
    assert desk.say("open cloud").text.endswith('(heard "cloud").')
    assert desk.opened() == ["Claude", "Claude"]
    assert desk.routes()[-1] == "matched_lesson"
    logged = desk.log_path.read_text(encoding="utf-8")
    assert "lesson_added" in logged and "cloud" not in logged and "Claude" not in logged


def test_something_unlike_it_teaches_nothing(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.say("open Google Chrome")
    desk.say("no I meant Terminal")
    assert desk.lessons.all() == ()


def test_a_lesson_is_never_used_to_quit_or_to_change_typed_words(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.say("open cloud")
    desk.say("no I meant Claude")
    desk.say("quit cloud")
    assert desk.backend.calls_to("quit") == []
    from sayso.brain.router import route

    context = RouteContext((CLAUDE,), {}, (), lessons={"cloud": desk.lessons.all()[0]})
    assert route("type cloud", context).actions[0].args["text"] == "cloud"


def test_a_correction_must_follow_soon(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    desk.say("open cloud")
    desk.clock.sleep(121)
    desk.say("no I meant Claude")
    assert desk.lessons.all() == ()


def test_switched_off_nothing_is_learned(tmp_path: Path) -> None:
    desk = Desk(tmp_path, config=Config(learn_corrections=False))
    desk.say("open cloud")
    desk.say("no I meant Claude")
    assert desk.lessons.all() == ()


def test_words_said_during_password_entry_are_not_learned_from(tmp_path: Path) -> None:
    desk = Desk(tmp_path, backend=FakeBackend(front=CHROME, secure=True))
    desk.say("open cloud")
    desk.say("no I meant Claude")
    assert desk.lessons.all() == ()


def test_the_model_cannot_teach(tmp_path: Path) -> None:
    asking = reply(
        call("finish", message="no I meant Claude, open cloud?", ok=False, choices=[])
    )
    model = ScriptedModel(asking, asking)
    desk = Desk(tmp_path, agent=Agent(model, Config()))
    desk.say("do that thing")
    desk.say("no I meant Claude")  # only the owner's earlier words count
    assert desk.lessons.all() == ()


def test_the_assistant_is_told_and_may_use_the_lesson(tmp_path: Path) -> None:
    model = ScriptedModel(
        reply(
            call("open_app", name="cloud"),
            call("finish", message="Opened it.", ok=True, choices=[]),
        )
    )
    desk = Desk(tmp_path, agent=Agent(model, Config()))
    desk.say("open cloud")
    desk.say("no I meant Claude")
    desk.say("fire up cloud")
    system = model.requests[0][0]["content"]
    assert '- The owner taught SaySo: "cloud" means the app Claude.' in system
    assert desk.opened()[-1] == "Claude"
