"""The front window's title, focused control and selected text (pure: no macOS imports).

What is in a box is never read here, and the selection only when
safety.may_read_selection() allows it.
"""

from collections.abc import Callable
from typing import Any

from sayso.models import FocusedField, FrontDetails
from sayso.safety import SECURE_SUBROLE, is_terminal_field, may_read_selection

Attribute = Callable[[Any, str], Any]


def read_front(root: Any, attribute: Attribute, *, secure_input: bool) -> FrontDetails:
    window = attribute(root, "AXFocusedWindow")
    title = "" if window is None else str(attribute(window, "AXTitle") or "")
    if secure_input:
        return FrontDetails(title)
    element = attribute(root, "AXFocusedUIElement")
    if element is None:
        return FrontDetails(title)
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
    return FrontDetails(title, role, label, selection)
