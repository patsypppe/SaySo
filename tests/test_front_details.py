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


class Window:
    """An app whose one window holds a small tree of controls, by id."""

    def __init__(self, nodes: dict[str, dict[str, object]], document: object = None) -> None:
        self.nodes = {"app": {"AXFocusedWindow": "win"}, "win": {"AXTitle": "Inbox", "AXChildren": list(nodes)}}
        self.nodes["win"]["AXDocument"] = document
        self.nodes.update(nodes)

    def attribute(self, node: object, name: str) -> object:
        return self.nodes.get(str(node), {}).get(name)


def test_document_only_from_file_urls() -> None:
    web = Window({}, document="https://example.com/page")
    assert read_front("app", web.attribute, secure_input=False).document == ""
    local = Window({}, document="file:///Users/me/SaySo/keys.py")
    assert read_front("app", local.attribute, secure_input=False).document == "/Users/me/SaySo/keys.py"


def test_no_outline_without_a_deadline() -> None:
    window = Window({"b": {"AXRole": "AXButton", "AXTitle": "Save"}})
    assert read_front("app", window.attribute, secure_input=False).controls == ()


def test_the_outline_has_labels_and_never_values() -> None:
    window = Window(
        {
            "b": {"AXRole": "AXButton", "AXTitle": "Save", "AXValue": "SECRET"},
            "t": {"AXRole": "AXTextField", "AXDescription": "Search", "AXValue": "my password"},
            "s": {"AXRole": "AXStaticText", "AXValue": "words on the page"},
        }
    )
    controls = read_front(
        "app", window.attribute, secure_input=False, outline_deadline=lambda: False
    ).controls
    assert [(c.role, c.label, c.value) for c in controls] == [
        ("AXButton", "Save", ""), ("AXTextField", "Search", ""),
    ]


def test_outline_skips_secure_fields_and_terminal_labels() -> None:
    window = Window(
        {
            "p": {"AXRole": "AXTextField", "AXSubrole": "AXSecureTextField", "AXTitle": "Password"},
            "x": {"AXRole": "AXButton", "AXTitle": "Terminal 2"},
            "b": {"AXRole": "AXButton", "AXTitle": "Save"},
        }
    )
    controls = read_front(
        "app", window.attribute, secure_input=False, outline_deadline=lambda: False
    ).controls
    assert [c.label for c in controls] == ["Save"]


def test_a_row_is_labelled_by_its_first_text() -> None:
    window = Window(
        {
            "r": {"AXRole": "AXRow", "AXChildren": ["c"]},
            "c": {"AXRole": "AXStaticText", "AXValue": "keys.py"},
        }
    )
    controls = read_front(
        "app", window.attribute, secure_input=False, outline_deadline=lambda: False
    ).controls
    assert [(c.role, c.label) for c in controls] == [("AXRow", "keys.py")]


def test_outline_stops_at_the_limit_and_the_deadline() -> None:
    many = {f"b{n}": {"AXRole": "AXButton", "AXTitle": f"B{n}"} for n in range(60)}
    window = Window(many)
    controls = read_front(
        "app", window.attribute, secure_input=False, outline_deadline=lambda: False
    ).controls
    assert len(controls) == 40
    none = read_front("app", window.attribute, secure_input=False, outline_deadline=lambda: True)
    assert none.controls == ()


def test_no_outline_during_secure_input() -> None:
    window = Window({"b": {"AXRole": "AXButton", "AXTitle": "Save"}})
    found = read_front("app", window.attribute, secure_input=True, outline_deadline=lambda: False)
    assert found == FrontDetails("Inbox")
