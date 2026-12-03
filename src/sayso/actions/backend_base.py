"""The interface between SaySo and the computer it controls.

These are small primitives. Every rule about when they may be used lives in the
executor and safety.py, so it is tested without a Mac.
"""

from typing import Protocol

from sayso.actions.keys import Shortcut
from sayso.models import AppInfo, FocusedField, Screen


class BackendError(Exception):
    """macOS refused or failed to do something."""


class ActionBackend(Protocol):
    def front_app(self) -> AppInfo | None: ...

    def running_apps(self) -> tuple[AppInfo, ...]: ...

    def is_running(self, bundle_id: str) -> bool: ...

    def default_browser(self) -> AppInfo | None: ...

    def can_control(self) -> bool:
        """Accessibility is allowed: keys, scrolling and typing can work."""
        ...

    def activate(self, app: AppInfo) -> None:
        """Launch the app, or ask it to come forward."""
        ...

    def force_front(self, app: AppInfo) -> None:
        """A second way to bring a running app forward."""
        ...

    def quit(self, app: AppInfo) -> None:
        """A normal quit request. Never a forced one."""
        ...

    def open_url(self, url: str) -> None: ...

    def press(self, shortcut: Shortcut) -> None: ...

    def scroll(self, pixels: int) -> None:
        """Positive scrolls down."""
        ...

    def secure_input(self) -> bool: ...

    def focused_field(self, app: AppInfo) -> FocusedField | None: ...

    def insert_text(self, field: FocusedField, text: str) -> bool:
        """Insert at the cursor. True only if the text was then seen in the field."""
        ...

    def menu_items(self, app: AppInfo) -> list[tuple[str, ...]]:
        """The app's menu items as paths such as ("File", "Save")."""
        ...

    def choose_menu(self, app: AppInfo, path: tuple[str, ...]) -> None: ...

    def read_screen(self, app: AppInfo) -> Screen:
        """The front window's title and elements. Never reads secure fields."""
        ...

    def press_element(self, handle: object) -> None: ...
