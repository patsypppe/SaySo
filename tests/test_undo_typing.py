"""Undo everything SaySo just did, and delete exactly the words it typed."""

import pytest

from sayso.actions.executor import CancelToken, Executor
from sayso.brain.followups import followup
from sayso.brain.memory import Memory, Turn
from sayso.models import Action, ActionName, AppInfo, FocusedField, FrontDetails
from sayso.storage.config import Config
from tests.fakes import FakeBackend, FakeClock

NOTES = AppInfo("Notes", "com.apple.Notes")
TERMINAL = AppInfo("Terminal", "com.apple.Terminal")
BOX = FocusedField("AXTextArea", "", True)
PASSWORD = FocusedField("AXTextField", "AXSecureTextField", True)


def turn(*, edits: int = 0, typed: str = "", ok: bool = True, app_id: str = NOTES.bundle_id) -> Turn:
    return Turn("said", "Notes", (), ok, 0.0, app_id=app_id, typed=bool(typed), edits=edits, typed_text=typed)


# --- "undo everything" counts what SaySo changed ---


@pytest.mark.parametrize("said", ["undo everything", "undo the whole thing", "undo all that"])
def test_undo_everything_undoes_each_change_of_the_last_command(said: str) -> None:
    assert followup(said, NOTES, turn(edits=3)) == (ActionName.UNDO, {"times": "3"})


def test_undo_everything_after_one_change_is_a_plain_undo() -> None:
    assert followup("undo everything", NOTES, turn(edits=1)) == (ActionName.UNDO, {})


def test_undo_everything_with_nothing_remembered_is_one_undo() -> None:
    assert followup("undo everything", NOTES, None) == (ActionName.UNDO, {})
    assert followup("undo everything", NOTES, turn(edits=0)) == (ActionName.UNDO, {})


def test_a_failed_command_is_not_counted() -> None:
    assert followup("undo everything", NOTES, turn(edits=4, ok=False)) == (ActionName.UNDO, {})


def test_undo_that_stays_one_undo() -> None:
    assert followup("undo that", NOTES, turn(edits=3)) == (ActionName.UNDO, {})


# --- "delete what you typed" ---


@pytest.mark.parametrize(
    "said",
    ["delete what you typed", "remove what you just typed", "erase what i dictated",
     "undo the typing", "delete that text", "delete the text you typed"],
)
def test_these_delete_the_typed_words(said: str) -> None:
    assert followup(said, NOTES, turn(typed="hello there")) == (
        ActionName.DELETE_TYPED, {"text": "hello there"},
    )


def test_it_only_follows_typing_in_the_same_app() -> None:
    assert followup("delete what you typed", NOTES, turn()) is None
    assert followup("delete what you typed", NOTES, turn(typed="hi", app_id="com.other")) is None
    assert followup("delete what you typed", NOTES, turn(typed="hi", ok=False)) is None


def test_the_typed_words_stay_out_of_the_models_summary() -> None:
    clock = FakeClock()
    memory = Memory(clock)
    memory.add("type secretwords", "Notes", ("typing",), True, typed=True, typed_text="secretwords")
    assert "secretwords" not in memory.summary().replace("type secretwords", "")
    assert memory.last() is not None and memory.last().typed_text == "secretwords"  # type: ignore[union-attr]


# --- doing it: select exactly those words, check, then delete ---


def run(backend: FakeBackend, text: str = "hello", config: Config | None = None):  # noqa: ANN201
    executor = Executor(backend, FakeClock(), config or Config())
    action = Action(
        ActionName.DELETE_TYPED, {"text": text, "bundle_id": NOTES.bundle_id, "name": NOTES.name}
    )
    return executor.run(action, CancelToken())


def test_it_selects_back_over_the_words_and_deletes_them() -> None:
    backend = FakeBackend(front=NOTES, field=BOX, details=FrontDetails(selection="hello"))
    result = run(backend)
    assert result.status in ("verified", "sent_unconfirmed")
    keys = backend.calls_to("press")
    assert [k.key for k in keys] == ["left"] * 5 + ["delete"]
    assert all(k.modifiers == ("shift",) for k in keys[:5])


def test_if_the_selection_is_not_those_words_nothing_is_deleted() -> None:
    backend = FakeBackend(front=NOTES, field=BOX, details=FrontDetails(selection="other"))
    result = run(backend)
    assert result.status == "blocked"
    keys = backend.calls_to("press")
    assert "delete" not in [k.key for k in keys]
    assert keys[-1].key == "right"  # the cursor is put back where it was


def test_a_selection_that_cannot_be_read_deletes_nothing() -> None:
    backend = FakeBackend(front=NOTES, field=BOX, details=FrontDetails(selection=""))
    assert run(backend).status == "blocked"
    assert "delete" not in [k.key for k in backend.calls_to("press")]


@pytest.mark.parametrize("front", [TERMINAL])
def test_never_in_a_terminal(front: AppInfo) -> None:
    backend = FakeBackend(front=front, field=BOX, details=FrontDetails(selection="hello"))
    assert run(backend).status == "blocked" and backend.calls_to("press") == []


def test_never_in_a_password_box() -> None:
    backend = FakeBackend(front=NOTES, field=PASSWORD, details=FrontDetails(selection="hello"))
    assert run(backend).status == "blocked" and backend.calls_to("press") == []


def test_long_text_is_left_to_undo() -> None:
    long = "x" * 400
    backend = FakeBackend(front=NOTES, field=BOX, details=FrontDetails(selection=long))
    result = run(backend, long)
    assert result.status == "blocked" and "undo" in result.reason.casefold()
    assert backend.calls_to("press") == []


def test_a_cancel_before_the_delete_leaves_the_text() -> None:
    backend = FakeBackend(front=NOTES, field=BOX, details=FrontDetails(selection="hello"))
    token = CancelToken()
    token.cancel()
    result = Executor(backend, FakeClock(), Config()).run(
        Action(ActionName.DELETE_TYPED, {"text": "hello", "bundle_id": NOTES.bundle_id}), token
    )
    assert result.status == "cancelled" and backend.calls_to("press") == []


# --- end to end through the controller ---


def test_type_then_take_it_back_by_voice(tmp_path) -> None:  # noqa: ANN001
    from tests.fakes import RecordingProvider
    from tests.rig import make_rig

    backend = FakeBackend(front=NOTES, field=BOX, details=FrontDetails(selection="hello"))
    rig = make_rig(tmp_path, provider=RecordingProvider("type hello"), backend=backend)
    for words in ("type hello", "delete what you typed"):
        rig.provider.text = words
        rig.hold(1.0)
        rig.background.run_pending()
        rig.actions.run_pending()
    keys = [k.key for k in backend.calls_to("press")]
    assert backend.calls_to("insert_text") == ["hello"]
    assert keys == ["left"] * 5 + ["delete"]


def test_if_the_selection_cannot_be_read_the_cursor_goes_back_and_nothing_is_deleted() -> None:
    from sayso.actions.backend_base import BackendError

    backend = FakeBackend(
        front=NOTES, field=BOX, details=FrontDetails(selection="hello"),
        errors={"front_details": BackendError("no")},
    )
    assert run(backend).status == "blocked"
    keys = [k.key for k in backend.calls_to("press")]
    assert keys[-1] == "right" and "delete" not in keys
