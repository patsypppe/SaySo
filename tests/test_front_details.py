"""Reading the front window's title, focused control and selection, and what stays unread."""

import pytest

from sayso.actions.ax_front import read_front
from sayso.models import FocusedField, FrontDetails
from sayso.safety import may_read_selection


class Tree:
    """An app with one window and one focused element. Writes down what is read."""

    def __init__(self, **element: str) -> None:
        self.element = element
        self.reads: list[str] = []

    def attribute(self, node: object, name: str) -> object:
        self.reads.append(name)
        if node == "app":
            if name == "AXFocusedWindow":
                return "window"
            return "element" if name == "AXFocusedUIElement" and self.element else None
        if node == "window":
            return "Inbox" if name == "AXTitle" else None
        return self.element.get(name)


def field(**changes: str) -> dict[str, str]:
    return {
        "AXRole": "AXTextArea", "AXDescription": "Message", "AXSelectedText": "the numbers",
        "AXValue": "everything in the box",
    } | changes


def test_an_ordinary_text_box_gives_title_role_label_and_selection() -> None:
    tree = Tree(**field())
    assert read_front("app", tree.attribute, secure_input=False) == FrontDetails(
        "Inbox", "AXTextArea", "Message", "the numbers"
    )
    assert "AXValue" not in tree.reads  # what is in the box is never read here


@pytest.mark.parametrize(
    "changes",
    [{"AXSubrole": "AXSecureTextField"}, {"AXDescription": "Terminal 1, bash"}],
)
def test_password_and_terminal_boxes_give_only_the_title(changes: dict[str, str]) -> None:
    tree = Tree(**field(**changes))
    assert read_front("app", tree.attribute, secure_input=False) == FrontDetails("Inbox")
    assert "AXSelectedText" not in tree.reads and "AXValue" not in tree.reads


def test_during_secure_input_the_focused_control_is_not_touched() -> None:
    tree = Tree(**field())
    assert read_front("app", tree.attribute, secure_input=True) == FrontDetails("Inbox")
    assert "AXFocusedUIElement" not in tree.reads


def test_no_window_and_no_focus_is_empty() -> None:
    assert read_front("nothing", lambda node, name: None, secure_input=False) == FrontDetails()


def test_the_selection_rule() -> None:
    box = FocusedField("AXTextArea", "", True, label="Message")
    assert may_read_selection(box, False)
    assert not may_read_selection(box, True)
    assert not may_read_selection(None, False)
    assert not may_read_selection(FocusedField("AXTextField", "AXSecureTextField", True), False)
    assert not may_read_selection(FocusedField("AXTextArea", "", True, label="Terminal 1"), False)
