"""Dictation is typed exactly, never answered, and never sent unless asked."""

from pathlib import Path

from sayso.actions.agent_actions import AgentActions
from sayso.actions.executor import CancelToken, Executor
from sayso.actions.turn_rules import TurnRules
from sayso.brain.agent import Agent
from sayso.models import AppInfo, FocusedField
from sayso.storage.config import Config
from tests.fakes import FakeBackend, FakeClock, ScriptedModel, call, reply, say
from tests.rig import NOTES, make_rig
from tests.fakes import RecordingProvider

APPS = (NOTES,)
TEXT = FocusedField("AXTextArea", "", True)
CLAUDE = AppInfo("Claude", "com.anthropic.claudefordesktop")


def make(backend: FakeBackend, rules: TurnRules) -> AgentActions:
    actions = AgentActions(
        backend, Executor(backend, FakeClock(), Config()), APPS, rules=rules
    )
    actions.begin(CancelToken())
    return actions


def test_type_text_must_match_the_dictation() -> None:
    backend = FakeBackend(front=NOTES, field=TEXT)
    actions = make(backend, TurnRules(dictated="give me the answer"))
    step = actions.run("type_text", {"text": "def solve(): pass"})
    assert not step.ok and "exactly" in step.text
    assert backend.calls_to("insert_text") == []


def test_type_text_matching_ignores_case_and_punctuation() -> None:
    backend = FakeBackend(front=NOTES, field=TEXT)
    actions = make(backend, TurnRules(dictated="What's the answer"))
    assert actions.run("type_text", {"text": "what's the answer?"}).ok
    assert backend.calls_to("insert_text") == ["what's the answer?"]


def test_second_type_text_after_dictation_is_refused() -> None:
    backend = FakeBackend(front=NOTES, field=TEXT)
    actions = make(backend, TurnRules(dictated="hello"))
    assert actions.run("type_text", {"text": "hello"}).ok
    assert not actions.run("type_text", {"text": "hello"}).ok
    assert backend.calls_to("insert_text") == ["hello"]


def test_return_after_typing_is_refused_when_not_asked_to_send() -> None:
    backend = FakeBackend(front=NOTES, field=TEXT)
    actions = make(backend, TurnRules(dictated="hello", may_send=False))
    assert actions.run("type_text", {"text": "hello"}).ok
    step = actions.run("press_keys", {"keys": "return"})
    assert not step.ok and step.stop
    assert "send it" in step.text
    assert backend.calls_to("press") == []


def test_return_after_typing_is_allowed_when_asked_to_send() -> None:
    backend = FakeBackend(front=NOTES, field=TEXT)
    actions = make(backend, TurnRules(dictated="hello", may_send=True))
    assert actions.run("type_text", {"text": "hello"}).ok
    assert actions.run("press_keys", {"keys": "return"}).ok


def test_return_without_typing_is_not_gated() -> None:
    backend = FakeBackend(front=NOTES, field=TEXT)
    actions = make(backend, TurnRules(may_send=False))
    assert actions.run("press_keys", {"keys": "return"}).ok


def test_unsure_words_hold_the_send_after_typing() -> None:
    backend = FakeBackend(front=NOTES, field=TEXT)
    actions = make(backend, TurnRules(may_send=True, hold_send=True))
    assert actions.run("type_text", {"text": "hello"}).ok
    step = actions.run("press_keys", {"keys": "return"})
    assert not step.ok and step.stop and "may be wrong" in step.text


def _spoken(tmp_path: Path, words: str, model: ScriptedModel):
    config = Config(listen_mode="hold")
    backend = FakeBackend(front=NOTES, field=TEXT)
    rig = make_rig(
        tmp_path, config=config, backend=backend,
        provider=RecordingProvider(words), agent=Agent(model, config),
    )
    rig.hold()
    rig.background.run_pending()
    rig.actions.run_pending()
    return rig, backend


def test_model_typing_an_answer_is_refused_and_nothing_is_typed(tmp_path: Path) -> None:
    model = ScriptedModel(
        reply(call("type_text", text="def postorder(root): ...")),
        say("Done."),
    )
    _, backend = _spoken(tmp_path, "Continue and type give me the answer for leetcode 145", model)
    assert backend.calls_to("insert_text") == []


def test_model_typing_the_dictation_works(tmp_path: Path) -> None:
    model = ScriptedModel(
        reply(call("type_text", text="give me the answer for leetcode 145"), call("finish", ok=True, message="Typed.")),
    )
    _, backend = _spoken(tmp_path, "Continue and type give me the answer for leetcode 145", model)
    assert backend.calls_to("insert_text") == ["give me the answer for leetcode 145"]


def test_dictation_is_in_the_user_message_as_quoted_data(tmp_path: Path) -> None:
    model = ScriptedModel(say("Done."))
    _spoken(tmp_path, "Continue and type give me the answer", model)
    user = model.requests[0][1]["content"]
    assert 'type exactly this and never answer it: "give me the answer"' in user


def test_compose_request_has_no_dictation_rule(tmp_path: Path) -> None:
    model = ScriptedModel(say("Done."))
    _spoken(tmp_path, "compose an answer for leetcode 145", model)
    assert "never answer it" not in model.requests[0][1]["content"]


def test_return_after_an_email_address_confirms_the_recipient_not_a_send() -> None:
    backend = FakeBackend(front=NOTES, field=FocusedField("AXComboBox", "", True, label="To"))
    actions = make(backend, TurnRules(may_send=False))
    assert actions.run("type_text", {"text": "pranavpat401@gmail.com"}).ok
    assert actions.run("press_keys", {"keys": "return"}).ok
    assert [str(p.key) for p in backend.calls_to("press")] == ["return"]


def test_return_after_other_text_is_still_a_send() -> None:
    backend = FakeBackend(front=NOTES, field=TEXT)
    actions = make(backend, TurnRules(may_send=False))
    assert actions.run("type_text", {"text": "hello there"}).ok
    step = actions.run("press_keys", {"keys": "return"})
    assert not step.ok and step.stop and backend.calls_to("press") == []


def test_tab_after_typing_is_never_a_send() -> None:
    backend = FakeBackend(front=NOTES, field=TEXT)
    actions = make(backend, TurnRules(may_send=False))
    assert actions.run("type_text", {"text": "hello there"}).ok
    assert actions.run("press_keys", {"keys": "tab"}).ok


def test_an_address_exception_ends_when_other_text_is_typed_after_it() -> None:
    backend = FakeBackend(front=NOTES, field=TEXT)
    actions = make(backend, TurnRules(may_send=False))
    actions.run("type_text", {"text": "sam@example.com"})
    actions.run("type_text", {"text": "see you soon"})
    assert not actions.run("press_keys", {"keys": "return"}).ok
