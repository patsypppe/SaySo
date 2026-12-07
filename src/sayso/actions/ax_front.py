"""The front window's title, focused control and selected text (pure: no macOS imports).

What is in a box is never read here, and the selection only when
safety.may_read_selection() allows it.
"""

from collections.abc import Callable
from typing import Any
from urllib.parse import unquote, urlsplit

from sayso.actions.ax_tree import outline_elements
from sayso.models import FocusedField, FrontDetails
from sayso.safety import SECURE_SUBROLE, is_terminal_field, may_read_selection

Attribute = Callable[[Any, str], Any]


def _document(window: Any, attribute: Attribute) -> str:
    """The open file's path, only when the window says it is a local file."""
    url = attribute(window, "AXDocument") if window is not None else None
    if not isinstance(url, str) or not url.startswith("file://"):
        return ""
    return unquote(urlsplit(url).path)


def read_front(
    root: Any,
    attribute: Attribute,
    *,
    secure_input: bool,
    outline_deadline: Callable[[], bool] | None = None,
) -> FrontDetails:
    """With `outline_deadline`, also a short outline of the window's controls."""
    window = attribute(root, "AXFocusedWindow")
    title = "" if window is None else str(attribute(window, "AXTitle") or "")
    if secure_input:
        return FrontDetails(title)
    document = _document(window, attribute)
    controls = (
        ()
        if window is None or outline_deadline is None
        else tuple(outline_elements(window, attribute, deadline=outline_deadline))
    )
    element = attribute(root, "AXFocusedUIElement")
    if element is None:
        return FrontDetails(title, document=document, controls=controls)
    role = str(attribute(element, "AXRole") or "")
    subrole = str(attribute(element, "AXSubrole") or "")
    if subrole == SECURE_SUBROLE:
        return FrontDetails(title)  # not even the label of a password box
    label = str(attribute(element, "AXDescription") or attribute(element, "AXTitle") or "")
    field = FocusedField(role, subrole, False, label=label)
    if is_terminal_field(field):
        return FrontDetails(title)
    selection = (
        str(attribute(element, "AXSelectedText") or "")
        if may_read_selection(field, secure_input)
        else ""
    )
    return FrontDetails(title, role, label, selection, document, controls)
