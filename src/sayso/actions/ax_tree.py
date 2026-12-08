"""Reading menus and windows from Accessibility elements. No macOS imports."""

from collections.abc import Callable, Iterable

from sayso.models import ScreenElement
from sayso.safety import SECURE_SUBROLE

MAX_MENU_ITEMS = 400
MAX_MENU_DEPTH = 3
MAX_SCREEN_ELEMENTS = 100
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
    window: object,
    attribute: Attribute,
    *,
    deadline: Callable[[], bool],
    only: tuple[str, ...] = (),
) -> list[ScreenElement]:
    """The window's controls in reading order. With `only`, just those roles, so a crowded
    window cannot hide a field behind its first hundred rows of text."""
    found: list[ScreenElement] = []
    stack = [window]
    visited = 0
    while stack and len(found) < MAX_SCREEN_ELEMENTS and visited < MAX_VISITED:
        if deadline():
            break
        element = stack.pop()
        visited += 1
        role = attribute(element, "AXRole")
        if role in USEFUL_ROLES and (not only or role in only):
            secure = attribute(element, "AXSubrole") == SECURE_SUBROLE
            label = _text(attribute(element, "AXTitle")) or _text(
                attribute(element, "AXDescription")
            )
            value = "" if secure else _text(attribute(element, "AXValue"))
            if label or value or role in ("AXTextField", "AXTextArea"):
                found.append(ScreenElement(str(role), label, value, handle=element))
        stack.extend(reversed(_children(element, attribute)))
    return found


OUTLINE_ROLES = frozenset(
    {
        "AXButton", "AXLink", "AXTextField", "AXTextArea", "AXComboBox", "AXCheckBox",
        "AXRadioButton", "AXPopUpButton", "AXMenuButton", "AXTab", "AXRow", "AXCell",
        "AXDisclosureTriangle",
    }  # fmt: skip
)
_HOLDS_TEXT = frozenset({"AXRow", "AXCell"})
MAX_OUTLINE = 40
MAX_OUTLINE_LABEL = 40
MAX_OUTLINE_VISITED = 1500


def _first_text(element: object, attribute: Attribute, depth: int = 2) -> str:
    for child in _children(element, attribute):
        if attribute(child, "AXRole") == "AXStaticText":
            if text := _text(attribute(child, "AXValue")):
                return text
        if depth > 1 and (text := _first_text(child, attribute, depth - 1)):
            return text
    return ""


def outline_elements(
    window: object,
    attribute: Attribute,
    *,
    deadline: Callable[[], bool],
    limit: int = MAX_OUTLINE,
) -> list[ScreenElement]:
    """The window's controls, with labels only: never a value, a secure field or a terminal."""
    found: list[ScreenElement] = []
    stack = list(reversed(_children(window, attribute)))
    visited = 0
    while stack and len(found) < limit and visited < MAX_OUTLINE_VISITED and not deadline():
        element = stack.pop()
        visited += 1
        role = attribute(element, "AXRole")
        if role in OUTLINE_ROLES and attribute(element, "AXSubrole") != SECURE_SUBROLE:
            label = _text(attribute(element, "AXTitle")) or _text(
                attribute(element, "AXDescription")
            )
            if not label and role in _HOLDS_TEXT:
                label = _first_text(element, attribute)
            label = label[:MAX_OUTLINE_LABEL]
            if label and not label.casefold().startswith("terminal"):
                found.append(ScreenElement(str(role), label, "", handle=element))
        stack.extend(reversed(_children(element, attribute)))
    return found

