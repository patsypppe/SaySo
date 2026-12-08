"""Saving by voice, and Return that keeps a file's name: never held back as if it sent a message."""

import pytest

from sayso.actions.agent_actions import AgentActions
from sayso.actions.executor import CancelToken, Executor
from sayso.actions.turn_rules import TurnRules
from sayso.brain.followups import followup
from sayso.models import ActionName, AppInfo, FocusedField
from sayso.storage.config import Config
from tests.fakes import FakeBackend, FakeClock

VSCODE = AppInfo("Code", "com.microsoft.VSCode")
TEXTEDIT = AppInfo("TextEdit", "com.apple.TextEdit")
CLAUDE = AppInfo("Claude", "com.anthropic.claudefordesktop")
APPS = (VSCODE, TEXTEDIT, CLAUDE)


@pytest.mark.parametrize(
    "said",
    ["save", "save it", "save the file", "save this file", "save my changes", "save the test.py file",
     "save the test dot py file", "save it now"],
)
def test_save_phrases_save_the_front_document(said: str) -> None:
    assert followup(said, VSCODE, None) == (ActionName.SAVE, {})


@pytest.mark.parametrize("said", ["save the file as test dot py", "save me a seat", "save the date for friday"])
def test_other_save_words_are_left_to_the_assistant(said: str) -> None:
    assert followup(said, VSCODE, None) is None


def _return_after_typing(front: AppInfo, field: FocusedField, keys: str = "return") -> bool:
    backend = FakeBackend(front=front, field=field)
    actions = AgentActions(backend, Executor(backend, FakeClock(), Config()), APPS, rules=TurnRules(may_send=False))
    actions.begin(CancelToken())
    assert actions.run("type_text", {"text": "test.py"}).ok
    step = actions.run("press_keys", {"keys": keys})
    return step.ok and bool(backend.calls_to("press"))


def test_return_in_a_save_panel_keeps_the_name() -> None:
    assert _return_after_typing(TEXTEDIT, FocusedField("AXTextField", "", True, in_dialog=True))


def test_return_in_a_box_for_a_name_keeps_it() -> None:
    assert _return_after_typing(TEXTEDIT, FocusedField("AXTextField", "", True, label="Save As:"))


def test_return_in_a_code_editor_is_not_a_send() -> None:
    assert _return_after_typing(VSCODE, FocusedField("AXTextField", "", True))


def test_a_code_editors_chat_box_still_holds_the_send() -> None:
    chat = FocusedField("AXTextArea", "", True, label="Chat input", placeholder="Ask Copilot")
    assert not _return_after_typing(VSCODE, chat)


def test_a_message_box_still_holds_the_send() -> None:
    assert not _return_after_typing(CLAUDE, FocusedField("AXTextArea", "", True, label="Write your prompt"))


def test_command_return_in_a_dialog_is_still_held() -> None:
    assert not _return_after_typing(TEXTEDIT, FocusedField("AXTextField", "", True, in_dialog=True), "cmd+return")
