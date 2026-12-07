"""Reading menus and windows from Accessibility elements. No macOS imports."""

from collections.abc import Callable, Iterable

from sayso.models import ScreenElement
from sayso.safety import SECURE_SUBROLE

MAX_MENU_ITEMS = 400
MAX_MENU_DEPTH = 3
MAX_SCREEN_ELEMENTS = 150
MAX_VISITED = 6000
MAX_TEXT = 80
USEFUL_ROLES = frozenset(
    {
        "AXButton", "AXTextField", "AXTextArea", "AXComboBox", "AXCheckBox", "AXRadioButton",
        "AXPopUpButton", "AXMenuButton", "AXMenuItem", "AXLink", "AXStaticText", "AXHeading",
        "AXRow", "AXCell", "AXTab", "AXSearchField", "AXDisclosureTriangle",
    }  # fmt: skip
)

Attribute = Callable[[object, str], object]


def _children(element: object, attribute: Attribute) -> list[object]:
    found = attribute(element, "AXChildren")
    return list(found) if isinstance(found, Iterable) else []


def _text(value: object) -> str:
    return " ".join(str(value).split())[:MAX_TEXT] if isinstance(value, str) else ""


def _items(menu_owner: object, attribute: Attribute) -> list[tuple[str, object]]:
    """The titled items inside a menu bar item or a menu item with a submenu."""
    return [
        (title, item)
        for menu in _children(menu_owner, attribute)
        for item in _children(menu, attribute)
        if (title := _text(attribute(item, "AXTitle")))
    ]


def _top_menus(menu_bar: object, attribute: Attribute) -> list[tuple[str, object]]:
    return [
        (title, menu)
        for menu in _children(menu_bar, attribute)
        if (title := _text(attribute(menu, "AXTitle"))) and title != "Apple"
    ]


def menu_paths(
    menu_bar: object, attribute: Attribute, *, deadline: Callable[[], bool]
) -> list[tuple[str, ...]]:
    """Every menu item except the Apple menu (shut down, log out, force quit)."""
    paths: list[tuple[str, ...]] = []

    def walk(owner: object, path: tuple[str, ...]) -> None:
        for title, item in _items(owner, attribute):
            if len(paths) >= MAX_MENU_ITEMS or deadline():
                return
            paths.append((*path, title))
            if len(path) + 1 < MAX_MENU_DEPTH:
                walk(item, (*path, title))

    for title, menu in _top_menus(menu_bar, attribute):
        walk(menu, (title,))
    return paths


def find_menu_item(menu_bar: object, attribute: Attribute, path: tuple[str, ...]) -> object | None:
    choices = _top_menus(menu_bar, attribute)
    found = None
    for part in path:
        found = next((element for title, element in choices if title == part), None)
        if found is None:
            return None
        choices = _items(found, attribute)
    return found


def screen_elements(
    window: object, attribute: Attribute, *, deadline: Callable[[], bool]
) -> list[ScreenElement]:
    found: list[ScreenElement] = []
    stack = [window]
    visited = 0
    while stack and len(found) < MAX_SCREEN_ELEMENTS and visited < MAX_VISITED:
        if deadline():
            break
        element = stack.pop()
        visited += 1
        role = attribute(element, "AXRole")
        if role in USEFUL_ROLES:
            secure = attribute(element, "AXSubrole") == SECURE_SUBROLE
            label = _text(attribute(element, "AXTitle")) or _text(
                attribute(element, "AXDescription")
            )
            value = "" if secure else _text(attribute(element, "AXValue"))
            if label or value or role in ("AXTextField", "AXTextArea"):
                found.append(ScreenElement(str(role), label, value, handle=element))
        stack.extend(reversed(_children(element, attribute)))
    return found
