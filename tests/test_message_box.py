"""When the cursor is not in a text box (Claude leaves it on its "New" link), SaySo types into
the window's one text box. Never away from a password box or a terminal, and never when there
is more than one box and nothing to tell them apart (see test_box_pick)."""

from sayso.actions.executor import CLICK_FIRST, CancelToken, Executor
from sayso.models import Action, ActionName, AppInfo, FocusedField
from sayso.safety import SECURE_SUBROLE
from sayso.storage.config import Config
from tests.fakes import FakeBackend, FakeClock

CLAUDE = AppInfo("Claude", "com.anthropic.claudefordesktop")
CODE = AppInfo("Code", "com.microsoft.VSCode")
NEW_LINK = FocusedField("AXLink", "", False, label="New")
PROMPT_BOX = FocusedField("AXTextArea", "", True, label="Write your prompt to Claude")


def type_in(backend: FakeBackend, app: AppInfo) -> tuple[str, str]:
    action = Action(ActionName.TYPE_TEXT, {"text": "give me a pizza recipe", "bundle_id": app.bundle_id, "name": app.name})
    result = Executor(backend, FakeClock(), Config()).run(action, CancelToken())
    return result.status, result.reason


def test_the_words_go_into_the_one_box_when_the_cursor_is_on_a_link() -> None:
    backend = FakeBackend(front=CLAUDE, field=NEW_LINK, box=PROMPT_BOX)
    assert type_in(backend, CLAUDE)[0] == "verified"
    assert backend.typed_into == PROMPT_BOX
    assert backend.calls_to("insert_text") == ["give me a pizza recipe"]


def test_with_no_cursor_at_all_the_one_box_is_used_too() -> None:
    backend = FakeBackend(front=CLAUDE, field=None, box=PROMPT_BOX)
    assert type_in(backend, CLAUDE)[0] == "verified" and backend.typed_into == PROMPT_BOX


def test_none_or_several_boxes_asks_for_a_click() -> None:
    backend = FakeBackend(front=CLAUDE, field=NEW_LINK, box=None)
    status, reason = type_in(backend, CLAUDE)
    assert status == "blocked" and reason.endswith(CLICK_FIRST)
    assert backend.calls_to("insert_text") == []


def test_a_cursor_already_in_a_box_is_left_there() -> None:
    other = FocusedField("AXTextField", "", True, label="Search")
    backend = FakeBackend(front=CLAUDE, field=other, box=PROMPT_BOX)
    assert type_in(backend, CLAUDE)[0] == "verified"
    assert backend.typed_into == other and backend.calls_to("text_boxes") == []


def test_never_away_from_a_password_box() -> None:
    password = FocusedField("AXTextField", SECURE_SUBROLE, True)
    backend = FakeBackend(front=CLAUDE, field=password, box=PROMPT_BOX)
    assert type_in(backend, CLAUDE)[0] == "blocked"
    assert backend.calls_to("text_boxes") == [] and backend.calls_to("insert_text") == []


def test_never_away_from_a_terminal_the_owner_is_in() -> None:
    terminal = FocusedField("AXTextArea", "", True, label="Terminal 1")
    backend = FakeBackend(front=CODE, field=terminal, box=PROMPT_BOX)
    assert type_in(backend, CODE)[0] == "blocked"
    assert backend.calls_to("insert_text") == []


def test_a_password_box_is_never_the_one_box() -> None:
    backend = FakeBackend(front=CLAUDE, field=NEW_LINK, box=FocusedField("AXTextField", SECURE_SUBROLE, True))
    assert type_in(backend, CLAUDE)[0] == "blocked"
