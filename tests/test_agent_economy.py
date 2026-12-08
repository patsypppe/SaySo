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


# --- scrolling ---


def test_scrolling_again_and_again_stops_and_says_it_scrolled() -> None:
    model = ScriptedModel(*[reply(call("scroll", direction="down")) for _ in range(8)])
    outcome, _, steps = run(model, FakeBackend(front=NOTES))
    assert outcome.ok and outcome.message.startswith("Scrolled")
    assert steps.count("scroll") == 3 and outcome.reason == "stalled"


def test_reading_the_screen_between_scrolls_resets_the_count() -> None:
    model = ScriptedModel(
        reply(call("scroll", direction="down")), reply(call("scroll", direction="down")),
        reply(call("read_screen")),
        reply(call("scroll", direction="down")), reply(call("scroll", direction="down")),
        say("Done."),
    )
    outcome, _, steps = run(model, FakeBackend(front=NOTES, screen=SCREEN))
    assert steps.count("scroll") == 4 and outcome.message == "Done."


def test_going_all_the_way_is_one_scroll_and_the_result_says_not_to_repeat() -> None:
    model = ScriptedModel(reply(call("scroll", direction="down", amount="edge")), say("Done."))
    _, backend, steps = run(model, FakeBackend(front=NOTES))
    assert steps == ["scroll"] and len(backend.calls_to("scroll")) > 5
    assert "do not scroll again" in tool_texts(model.requests[-1])[0].lower()


def test_a_plain_scroll_result_does_not_claim_how_far_it_went() -> None:
    model = ScriptedModel(reply(call("scroll", direction="down")), say("Done."))
    run(model, FakeBackend(front=NOTES))
    text = tool_texts(model.requests[-1])[0].lower()
    assert "scrolled" in text and "bottom" not in text


def test_an_unknown_scroll_amount_is_refused() -> None:
    model = ScriptedModel(reply(call("scroll", direction="down", amount="huge")), say("Done."))
    _, backend, _ = run(model, FakeBackend(front=NOTES))
    assert backend.calls_to("scroll") == []
    assert "amount" in tool_texts(model.requests[-1])[0]
