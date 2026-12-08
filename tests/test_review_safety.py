"""Fixes from the Opus review: nothing is sent unless asked, "type" words stay words, and
the owner's lists cannot be turned against them."""

from pathlib import Path

import pytest

from sayso.actions.agent_actions import AgentActions
from sayso.actions.executor import CancelToken, Executor
from sayso.actions.turn_rules import TurnRules
from sayso.brain.agent import Agent
from sayso.brain.followups import wants_nothing
from sayso.brain.literal import find_dictation, may_send
from sayso.models import AppInfo, FocusedField, Screen, ScreenElement
from sayso.storage.config import Config
from tests.fakes import FakeBackend, FakeClock, ScriptedModel, call, reply, say
from tests.rig import NOTES, make_rig
from tests.fakes import RecordingProvider

MAIL = AppInfo("Mail", "com.apple.mail")
CHROME = AppInfo("Google Chrome", "com.google.Chrome")
SCRIPT_EDITOR = AppInfo("Script Editor", "com.apple.ScriptEditor2")
TERMINAL = AppInfo("Terminal", "com.apple.Terminal")
BOX = FocusedField("AXTextArea", "", True)
SCREEN = Screen(
    "Window",
    (ScreenElement("AXButton", "Send", ""), ScreenElement("AXButton", "Bold", "")),
)


def make(backend: FakeBackend, rules: TurnRules, apps: tuple[AppInfo, ...] = (NOTES,)) -> AgentActions:
    actions = AgentActions(backend, Executor(backend, FakeClock(), Config()), apps, rules=rules)
    actions.begin(CancelToken())
    return actions


HOLD = TurnRules(dictated="hello", may_send=False)


# --- one guard for every way of sending ---


def test_clicking_a_send_button_after_typing_is_held() -> None:
    backend = FakeBackend(front=NOTES, field=BOX, screen=SCREEN)
    actions = make(backend, HOLD)
    assert actions.run("type_text", {"text": "hello"}).ok
    actions.run("read_screen", {})
    step = actions.run("click_element", {"id": 1})
    assert not step.ok and step.stop and "send it" in step.text
    assert backend.calls_to("press_element") == []


def test_clicking_something_else_after_typing_still_works() -> None:
    backend = FakeBackend(front=NOTES, field=BOX, screen=SCREEN)
    actions = make(backend, HOLD)
    actions.run("type_text", {"text": "hello"})
    actions.run("read_screen", {})
    assert actions.run("click_element", {"id": 2}).ok


def test_a_send_menu_item_after_typing_is_held() -> None:
    backend = FakeBackend(front=MAIL, field=BOX, menus=[("Message", "Send")])
    actions = make(backend, HOLD, (MAIL,))
    actions.run("type_text", {"text": "hello"})
    step = actions.run("choose_menu_item", {"path": "Message > Send"})
    assert not step.ok and step.stop
    assert backend.calls_to("choose_menu") == []


def test_mails_own_send_key_after_typing_is_held() -> None:
    backend = FakeBackend(front=MAIL, field=BOX)
    actions = make(backend, HOLD, (MAIL,))
    actions.run("type_text", {"text": "hello"})
    step = actions.run("press_keys", {"keys": "cmd+shift+d"})
    assert not step.ok and step.stop
    assert backend.calls_to("press") == []


def test_when_the_owner_asked_to_send_every_way_is_allowed() -> None:
    backend = FakeBackend(front=NOTES, field=BOX, screen=SCREEN)
    actions = make(backend, TurnRules(dictated="hello", may_send=True))
    actions.run("type_text", {"text": "hello"})
    actions.run("read_screen", {})
    assert actions.run("click_element", {"id": 1}).ok


def test_nothing_is_held_when_nothing_was_typed() -> None:
    backend = FakeBackend(front=NOTES, field=BOX, screen=SCREEN)
    actions = make(backend, TurnRules(may_send=False))
    actions.run("read_screen", {})
    assert actions.run("click_element", {"id": 1}).ok


