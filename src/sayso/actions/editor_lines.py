"""Going to a line in a code editor, done by SaySo rather than acted out by the model.

The editor's own key opens its Go to Line box. The number is typed only once the cursor has
moved into that new box, so it can never land in the file. Models mix up cmd+g (Find Next)
and ctrl+g (Go to Line), and could stop with the box still open.
"""

from sayso.actions.backend_base import ActionBackend
from sayso.actions.keys import Shortcut
from sayso.clock import Clock
from sayso.models import AppInfo, FocusedField
from sayso.policy import CODE_EDITOR_IDS, JETBRAINS_PREFIX
from sayso.safety import SECURE_SUBROLE, TEXT_ROLES, is_terminal_field

MAX_LINE = 1_000_000
MAX_LINE_TEXT = 300  # of one line's text, told to the model
BOX_WAIT_S = 1.5  # a web-based editor opens its box in well under a second
BOX_POLL_S = 0.05
RETURN = Shortcut("return")
LINE_END = Shortcut("right", ("command",))
_CONTROL_G = Shortcut("g", ("control",))  # VS Code, Cursor, Windsurf and the like
_COMMAND_L = Shortcut("l", ("command",))  # Xcode and JetBrains


def line_key(app: AppInfo) -> Shortcut | None:
    """The key that opens the editor's Go to Line box, or None outside a code editor."""
    if app.bundle_id == "com.apple.dt.Xcode" or app.bundle_id.startswith(JETBRAINS_PREFIX):
        return _COMMAND_L
    return _CONTROL_G if app.bundle_id in CODE_EDITOR_IDS else None


def _is_new_box(field: FocusedField | None, before: FocusedField | None) -> bool:
    return (
        field is not None
        and field != before
        and field.role in TEXT_ROLES
        and field.subrole != SECURE_SUBROLE
        and not is_terminal_field(field)
    )


def wait_for_line_box(
    backend: ActionBackend, clock: Clock, app: AppInfo, before: FocusedField | None
) -> FocusedField | None:
    """The box the cursor moved into after the key, or None if it never opened."""
    give_up_at = clock.monotonic() + BOX_WAIT_S
    while True:
        field = backend.focused_field(app)
        if _is_new_box(field, before):
            return field
        if clock.monotonic() >= give_up_at:
            return None
        clock.sleep(BOX_POLL_S)


def wait_to_leave(backend: ActionBackend, clock: Clock, app: AppInfo, box: FocusedField) -> bool:
    """True once the cursor is back out of the box, in the file."""
    give_up_at = clock.monotonic() + BOX_WAIT_S
    while True:
        if backend.focused_field(app) != box:
            return True
        if clock.monotonic() >= give_up_at:
            return False
        clock.sleep(BOX_POLL_S)


def line_at(text: str, offset: int) -> str:
    """The line holding the cursor. `offset` counts UTF-16 units, as macOS does."""
    units = text.encode("utf-16-le")
    before = units[: max(0, offset) * 2].decode("utf-16-le", errors="ignore")
    start = before.rfind("\n") + 1
    end = text.find("\n", len(before))
    return text[start : len(text) if end < 0 else end][:MAX_LINE_TEXT]
