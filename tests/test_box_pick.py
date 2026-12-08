"""Picking the app's message box when the cursor is in no box: by what the boxes say they are
for and their size, then the model, then the owner."""

from sayso.actions.box_pick import describe_box, pick_box
from sayso.actions.executor import CancelToken, Executor
from sayso.brain.box_choice import choose_box
from sayso.models import Action, ActionName, AppInfo, FocusedField
from sayso.storage.config import Config
from tests.fakes import FakeBackend, FakeClock, ScriptedModel

CLAUDE = AppInfo("Claude", "com.anthropic.claudefordesktop")
NEW_LINK = FocusedField("AXLink", "", False)
PROMPT = FocusedField("AXTextArea", "", True, label="Write your prompt to Claude", area=40_000)
SEARCH = FocusedField("AXTextField", "", True, placeholder="Search chats", area=6_000)
PLAIN_A = FocusedField("AXTextArea", "", True, label="Notes", area=30_000)
PLAIN_B = FocusedField("AXTextArea", "", True, label="Summary", area=28_000)


def test_the_box_for_messages_wins_over_search() -> None:
    assert pick_box([SEARCH, PROMPT]) == 1


def test_search_boxes_are_passed_over() -> None:
    assert pick_box([SEARCH, PLAIN_A]) == 1


def test_a_much_bigger_box_wins() -> None:
    small = FocusedField("AXTextField", "", True, label="Title", area=8_000)
    assert pick_box([small, PLAIN_A]) == 1


def test_close_boxes_are_not_guessed() -> None:
    assert pick_box([PLAIN_A, PLAIN_B]) is None
    assert pick_box([]) is None and pick_box([PLAIN_A]) == 0


def test_the_model_is_told_names_and_sizes_only() -> None:
    model = ScriptedModel({"role": "assistant", "content": "2"})
    assert choose_box(model, "Notes", [describe_box(PLAIN_A), describe_box(PLAIN_B)]) == 1
    sent = model.requests[0][1]["content"]
    assert "“Notes”" in sent and "“Summary”" in sent and "30,000 square points" in sent


def test_an_odd_model_answer_picks_nothing() -> None:
    for reply in ("0", "3", "the first one", ""):
        model = ScriptedModel({"role": "assistant", "content": reply})
        assert choose_box(model, "Notes", ["a", "b"]) is None


def _type(backend: FakeBackend, chooser=None) -> object:
    executor = Executor(backend, FakeClock(), Config(), choose_box=chooser)
    return executor.run(Action(ActionName.TYPE_TEXT, {"text": "hello", "bundle_id": CLAUDE.bundle_id, "name": CLAUDE.name}), CancelToken())


def test_typing_goes_in_the_message_box_among_several() -> None:
    backend = FakeBackend(front=CLAUDE, field=NEW_LINK, boxes=(SEARCH, PROMPT))
    result = _type(backend)
    assert result.status in ("verified", "sent") and backend.typed_into == PROMPT


def test_the_model_settles_a_tie() -> None:
    asked: list[tuple[str, ...]] = []

    def chooser(app: str, boxes: tuple[str, ...]) -> int | None:
        asked.append(boxes)
        return 1

    backend = FakeBackend(front=CLAUDE, field=NEW_LINK, boxes=(PLAIN_A, PLAIN_B))
    _type(backend, chooser)
    assert len(asked) == 1 and backend.typed_into == PLAIN_B


def test_when_the_model_fails_the_owner_is_asked_to_click() -> None:
    def chooser(app: str, boxes: tuple[str, ...]) -> int | None:
        raise TimeoutError

    backend = FakeBackend(front=CLAUDE, field=NEW_LINK, boxes=(PLAIN_A, PLAIN_B))
    result = _type(backend, chooser)
    assert result.status == "blocked" and "Click in the box first" in result.reason
    assert backend.calls_to("insert_text") == []
