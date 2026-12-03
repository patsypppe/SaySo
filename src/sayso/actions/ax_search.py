"""Find the focused text field by walking a window's elements. No macOS imports.

Needed because some apps (Claude, seen on macOS 26.4) do not answer "which
element has focus", yet do mark the field itself as focused.
"""

from collections.abc import Callable, Iterable

from sayso.safety import TEXT_ROLES

MAX_ELEMENTS = 6000


def find_focused_text[T](
    root: T,
    attribute: Callable[[T, str], object],
    *,
    max_elements: int = MAX_ELEMENTS,
    deadline: Callable[[], bool],
) -> T | None:
    """The one focused text element. None if there are none or several, or the
    search could not finish: a partial search could pick the wrong field."""
    found: list[T] = []
    stack: list[T] = [root]
    seen = 0
    while stack:
        if seen >= max_elements or deadline():
            return None
        element = stack.pop()
        seen += 1
        if attribute(element, "AXRole") in TEXT_ROLES and attribute(element, "AXFocused"):
            found.append(element)
            if len(found) > 1:
                return None
        children = attribute(element, "AXChildren")
        if isinstance(children, Iterable):
            stack.extend(children)
    return found[0] if found else None
