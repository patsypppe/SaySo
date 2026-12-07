"""Long commands must not get more and more expensive, and must not circle forever."""

from sayso.models import AppInfo, FocusedField, Screen, ScreenElement
from tests.fakes import FakeBackend, ScriptedModel, call, reply, say
from tests.test_agent import NOTES, run

SCREEN = Screen("Window", (ScreenElement("AXButton", "Compose", ""),))


def tool_texts(messages: list[dict[str, object]]) -> list[str]:
    return [str(m["content"]) for m in messages if m.get("role") == "tool"]


def test_older_screens_are_left_out_of_later_requests() -> None:
    model = ScriptedModel(
        reply(call("read_screen")),
        reply(call("press_keys", keys="tab")),
        reply(call("read_screen")),
        say("Done."),
    )
    run(model, FakeBackend(front=NOTES, screen=SCREEN, field=FocusedField("AXTextField", "", True)))
    last = tool_texts(model.requests[-1])
    assert "older screen" in last[0] and "Compose" not in last[0]
    assert "Compose" in last[2]  # the newest screen is kept whole


def test_only_screens_are_trimmed_other_results_stay() -> None:
    model = ScriptedModel(reply(call("list_menu")), reply(call("read_screen")), say("Done."))
    run(model, FakeBackend(front=NOTES, screen=SCREEN, menus=[("File", "Save")]))
    last = tool_texts(model.requests[-1])
    assert "File > Save" in last[0] and "Compose" in last[1]


def test_reading_the_screen_again_and_again_stops_the_command() -> None:
    model = ScriptedModel(*[reply(call("read_screen")) for _ in range(8)])
    outcome, _, steps = run(model, FakeBackend(front=NOTES, screen=SCREEN))
    assert not outcome.ok and "find that" in outcome.message
    assert steps.count("read_screen") == 3


def test_a_real_action_between_reads_resets_the_count() -> None:
    model = ScriptedModel(
        reply(call("read_screen")), reply(call("read_screen")), reply(call("press_keys", keys="tab")),
        reply(call("read_screen")), reply(call("read_screen")), say("Done."),
    )
    outcome, _, steps = run(
        model, FakeBackend(front=NOTES, screen=SCREEN, field=FocusedField("AXTextField", "", True))
    )
    assert steps.count("read_screen") == 4 and outcome.message == "Done."
