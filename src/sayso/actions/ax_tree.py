"""Reading menus and windows from Accessibility elements. No macOS imports."""

import re
from collections.abc import Callable, Iterable

from sayso.models import Pane, ScreenElement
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


Frame = tuple[float, float, float, float]  # x, y, width, height


def _overlaps(frame: Frame, view: Frame) -> bool:
    x, y, width, height = frame
    left, top, view_width, view_height = view
    return x < left + view_width and x + width > left and y < top + view_height and y + height > top


def _label(element: object, attribute: Attribute) -> str:
    return _text(attribute(element, "AXTitle")) or _text(attribute(element, "AXDescription"))


def screen_elements(
    window: object,
    attribute: Attribute,
    *,
    deadline: Callable[[], bool],
    only: tuple[str, ...] = (),
    frame_of: Callable[[object], Frame | None] | None = None,
    view: Frame | None = None,
) -> list[ScreenElement]:
    """The window's controls in reading order. With `only`, just those roles, so a crowded
    window cannot hide a field behind its first hundred rows of text. With a view, only what
    is on screen: a long page then shows its visible part, and a scroll shows the next part.
    Elements that do not say where they are are kept."""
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
            label = _label(element, attribute)
            value = "" if secure else _text(attribute(element, "AXValue"))
            if label or value or role in ("AXTextField", "AXTextArea"):
                frame = None if frame_of is None or view is None else frame_of(element)
                if frame is None or _overlaps(frame, view):
                    found.append(ScreenElement(str(role), label, value, handle=element))
        stack.extend(reversed(_children(element, attribute)))
    return found


MAX_FOUND = 15
MAX_FOUND_LABEL = 120
# Words that say what kind of thing it is, or join words: alone they would match almost anything.
FILLER = frozenset(
    {
        "a", "an", "the", "in", "on", "of", "to", "for", "and", "or", "at", "by", "with", "my",
        "this", "that", "it", "link", "links", "button", "result", "results", "one",
    }  # fmt: skip
)
CLICKABLE_ROLES = frozenset(
    {
        "AXButton", "AXLink", "AXTab", "AXMenuItem", "AXCheckBox", "AXRadioButton", "AXPopUpButton",
        "AXMenuButton", "AXRow", "AXCell", "AXDisclosureTriangle", "AXTextField", "AXTextArea",
        "AXComboBox", "AXSearchField",
    }  # fmt: skip
)
_TEXT_ROLES_INSIDE = frozenset({"AXStaticText", "AXHeading"})


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())


def _matched(text: str, wanted: list[str]) -> frozenset[str]:
    """The wanted words that start one of the text's words: "review" finds "reviews",
    "in" never finds "Shopping"."""
    words = _words(text)
    return frozenset(want for want in wanted if any(word.startswith(want) for word in words))


def find_elements(
    window: object, attribute: Attribute, words: str, *, deadline: Callable[[], bool]
) -> list[ScreenElement]:
    """Clickable elements anywhere in the window, on screen or not, whose text has the words.

    Text inside a link or button (a result's title) counts for that link or button, and is
    shown with its name. When some match every word, only those are given; otherwise the
    most words come first, then reading order. Passwords never match."""
    said = list(dict.fromkeys(_words(words)))
    wanted = [word for word in said if word not in FILLER] or said
    if not wanted:
        return []
    hits: dict[int, tuple[frozenset[str], int, ScreenElement]] = {}  # by element: words, order
    stack: list[tuple[object, object | None]] = [(window, None)]
    visited = 0
    while stack and visited < MAX_VISITED and not deadline():
        element, around = stack.pop()
        visited += 1
        role = attribute(element, "AXRole")
        secure = attribute(element, "AXSubrole") == SECURE_SUBROLE
        own = "" if secure else " ".join(
            part for part in (_label(element, attribute), _text(attribute(element, "AXValue"))) if part
        )
        clickable = role in CLICKABLE_ROLES and not secure
        target = element if clickable else around if role in _TEXT_ROLES_INSIDE else None
        if target is not None and own and (matched := _matched(own, wanted)):
            best = hits.get(id(target))
            if best is None or len(matched) > len(best[0]):
                if target is element:
                    found = ScreenElement(str(role), own, "", handle=element)
                else:
                    name = _label(target, attribute)
                    covers = len(_matched(name, wanted)) >= len(matched)
                    shown = own if not name else name if covers else f"{name} ({own})"
                    found = ScreenElement(str(attribute(target, "AXRole")), shown[:MAX_FOUND_LABEL], "", handle=target)
                hits[id(target)] = (matched, best[1] if best is not None else visited, found)
        inside = element if clickable else around
        stack.extend((child, inside) for child in reversed(_children(element, attribute)))
    every = [hit for hit in hits.values() if len(hit[0]) == len(wanted)]
    if every:
        ranked = sorted(every, key=lambda hit: hit[1])
    else:  # a word few elements have says more than one many have
        often = {want: sum(want in hit[0] for hit in hits.values()) for want in wanted}
        ranked = sorted(hits.values(), key=lambda hit: (-sum(1 / often[w] for w in hit[0]), hit[1]))
    return [hit[2] for hit in ranked[:MAX_FOUND]]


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



MIN_PANE = 60  # points: anything smaller is a control, not a part of the window
MAX_PANES = 30
Frame = Callable[[object], "tuple[float, float, float, float] | None"]


def scroll_areas(
    window: object, attribute: Attribute, frame: Frame, *, deadline: Callable[[], bool]
) -> list[Pane]:
    """The window's scroll areas, outermost only: one inside another is part of it."""
    found: list[Pane] = []
    stack = [window]
    visited = 0
    while stack and visited < MAX_VISITED and len(found) < MAX_PANES and not deadline():
        element = stack.pop()
        visited += 1
        if attribute(element, "AXRole") == "AXScrollArea" and (box := frame(element)):
            x, y, width, height = box
            if width >= MIN_PANE and height >= MIN_PANE:
                found.append(Pane(x, y, width, height))
        stack.extend(reversed(_children(element, attribute)))
    return [pane for pane in found if not any(_inside(pane, other) for other in found if other != pane)]


def _inside(inner: Pane, outer: Pane, slack: float = 2.0) -> bool:
    return (
        inner.x >= outer.x - slack and inner.y >= outer.y - slack
        and inner.x + inner.width <= outer.x + outer.width + slack
        and inner.y + inner.height <= outer.y + outer.height + slack
    )


TEXT_ROLES_READ = frozenset({"AXStaticText", "AXTextArea", "AXHeading"})
MAX_ELEMENT_TEXT = 1500


def window_text(
    window: object, attribute: Attribute, *, deadline: Callable[[], bool], limit: int
) -> str:
    """The window's visible text in reading order, one piece per line. Never a password
    field, and never more than `limit` characters."""
    lines: list[str] = []
    size = 0
    stack = [window]
    visited = 0
    while stack and visited < MAX_VISITED and size < limit and not deadline():
        element = stack.pop()
        visited += 1
        role = attribute(element, "AXRole")
        if role in TEXT_ROLES_READ and attribute(element, "AXSubrole") != SECURE_SUBROLE:
            value = attribute(element, "AXValue")
            raw = value if isinstance(value, str) else attribute(element, "AXTitle")
            text = " ".join(raw.split())[:MAX_ELEMENT_TEXT] if isinstance(raw, str) else ""
            if text:
                lines.append(text)
                size += len(text) + 1
        stack.extend(reversed(_children(element, attribute)))
    return "\n".join(lines)[:limit]