def test_return_after_an_address_is_allowed_only_in_a_recipient_field() -> None:
    to_field = FocusedField("AXComboBox", "", True, label="To")
    chat_box = FocusedField("AXTextArea", "", True, label="Message")
    for field, allowed in ((to_field, True), (chat_box, False)):
        backend = FakeBackend(front=NOTES, field=field)
        actions = make(backend, TurnRules(may_send=False))
        assert actions.run("type_text", {"text": "sam@example.com"}).ok
        assert actions.run("press_keys", {"keys": "return"}).ok is allowed


# --- no driving a terminal or script runner by menu or click ---


@pytest.mark.parametrize("app", [TERMINAL, SCRIPT_EDITOR])
def test_menus_and_clicks_are_refused_in_terminals_and_script_runners(app: AppInfo) -> None:
    backend = FakeBackend(front=app, screen=SCREEN, menus=[("Script", "Run")])
    actions = make(backend, TurnRules(), (app,))
    menu = actions.run("choose_menu_item", {"path": "Script > Run"})
    actions.run("read_screen", {})
    click = actions.run("click_element", {"id": 2})
    assert not menu.ok and not click.ok
    assert backend.calls_to("choose_menu") == [] and backend.calls_to("press_element") == []


# --- "type" words are never obeyed ---


@pytest.mark.parametrize(
    "said",
    [
        "no type what is the capital of France",
        "actually type what is two plus two",
        "I meant type best regards",
        "sorry type hello there",
        "in the chat type what is two plus two",
        "in Slack type hello",
        "into the message box type thanks",
    ],
)
def test_these_lead_ins_still_find_the_dictation(said: str) -> None:
    assert find_dictation(said) is not None


def test_a_place_before_type_keeps_the_words_exact_but_leaves_the_placing_to_the_assistant() -> None:
    found = find_dictation("in the chat type what is two plus two")
    assert found is not None and found.text == "what is two plus two" and not found.whole


@pytest.mark.parametrize(
    "said",
    ["in this file the type of x is wrong", "what type of file is it", "the type is wrong"],
)
def test_ordinary_sentences_with_the_word_type_are_not_dictation(said: str) -> None:
    assert find_dictation(said) is None


@pytest.mark.parametrize(
    "said",
    [
        "okay type see you at the bus stop",
        "and type meet me at the stop",
        "no type what to do next stop",
        "type cancel that",
    ],
)
def test_cancel_words_inside_a_dictation_do_not_cancel_it(said: str) -> None:
    assert not wants_nothing(said)


@pytest.mark.parametrize("said", ["never mind", "cancel that", "open notes and never mind"])
def test_real_cancel_words_still_cancel(said: str) -> None:
    assert wants_nothing(said)


# --- send words count only where they ask for a send ---


@pytest.mark.parametrize(
    "said",
    [
        "write can you send me the report in the chat",
        "go ahead and write hi in the chat",
        "enter my name in the field",
        "put we should message them later in the box",
        "say hello to the team in the chat",
    ],
)
def test_send_words_inside_the_text_do_not_ask_for_a_send(said: str) -> None:
    assert not may_send(said)


@pytest.mark.parametrize(
    "said",
    [
        "send hello to john",
        "ask claude what is the weather",
        "open claude and ask what is the weather",
        "type hello and send it",
        "can you tell sam hello",
        "search for cats",
        "go to youtube dot com",
        "find cheap flights",
    ],
)
def test_real_requests_to_send_still_count(said: str) -> None:
    assert may_send(said)


# --- the assistant must have done something to say it did ---


def agent_run(model: ScriptedModel, backend: FakeBackend | None = None):  # noqa: ANN201
    backend = backend or FakeBackend(front=NOTES)
    actions = AgentActions(backend, Executor(backend, FakeClock(), Config()), (NOTES,))
    steps: list[str] = []
    outcome = Agent(model, Config()).run(
        "do it", actions, CancelToken(),
        thinking=lambda: True, starting=lambda name, phrase: not steps.append(name),
    )
    return outcome, backend, steps


def test_saying_done_with_nothing_done_is_not_a_success() -> None:
    outcome, _, _ = agent_run(ScriptedModel(reply(call("finish", message="Scrolled down.", ok=True))))
    assert not outcome.ok and outcome.reason == "claimed"
    assert outcome.message.startswith("Nothing was done.")  # the claim is never shown as a success


