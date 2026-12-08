"""The interface between SaySo and the computer it controls.

These are small primitives. Every rule about when they may be used lives in the
executor and safety.py, so it is tested without a Mac.
"""

from dataclasses import dataclass
from typing import Protocol

from sayso.actions.keys import Shortcut
from sayso.models import AppInfo, FocusedField, FrontDetails, Pane, Screen


class BackendError(Exception):
    """macOS refused or failed to do something."""


@dataclass(frozen=True)
class FileFacts:
    exists: bool = True
    regular: bool = True  # an ordinary file, not a folder
    package: bool = False  # a bundle such as an .app, which opening would launch
    executable: bool = False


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

    def show_window(self, app: AppInfo) -> None:
        """Put a running app's window on screen, above the others. Best effort."""
        ...

    def window_in_view(self, app: AppInfo) -> bool:
        """The owner can see one of the app's windows right now."""
        ...

    def press_dock_icon(self, app: AppInfo) -> None:
        """The same as clicking the app in the Dock, which macOS always honours."""
        ...

    def quit(self, app: AppInfo) -> None:
        """A normal quit request. Never a forced one."""
        ...

    def open_url(self, url: str) -> None: ...

    def open_folder(self, path: str, app: AppInfo | None) -> None:
        """Open a folder in Finder, or in the given app. Refuses anything not a folder."""
        ...

    def file_facts(self, path: str) -> FileFacts: ...

    def default_app(self, path: str) -> AppInfo | None:
        """The app macOS would use to open the file."""
        ...

    def open_file(self, path: str, app: AppInfo) -> None:
        """Open the file in this app. Never runs it, and never presses a key."""
        ...

    def press(self, shortcut: Shortcut) -> None: ...

    def open_url_in(self, url: str, app: AppInfo) -> None:
        """Open a link in this browser, not the default one."""
        ...

    def arrange_window(self, app: AppInfo, place: str) -> None:
        """The app's front window: a half of the screen, fill, centre, full screen or minimised."""
        ...

    def switch_desktop(self, direction: str) -> None:
        """"next" or "previous" desktop (Mission Control's own shortcut)."""
        ...

    def media_key(self, key: str) -> None:
        """Play or pause, next, previous, volume up or down, mute: the keyboard's own keys."""
        ...

    def clipboard_history(self) -> tuple[str, ...]:
        """Recent plain-text copies, newest first, kept in memory only. Never private items."""
        ...

    def set_clipboard(self, text: str) -> None: ...

    def trash(self, path: str) -> str:
        """Move the item to the Trash; returns where it now is, so it can be put back."""
        ...

    def reveal(self, path: str) -> None:
        """Select the item in a Finder window."""
        ...

    def forget_clipboard(self) -> None: ...

    def scroll(self, pixels: int, at: tuple[float, float] | None = None) -> None:
        """Positive scrolls down. With `at`, the pointer is moved there for the scroll and put back."""
        ...

    def scroll_panes(self, app: AppInfo) -> tuple[Pane, ...]:
        """The scrollable areas of the app's front window, for "scroll the sidebar"."""
        ...

    def secure_input(self) -> bool: ...

    def focused_field(self, app: AppInfo) -> FocusedField | None: ...

    def text_boxes(self, app: AppInfo) -> tuple[FocusedField, ...]:
        """Every text box in the front window that can be typed into, such as a chat app's
        message box and its search box. Empty if the window could not all be read."""
        ...

    def insert_text(self, field: FocusedField, text: str) -> bool:
        """Insert at the cursor. True only if the text was then seen in the field."""
        ...

    def paste_text(self, field: FocusedField, text: str) -> bool:
        """Several lines into that field with one paste, exactly as given. The owner's
        clipboard is put back afterwards. True if the field was seen to change."""
        ...

    def type_keys(self, text: str) -> None:
        """Type at the cursor with no field to check: for a terminal, which is never read."""
        ...

    def front_details(self, app: AppInfo, *, outline: bool = False) -> FrontDetails:
        """Title, focused control, selected text and the open file, read quickly.

        With `outline`, also a short list of the window's controls. May ask a web-based app
        to share its contents (once); never waits long.
        """
        ...

    def menu_items(self, app: AppInfo) -> list[tuple[str, ...]]:
        """The app's menu items as paths such as ("File", "Save")."""
        ...

    def choose_menu(self, app: AppInfo, path: tuple[str, ...]) -> None: ...

    def read_screen(self, app: AppInfo, *, fields_only: bool = False, find: str = "") -> Screen:
        """The front window's title and the elements on screen. Never reads secure fields.

        With `fields_only`, just the text fields and areas, from a crowded window too. With
        `find`, clickable elements anywhere in the window whose text has those words."""
        ...

    def read_text(self, app: AppInfo, limit: int) -> str:
        """The front window's visible text, up to `limit` characters. Never a secure field."""
        ...

    def cursor_line(self, field: FocusedField) -> str | None:
        """The text of the line holding the cursor in an editor, or None if it cannot be read."""
        return None

    def press_element(self, handle: object) -> None: ...
