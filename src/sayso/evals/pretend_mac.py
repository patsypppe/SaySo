"""A Mac that only writes down what it was asked to do. For tests and scoring."""

import os
import tempfile
from dataclasses import replace
from collections.abc import Mapping, Sequence

from sayso.actions.backend_base import FileFacts
from sayso.actions.keys import Shortcut
from sayso.models import AppInfo, FocusedField, FrontDetails, Pane, Screen


class PretendMac:
    """A pretend Mac. Records every call that would change something.

    activate() brings the app forward after `polls_to_front` front_app() calls,
    unless activate_works is False; then only force_front() does, if force_works.
    front_sequence values are returned first, one per front_app() call.
    """

    def __init__(
        self,
        front: AppInfo | None = None,
        *,
        running: Sequence[AppInfo] = (),
        default_browser: AppInfo | None = None,
        control: bool = True,
        secure: bool = False,
        field: FocusedField | None = None,
        fields: Sequence[FocusedField | None] = (),
        insert_ok: bool = True,
        activate_works: bool = True,
        force_works: bool = True,
        polls_to_front: int = 0,
        quits: bool = True,
        front_sequence: Sequence[AppInfo | None] = (),
        errors: Mapping[str, Exception] | None = None,
        menus: Sequence[tuple[str, ...]] = (),
        screen: Screen | None = None,
        details: FrontDetails | None = None,
        in_view: bool = True,
        dock_shows: bool = True,
        facts: Mapping[str, FileFacts] | None = None,
        default_apps: Mapping[str, AppInfo] | None = None,
        panes: Sequence[Pane] = (),
        text: str = "",
        clips: Sequence[str] = (),
        box: FocusedField | None = None,
        boxes: tuple[FocusedField, ...] = (),
        line: str | None = None,
    ) -> None:
        self._line = line
        self.front = front
        self._boxes = boxes or ((box,) if box is not None else ())
        self.typed_into: FocusedField | None = None
        self._menus = list(menus)
        self._screen = screen or Screen("", ())
        self._panes = tuple(panes)
        self._text = text
        self._clips = list(clips)
        self._trash_dir: str | None = None
        self._details = details or FrontDetails()
        self._in_view = in_view
        self._dock_shows = dock_shows
        self._facts = dict(facts or {})
        self._default_apps = dict(default_apps or {})
        self.details_reads = 0
        self.outline_reads = 0
        self._running = {app.bundle_id: app for app in running}
        self._default_browser = default_browser
        self._control = control
        self._secure = secure
        self._field = field
        self._fields = list(fields)  # one per focused_field() call, then `field` again
        self._insert_ok = insert_ok
        self._activate_works = activate_works
        self._force_works = force_works
        self._polls_to_front = polls_to_front
        self._quits = quits
        self._front_sequence = list(front_sequence)
        self._errors = dict(errors or {})
        self._pending: tuple[int, AppInfo] | None = None
        self.calls: list[tuple[str, object]] = []

    def changes(self) -> list[str]:
        return [name for name, _ in self.calls]

    def calls_to(self, name: str) -> list[object]:
        return [value for called, value in self.calls if called == name]

    def _call(self, name: str, value: object) -> None:
        self.calls.append((name, value))
        if name in self._errors:
            raise self._errors[name]

    def front_app(self) -> AppInfo | None:
        if self._front_sequence:
            return self._front_sequence.pop(0)
        if self._pending is not None:
            left, app = self._pending
            if left <= 0:
                self.front, self._pending = app, None
            else:
                self._pending = (left - 1, app)
        return self.front

    def running_apps(self) -> tuple[AppInfo, ...]:
        return tuple(self._running.values())

    def is_running(self, bundle_id: str) -> bool:
        return bundle_id in self._running

    def default_browser(self) -> AppInfo | None:
        return self._default_browser

    def can_control(self) -> bool:
        return self._control

    def activate(self, app: AppInfo) -> None:
        self._call("activate", app)
        self._running[app.bundle_id] = app
        if self._activate_works:
            self._pending = (self._polls_to_front, app)

    def force_front(self, app: AppInfo) -> None:
        self._call("force_front", app)
        if self._force_works:
            self.front = app

    def show_window(self, app: AppInfo) -> None:
        self._call("show_window", app)

    def window_in_view(self, app: AppInfo) -> bool:
        return self._in_view

    def press_dock_icon(self, app: AppInfo) -> None:
        self._call("press_dock_icon", app)
        if self._dock_shows:
            self.front, self._in_view = app, True

    def quit(self, app: AppInfo) -> None:
        self._call("quit", app)
        if self._quits:
            self._running.pop(app.bundle_id, None)

    def open_url(self, url: str) -> None:
        self._call("open_url", url)

    def open_folder(self, path: str, app: AppInfo | None) -> None:
        self._call("open_folder", (path, app))

    def file_facts(self, path: str) -> FileFacts:
        return self._facts.get(path, FileFacts())

    def default_app(self, path: str) -> AppInfo | None:
        return self._default_apps.get(path.rsplit(".", 1)[-1].casefold())

    def open_file(self, path: str, app: AppInfo) -> None:
        self._call("open_file", (path, app))

    def press(self, shortcut: Shortcut) -> None:
        self._call("press", shortcut)

    def open_url_in(self, url: str, app: AppInfo) -> None:
        self._call("open_url_in", (url, app.bundle_id))

    def arrange_window(self, app: AppInfo, place: str) -> None:
        self._call("arrange_window", place)

    def switch_desktop(self, direction: str) -> None:
        self._call("switch_desktop", direction)

    def media_key(self, key: str) -> None:
        self._call("media_key", key)

    def clipboard_history(self) -> tuple[str, ...]:
        return tuple(self._clips)

    def set_clipboard(self, text: str) -> None:
        self._call("set_clipboard", text)
        self._clips = [text, *(clip for clip in self._clips if clip != text)]

    def forget_clipboard(self) -> None:
        self._clips = []

    def trash(self, path: str) -> str:
        """Moves it into a folder of its own, like the real Trash, so it can be put back."""
        self._call("trash", path)
        if self._trash_dir is None:
            self._trash_dir = tempfile.mkdtemp(prefix="pretend-trash-")
        landed = os.path.join(self._trash_dir, f"{len(os.listdir(self._trash_dir))} {os.path.basename(path)}")
        os.rename(path, landed)
        return landed

    def reveal(self, path: str) -> None:
        self._call("reveal", path)

    def scroll(self, pixels: int, at: tuple[float, float] | None = None) -> None:
        self._call("scroll", pixels if at is None else (pixels, at))

    def scroll_panes(self, app: AppInfo) -> tuple[Pane, ...]:
        return self._panes

    def secure_input(self) -> bool:
        return self._secure

    def focused_field(self, app: AppInfo) -> FocusedField | None:
        return self._fields.pop(0) if self._fields else self._field

    def text_boxes(self, app: AppInfo) -> tuple[FocusedField, ...]:
        self._call("text_boxes", app.bundle_id)
        return self._boxes

    def cursor_line(self, field: FocusedField) -> str | None:
        return self._line

    def type_keys(self, text: str) -> None:
        self._call("type_keys", text)

    def insert_text(self, field: FocusedField, text: str) -> bool:
        self.typed_into = field
        self._call("insert_text", text)
        return self._insert_ok

    def paste_text(self, field: FocusedField, text: str) -> bool:
        self.typed_into = field
        self._call("paste_text", text)
        return self._insert_ok

    def front_details(self, app: AppInfo, *, outline: bool = False) -> FrontDetails:
        self.details_reads += 1
        self.outline_reads += int(outline)
        if "front_details" in self._errors:
            raise self._errors["front_details"]
        return self._details

    def menu_items(self, app: AppInfo) -> list[tuple[str, ...]]:
        return list(self._menus)

    def choose_menu(self, app: AppInfo, path: tuple[str, ...]) -> None:
        self._call("choose_menu", path)

    def read_screen(self, app: AppInfo, *, fields_only: bool = False, find: str = "") -> Screen:
        if not find:
            return self._screen
        words = find.casefold().split()
        found = tuple(
            e for e in self._screen.elements if any(w in f"{e.label} {e.value}".casefold() for w in words)
        )
        return replace(self._screen, elements=found)

    def read_text(self, app: AppInfo, limit: int) -> str:
        return self._text[:limit]

    def press_element(self, handle: object) -> None:
        self._call("press_element", handle)