def test_done_after_a_real_step_is_still_a_success() -> None:
    model = ScriptedModel(reply(call("scroll", direction="down", amount="page"), call("finish", message="Scrolled.", ok=True)))
    outcome, _, _ = agent_run(model)
    assert outcome.ok and outcome.reason == ""


def test_a_reply_of_words_only_is_not_pushed_to_act() -> None:
    """A refusal in words must stay a refusal: no second request that might change its mind."""
    model = ScriptedModel(say("I can't do that in a terminal."))
    outcome, _, steps = agent_run(model)
    assert not outcome.ok and outcome.reason == "no_action"
    assert steps == [] and len(model.requests) == 1


# --- a held send is remembered, so "send it" works ---


def test_send_it_after_a_held_send_runs_without_the_model(tmp_path: Path) -> None:
    held_model = ScriptedModel(
        reply(call("type_text", text="hello"), call("press_keys", keys="return"))
    )
    backend = FakeBackend(front=NOTES, field=BOX)
    rig = make_rig(
        tmp_path, provider=RecordingProvider("in the chat type hello"), backend=backend,
        agent=Agent(held_model, Config()),
    )
    rig.hold(1.0)
    rig.background.run_pending()
    rig.actions.run_pending()
    assert backend.calls_to("insert_text") == ["hello"] and backend.calls_to("press") == []
    rig.provider.text = "send it"
    rig.hold(1.0)
    rig.background.run_pending()
    rig.actions.run_pending()
    assert len(held_model.requests) == 1  # "send it" did not ask the model
    assert len(backend.calls_to("press")) == 1


# --- the page-typing list cannot be pointed at a browser or a runner ---


@pytest.mark.parametrize(
    "bundle_id",
    ["com.google.Chrome", "com.apple.Safari", "com.apple.Terminal", "com.apple.ScriptEditor2"],
)
def test_browsers_terminals_and_runners_cannot_join_the_page_typing_list(bundle_id: str) -> None:
    from sayso.ui.settings_model import SettingsError, apply

    with pytest.raises(SettingsError):
        apply(Config(typing_apps=()), {"type": "typing_app", "bundle_id": bundle_id, "allowed": True})


def test_a_hand_edited_list_with_a_browser_is_ignored_when_typing() -> None:
    from tests.test_document_typing import PAGE, run, typing

    backend = FakeBackend(front=CHROME, field=PAGE)
    assert run(backend, typing(CHROME), Config(typing_apps=(CHROME.bundle_id,))) == "blocked"
    assert backend.calls_to("insert_text") == []


# --- one bad setting no longer resets the rest ---


def test_one_bad_value_keeps_every_other_setting(tmp_path: Path) -> None:
    from sayso.storage.config import load_config

    path = tmp_path / "config.json"
    path.write_text(
        '{"scroll_pixels": -5, "blocked_apps": ["com.hnc.Discord"], "agent_base_url": "https://x.example/v1"}',
        encoding="utf-8",
    )
    result = load_config(path)
    assert result.config.scroll_pixels == Config().scroll_pixels
    assert result.config.blocked_apps == ("com.hnc.Discord",)
    assert result.config.agent_base_url == "https://x.example/v1"
    assert result.warning is not None and "scroll_pixels" in result.warning


def test_a_damaged_switched_off_list_keeps_the_readable_apps(tmp_path: Path) -> None:
    from sayso.storage.config import load_config

    path = tmp_path / "config.json"
    path.write_text('{"blocked_apps": ["com.hnc.Discord", 7, null, "com.slack.Slack"]}', encoding="utf-8")
    assert load_config(path).config.blocked_apps == ("com.hnc.Discord", "com.slack.Slack")


def test_a_file_that_is_not_a_json_object_still_gives_the_defaults(tmp_path: Path) -> None:
    from sayso.storage.config import load_config

    path = tmp_path / "config.json"
    path.write_text("[1, 2]", encoding="utf-8")
    result = load_config(path)
    assert result.config == Config() and result.warning is not None
