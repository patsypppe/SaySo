"""Several lines (code, an address, a list) keep their line breaks and indentation.

Seen on 2026-12-08: a Fenwick tree typed into VS Code arrived as one line, because every
line break was turned into a space so that typing could never press Return. Several lines
now go in as one paste: exact, and a paste never presses Return, so nothing is sent.
"""

import pytest

from sayso.actions.executor import CancelToken, Executor
from sayso.models import ActionName, ActionResult, AppInfo, FocusedField
from sayso.safety import MAX_PASTED_CHARS, sanitize_block
from sayso.storage.config import Config
from tests.fakes import FakeBackend, FakeClock
from tests.test_executor import FIELD, NOTES, TERMINAL, action, run

CODE = AppInfo("Visual Studio Code", "com.microsoft.VSCode")
FENWICK = (
    "class FenwickTree:\n"
    "    def __init__(self, size: int):\n"
    "        self.n = size\n"
    "\n"
    "    def query(self, index: int) -> int:\n"
    "\treturn 0\n"
)


def typing(text: str, app: AppInfo = CODE):
    return action(ActionName.TYPE_TEXT, app, text=text)


def test_code_keeps_its_lines_and_indentation() -> None:
    backend = FakeBackend(front=CODE, field=FIELD)
    assert run(backend, typing(FENWICK)) == ActionResult("verified")
    assert backend.calls_to("paste_text") == [FENWICK]
    assert backend.calls_to("insert_text") == []


def test_one_line_is_still_typed() -> None:
    backend = FakeBackend(front=CODE, field=FIELD)
    run(backend, typing("x = 1"))
    assert backend.calls_to("insert_text") == ["x = 1"] and backend.calls_to("paste_text") == []


def test_several_lines_work_outside_editors_too() -> None:
    backend = FakeBackend(front=NOTES, field=FIELD)
    run(backend, typing("milk\neggs", NOTES))
    assert backend.calls_to("paste_text") == ["milk\neggs"]


def test_a_terminal_never_gets_line_breaks() -> None:
    backend = FakeBackend(front=TERMINAL, field=FocusedField("AXTextArea", "", True))
    owner_words = action(ActionName.TYPE_TEXT, TERMINAL, text="ls\nrm -rf x", spoken="1")
    Executor(backend, FakeClock(), Config(allow_terminal_typing=True)).run(owner_words, CancelToken())
    assert backend.calls_to("paste_text") == []
    assert backend.calls_to("type_keys") == ["ls rm -rf x"]


def test_an_unconfirmed_paste_is_not_repeated() -> None:
    backend = FakeBackend(front=CODE, field=FIELD, insert_ok=False)
    assert run(backend, typing("a\nb")).status == "sent_unconfirmed"
    assert backend.calls_to("paste_text") == ["a\nb"]


@pytest.mark.parametrize(
    ("given", "kept"),
    [
        ("a\r\nb", "a\nb"),
        ("a\rb", "a\nb"),
        ("a b", "a\nb"),
        ("\tindented", "\tindented"),
        ("bad\x00\x1b[31mcolour", "bad[31mcolour"),
        ("zero​width", "zerowidth"),
    ],
)
def test_blocks_keep_lines_and_tabs_and_drop_control_characters(given: str, kept: str) -> None:
    assert sanitize_block(given) == kept


def test_blocks_are_capped() -> None:
    assert len(sanitize_block("x" * (MAX_PASTED_CHARS + 50))) == MAX_PASTED_CHARS
