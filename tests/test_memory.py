"""The next command knows what "it" is: a short memory of recent commands."""

from pathlib import Path

from sayso.actions.executor import CancelToken, Executor
from sayso.brain.agent import Agent
from sayso.brain.memory import KEEP, KEEP_S, Memory
from sayso.brain.router import RouteContext
from sayso.command import CommandRunner
from sayso.models import FocusedField
from sayso.storage.config import Config
from sayso.storage.eventlog import EventLog
from tests.fakes import FakeBackend, FakeClock, RecordingProvider, ScriptedModel, call, reply
from tests.rig import NOTES, make_rig

TEXT = FocusedField("AXTextArea", "", True)
SECRET = FocusedField("AXTextField", "AXSecureTextField", True)


def make(tmp_path: Path, backend: FakeBackend, model: ScriptedModel):
    clock = FakeClock()
    config = Config()
    runner = CommandRunner(
        lambda: RouteContext((NOTES,), config.aliases, config.sites, front_app=backend.front_app()),
        Executor(backend, clock, config),
        EventLog(tmp_path / "events.jsonl", clock),
        Agent(model, config),
        Memory(clock),
    )

    def say(words: str) -> None:
        runner.run("r", words, CancelToken(), starting=lambda _: True, since_release_ms=lambda: 0)

    return say, clock


def system_prompt(model: ScriptedModel) -> str:
    return str(model.requests[-1][0]["content"])


def send_it() -> dict[str, object]:
    return reply(call("press_keys", keys="return"), call("finish", message="Sent.", ok=True))


def test_send_it_knows_what_was_just_typed(tmp_path: Path) -> None:
    backend = FakeBackend(front=NOTES, field=TEXT)
    model = ScriptedModel(send_it())
    say, _ = make(tmp_path, backend, model)
    say("type hello there")
    say("now make that bold")
    assert "type hello there" in system_prompt(model) and "Notes" in system_prompt(model)
    assert model.requests[-1][1]["content"] == "now make that bold"
    assert backend.changes() == ["insert_text", "press"]


def test_send_it_after_typing_needs_no_model(tmp_path: Path) -> None:
    backend = FakeBackend(front=NOTES, field=TEXT)
    model = ScriptedModel()
    say, _ = make(tmp_path, backend, model)
    say("type hello there")
    say("send it")
    assert model.requests == []
    assert backend.changes() == ["insert_text", "press"]


def test_the_first_command_has_no_memory(tmp_path: Path) -> None:
    model = ScriptedModel()
    say, _ = make(tmp_path, FakeBackend(front=NOTES), model)
    say("send it")
    assert "Earlier requests" not in system_prompt(model)


def test_memory_expires(tmp_path: Path) -> None:
    model = ScriptedModel()
    say, clock = make(tmp_path, FakeBackend(front=NOTES, field=TEXT), model)
    say("type hello there")
    clock.sleep(KEEP_S + 1)
    say("send it")
    assert "hello there" not in system_prompt(model)


def test_only_the_latest_commands_are_kept(tmp_path: Path) -> None:
    model = ScriptedModel()
    say, _ = make(tmp_path, FakeBackend(front=NOTES, field=TEXT), model)
    for number in range(KEEP + 1):
        say(f"type word{number}")
    say("now make that bold")
    assert "word0" not in system_prompt(model) and f"word{KEEP}" in system_prompt(model)


def test_refused_typing_is_never_remembered(tmp_path: Path) -> None:
    backend = FakeBackend(front=NOTES, field=SECRET)
    model = ScriptedModel()
    say, _ = make(tmp_path, backend, model)
    say("type hunter2")
    say("send it")
    assert "hunter2" not in str(model.requests)


def test_an_agent_command_is_remembered_and_the_log_holds_no_words(tmp_path: Path) -> None:
    model = ScriptedModel(
        reply(call("press_keys", keys="cmd+n"), call("finish", message="Done.", ok=True))
    )
    say, _ = make(tmp_path, FakeBackend(front=NOTES), model)
    say("start me a fresh sentinelwords")
    say("do that again")
    assert "fresh sentinelwords" in system_prompt(model)
    assert "press cmd+n" in system_prompt(model)
    assert "sentinelwords" not in (tmp_path / "events.jsonl").read_text(encoding="utf-8")


def test_the_app_remembers_between_key_presses(tmp_path: Path) -> None:
    model = ScriptedModel()
    rig = make_rig(
        tmp_path,
        provider=RecordingProvider("start me a fresh note"),
        backend=FakeBackend(front=NOTES),
        agent=Agent(model, Config()),
    )
    for _ in range(2):
        rig.hold(1.0)
        rig.background.run_pending()
        rig.actions.run_pending()
    assert len(model.requests) == 2
    assert "start me a fresh note" in system_prompt(model)


def test_the_answer_to_a_question_is_understood(tmp_path: Path) -> None:
    model = ScriptedModel(reply(call("finish", message="Which app do you mean?", ok=False)))
    say, _ = make(tmp_path, FakeBackend(front=NOTES), model)
    say("start me a fresh one")
    say("the notes one")
    assert 'SaySo asked: "Which app do you mean?"' in system_prompt(model)
    assert "start me a fresh one" in system_prompt(model)


def test_only_questions_are_remembered_from_the_reply(tmp_path: Path) -> None:
    model = ScriptedModel(reply(call("finish", message="There is no such menu.", ok=False)))
    say, _ = make(tmp_path, FakeBackend(front=NOTES), model)
    say("start me a fresh one")
    say("try again")
    assert "no such menu" not in system_prompt(model)


def test_summary_names_the_thing_and_subject() -> None:
    from sayso.brain.memory import Memory
    from tests.fakes import FakeClock

    memory = Memory(FakeClock())
    memory.add(
        "open router py", "Visual Studio Code", ("open router.py",), True,
        thing="Visual Studio Code (keys.py, SaySo)", subject="router.py",
    )
    line = memory.summary().splitlines()[-1]
    assert line.startswith("- in Visual Studio Code (keys.py, SaySo): ")
    assert "/Users" not in line


def test_turns_without_a_thing_read_as_before() -> None:
    from sayso.brain.memory import Memory
    from tests.fakes import FakeClock

    memory = Memory(FakeClock())
    memory.add("scroll down", "Notes", ("scroll down",), True)
    assert memory.summary().splitlines()[-1].startswith("- in Notes: ")
