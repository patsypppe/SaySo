from dataclasses import dataclass

from sayso.actions.ax_search import find_focused_text


@dataclass(frozen=True)
class Node:
    role: str = "AXGroup"
    focused: bool = False
    children: tuple["Node", ...] = ()


def attribute(node: Node, name: str) -> object:
    return {"AXRole": node.role, "AXFocused": node.focused, "AXChildren": node.children}.get(name)


def never() -> bool:
    return False


def find(root: Node, **options: int) -> Node | None:
    return find_focused_text(root, attribute, deadline=never, **options)


FIELD = Node("AXTextArea", True)


def test_finds_the_focused_text_area() -> None:
    root = Node(children=(Node(), Node(children=(FIELD,))))
    assert find(root) is FIELD


def test_ignores_focused_non_text_and_unfocused_text() -> None:
    root = Node(children=(Node("AXButton", True), Node("AXTextField", False)))
    assert find(root) is None


def test_two_focused_fields_is_none() -> None:
    assert find(Node(children=(FIELD, Node("AXTextField", True)))) is None


def test_stops_at_element_limit() -> None:
    root = Node(children=(Node(), Node(), FIELD))
    assert find(root, max_elements=2) is None
    assert find(root, max_elements=4) is FIELD


def test_stops_at_the_deadline() -> None:
    assert find_focused_text(Node(children=(FIELD,)), attribute, deadline=lambda: True) is None


def test_missing_children_is_fine() -> None:
    assert find_focused_text(object(), lambda _e, _n: None, deadline=never) is None
