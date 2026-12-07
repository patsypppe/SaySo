from dataclasses import dataclass

from sayso.actions.ax_tree import find_menu_item, menu_paths, screen_elements


@dataclass(frozen=True)
class Node:
    role: str = "AXGroup"
    title: str = ""
    value: object = None
    subrole: str = ""
    children: tuple["Node", ...] = ()


def attribute(node: Node, name: str) -> object:
    return {
        "AXRole": node.role,
        "AXTitle": node.title,
        "AXValue": node.value,
        "AXSubrole": node.subrole,
        "AXChildren": node.children,
        "AXEnabled": True,
    }.get(name)


def never() -> bool:
    return False


def item(title: str, *children: Node) -> Node:
    sub = (Node("AXMenu", children=children),) if children else ()
    return Node("AXMenuItem", title, children=sub)


def bar(*menus: Node) -> Node:
    return Node("AXMenuBar", children=menus)


def menu(title: str, *items: Node) -> Node:
    return Node("AXMenuBarItem", title, children=(Node("AXMenu", children=items),))


SAVE = item("Save")
MENUS = bar(
    menu("Apple", item("Shut Down…")),
    menu("File", SAVE, item("Export", item("PDF…")), item("")),
)


def test_menu_paths_include_submenus_and_skip_the_apple_menu() -> None:
    assert menu_paths(MENUS, attribute, deadline=never) == [
        ("File", "Save"),
        ("File", "Export"),
        ("File", "Export", "PDF…"),
    ]


def test_find_menu_item() -> None:
    assert find_menu_item(MENUS, attribute, ("File", "Save")) is SAVE
    assert find_menu_item(MENUS, attribute, ("File", "Missing")) is None
    assert find_menu_item(MENUS, attribute, ("Apple", "Shut Down…")) is None


def test_menu_paths_stop_at_the_deadline() -> None:
    assert menu_paths(MENUS, attribute, deadline=lambda: True) == []


def test_screen_elements_keep_useful_ones_in_order_and_never_read_secrets() -> None:
    read: list[Node] = []
    secret = Node("AXTextField", "Password", "hunter2", "AXSecureTextField")

    def watched(node: Node, name: str) -> object:
        if name == "AXValue":
            read.append(node)
        return attribute(node, name)

    window = Node(
        "AXWindow",
        children=(
            Node("AXButton", "OK"),
            Node(children=(Node("AXTextArea", "Body", "x" * 500),)),
            Node("AXImage"),
            secret,
        ),
    )
    found = screen_elements(window, watched, deadline=never)
    assert [(e.role, e.label) for e in found] == [
        ("AXButton", "OK"),
        ("AXTextArea", "Body"),
        ("AXTextField", "Password"),
    ]
    assert len(found[1].value) <= 80 and found[2].value == ""
    assert secret not in read


def test_screen_elements_are_limited() -> None:
    window = Node("AXWindow", children=tuple(Node("AXButton", str(n)) for n in range(500)))
    assert len(screen_elements(window, attribute, deadline=never)) == 100
