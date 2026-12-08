"""Word and Pages show the page as a plain area, not a text field. Typing there is allowed
only for apps on the owner's list, and only where a page could be: never a button or a menu."""

import pytest

from sayso.actions.executor import CancelToken, Executor
from sayso.models import Action, ActionName, AppInfo, FocusedField
from sayso.storage.config import Config
from tests.fakes import FakeBackend, FakeClock

WORD = AppInfo("Microsoft Word", "com.microsoft.Word")
NOTES = AppInfo("Notes", "com.apple.Notes")
PAGE = FocusedField("AXSplitGroup", "", False)


def typing(app: AppInfo, text: str = "hello") -> Action:
    return Action(
        ActionName.TYPE_TEXT, {"text": text, "bundle_id": app.bundle_id, "name": app.name}
    )


def run(backend: FakeBackend, act: Action, config: Config | None = None) -> str:
    return Executor(backend, FakeClock(), config or Config()).run(act, CancelToken()).status


def test_word_and_pages_are_on_the_list_by_default() -> None:
    assert "com.microsoft.Word" in Config().typing_apps
    assert "com.apple.iWork.Pages" in Config().typing_apps


def test_a_page_in_word_is_typed_into_without_a_text_field() -> None:
    backend = FakeBackend(front=WORD, field=PAGE)
    assert run(backend, typing(WORD)) == "verified"
    assert backend.calls_to("insert_text") == ["hello"]


def test_the_same_page_in_an_app_not_on_the_list_is_refused() -> None:
    backend = FakeBackend(front=NOTES, field=PAGE)
    assert run(backend, typing(NOTES)) == "blocked"
    assert backend.calls_to("insert_text") == []


def test_taking_word_off_the_list_refuses_it_again() -> None:
    backend = FakeBackend(front=WORD, field=PAGE)
    assert run(backend, typing(WORD), Config(typing_apps=())) == "blocked"
    assert backend.calls_to("insert_text") == []


@pytest.mark.parametrize("role", ["AXButton", "AXCheckBox", "AXMenuItem", "AXPopUpButton", "AXTable"])
def test_a_control_is_never_typed_into_even_in_word(role: str) -> None:
    backend = FakeBackend(front=WORD, field=FocusedField(role, "", False))
    assert run(backend, typing(WORD)) == "blocked"
    assert backend.calls_to("insert_text") == []


def test_no_focused_element_means_no_document_so_nothing_is_typed() -> None:
    backend = FakeBackend(front=WORD, field=None)
    assert run(backend, typing(WORD)) == "blocked"
    assert backend.calls_to("insert_text") == []


@pytest.mark.parametrize(
    "backend",
    [
        FakeBackend(front=WORD, field=FocusedField("AXSplitGroup", "AXSecureTextField", False)),
        FakeBackend(front=WORD, field=PAGE, secure=True),
        FakeBackend(front=WORD, field=FocusedField("AXSplitGroup", "", False), front_sequence=[NOTES]),
    ],
    ids=["secure-field", "secure-input", "front-app-changed"],
)
def test_secure_fields_secure_input_and_a_changed_front_app_still_stop_it(
    backend: FakeBackend,
) -> None:
    assert run(backend, typing(WORD)) == "blocked"
    assert backend.calls_to("insert_text") == []


def test_a_switched_off_word_is_still_refused() -> None:
    backend = FakeBackend(front=WORD, field=PAGE)
    assert run(backend, typing(WORD), Config(blocked_apps=(WORD.bundle_id,))) == "blocked"
    assert backend.calls_to("insert_text") == []
