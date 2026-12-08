"""Runs one action: waits, rechecks, and stops when cancelled (spec sections 4 and 7).

Called on the single action thread. Every call that changes something is claimed
on the cancel token first, so after a cancel nothing more is sent.
"""

import os
import threading
from collections.abc import Callable
from urllib.parse import quote_plus

from sayso.actions.backend_base import ActionBackend, BackendError
from sayso.actions.keys import Shortcut, send_shortcut, shortcut_for
from sayso.brain.mail import Draft, compose_url, is_address, spoken_address
from sayso.clock import Clock
from sayso.models import Action, ActionName, ActionResult, AppInfo
from sayso.brain.files import inside
from sayso.policy import (
    app_refusal,
    click_refusal,
    file_app_refusal,
    folder_app_refusal,
    key_refusal,
    link_refusal,
)
from sayso.safety import (
    BROWSER_IDS,
    NO_PAGE_TYPING_IDS,
    TERMINAL_IDS,
    TEXT_ROLES,
    field_block_reason,
    key_file_reason,
    keys_block_reason,
    press_block_reason,
    quit_block_reason,
    sanitize_text,
    typing_block_reason,
    url_block_reason,
    would_run_reason,
)
from sayso.storage.config import Config

POLL_S = 0.05
FALLBACK_AFTER_S = 1.0
VIEW_WAIT_S = 1.0  # long enough for the slide to another desktop
DOCK_WAIT_S = 1.5
SEARCH_URL = "https://www.google.com/search?q="
NEEDS_ACCESSIBILITY = ActionResult("blocked", "Allow Accessibility in Permissions.")
SENT = ActionResult("sent_unconfirmed")
VERIFIED = ActionResult("verified")
FINDER = AppInfo("Finder", "com.apple.finder")
MAX_REPEATS = 5  # "undo three times": never more than this
SCROLL_PAUSE_S = 0.03  # between the steps of a long scroll
EDGE_STEPS = 25  # "all the way" is this many big steps, then it stops (a feed may never end)
EDGE_FACTOR = 4
FOCUS_WAIT_S = 0.15  # for a field to take the cursor after it is clicked
FIELD_LABELS = {
    "subject": ("subject",), "body": ("message body", "body"), "cc": ("cc",), "bcc": ("bcc",),
}
FRONT_KEYS = frozenset(
    {
        ActionName.SEND, ActionName.UNDO, ActionName.REDO,
        ActionName.GO_BACK, ActionName.GO_FORWARD, ActionName.SAVE,
        ActionName.COPY, ActionName.CUT, ActionName.PASTE, ActionName.SELECT_ALL, ActionName.FIND,
        ActionName.RELOAD, ActionName.ZOOM_IN, ActionName.ZOOM_OUT, ActionName.CLOSE_WINDOW,
        ActionName.NEW_WINDOW, ActionName.NEW_LINE,
    }
)


class _Cancelled(Exception):
    pass


class CancelToken:
    """One per command. cancel() and begin() share a lock, so `acted` is exact."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cancelled = False
        self._acted = False

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True

    @property
    def cancelled(self) -> bool:
        with self._lock:
            return self._cancelled

    @property
    def acted(self) -> bool:
        """Something that changes the Mac was started before any cancel."""
        with self._lock:
            return self._acted

    def begin(self) -> bool:
        """Claim the right to change something now. False once cancelled."""
        with self._lock:
            if self._cancelled:
                return False
            self._acted = True
            return True


def _check(token: CancelToken) -> None:
    if token.cancelled:
        raise _Cancelled


def _change(token: CancelToken, call: Callable[[], None]) -> None:
    if not token.begin():
        raise _Cancelled
    call()


def _app(action: Action) -> AppInfo:
    args = action.args
    return AppInfo(args["name"], args["bundle_id"], args.get("path"))


def _unseen(app: AppInfo) -> str:
    return f"{app.name} is open, but its window did not come into view."


class Executor:
    def __init__(
        self,
        backend: ActionBackend,
        clock: Clock,
        config: Config,
        *,
        on_event: Callable[[str], None] = lambda _: None,
    ) -> None:
        self._on_event = on_event
        self._backend = backend
        self._clock = clock
        self._config = config

    @property
    def backend(self) -> ActionBackend:
        return self._backend

    @property
    def config(self) -> Config:
        return self._config

    def _off_limits(self, app: AppInfo | None) -> ActionResult | None:
        refused = None if app is None else app_refusal(app, self._config)
        return None if refused is None else ActionResult("blocked", refused)

    def run(self, action: Action, token: CancelToken) -> ActionResult:
        handlers: dict[ActionName, Callable[[Action, CancelToken], ActionResult]] = {
            ActionName.OPEN_APP: self._open,
            ActionName.SWITCH_APP: self._open,
            ActionName.QUIT_APP: self._quit,
            ActionName.OPEN_SITE: self._site,
            ActionName.SEARCH_GOOGLE: self._search,
            ActionName.SCROLL: self._scroll,
            ActionName.TYPE_TEXT: self._type,
            ActionName.OPEN_FOLDER: self._folder,
            ActionName.OPEN_FILE: self._file,
            ActionName.COMPOSE_MAIL: self._mail,
            ActionName.FILL_FIELD: self._fill,
            **dict.fromkeys(FRONT_KEYS, self._front_keys),
        }
        try:
            _check(token)
            return handlers.get(action.name, self._tab)(action, token)
        except _Cancelled:
            return ActionResult("cancelled")
        except BackendError:
            return ActionResult("failed", "macOS did not allow that.")

    # --- waiting ---

    def _is_front(self, app: AppInfo) -> bool:
        front = self._backend.front_app()
        return front is not None and front.bundle_id == app.bundle_id

    def _wait(self, done: Callable[[], bool], timeout_s: float, token: CancelToken) -> bool:
        started = self._clock.monotonic()
        while True:
            _check(token)
            if done():
                return True
            if self._clock.monotonic() - started >= timeout_s:
                return False
            self._clock.sleep(POLL_S)

    def _bring_front(self, app: AppInfo, token: CancelToken, *, activate: bool = True) -> str:
        """Bring the app forward where the owner can watch.

        Returns "shown", "unseen" (in front, but no window to be seen) or "not_front".
        macOS may ignore a background app that asks for another to come forward, so the
        Dock icon is pressed when asking was not enough.
        """
        next_force = self._clock.monotonic()
        if activate:
            _change(token, lambda: self._backend.activate(app))
            next_force += FALLBACK_AFTER_S
        forced = docked = False

        def front() -> bool:
            nonlocal next_force, forced, docked
            if self._is_front(app):
                return True
            if self._clock.monotonic() >= next_force:
                next_force += FALLBACK_AFTER_S
                if self._backend.is_running(app.bundle_id):
                    if forced and not docked:
                        docked = True
                        self._press_dock(app, token)
                    else:
                        forced = True
                        _change(token, lambda: self._backend.force_front(app))
            return False

        if not self._wait(front, self._config.app_front_timeout_s, token):
            return "not_front"
        _change(token, lambda: self._backend.show_window(app))

        def seen() -> bool:
            return self._backend.window_in_view(app)

        if self._wait(seen, VIEW_WAIT_S, token):
            return "shown"
        if not docked:
            self._press_dock(app, token)
            if self._wait(seen, DOCK_WAIT_S, token):
                return "shown"
        self._on_event("window_unseen")
        return "unseen"

    def _press_dock(self, app: AppInfo, token: CancelToken) -> None:
        _change(token, lambda: self._backend.press_dock_icon(app))
        self._on_event("dock_used")

    # --- one method per kind of action ---

    def _open(self, action: Action, token: CancelToken) -> ActionResult:
        app = _app(action)
        if blocked := self._off_limits(app):
            return blocked
        shown = self._bring_front(app, token)
        if shown == "shown":
            return VERIFIED
        if shown == "unseen":
            return ActionResult("sent_unconfirmed", _unseen(app))
        return ActionResult("failed", f"{app.name} did not come to the front.")

    def _quit(self, action: Action, token: CancelToken) -> ActionResult:
        app = _app(action)
        if refused := quit_block_reason(app):
            return ActionResult("blocked", refused)
        if blocked := self._off_limits(app):
            return blocked
        if not self._backend.is_running(app.bundle_id):
            return ActionResult("failed", f"{app.name} is not running.")
        _change(token, lambda: self._backend.quit(app))
        gone = self._wait(
            lambda: not self._backend.is_running(app.bundle_id),
            self._config.app_quit_timeout_s,
            token,
        )
        if gone:
            return VERIFIED
        return ActionResult(
            "sent_unconfirmed", f"{app.name} has not quit. It may be asking about unsaved work."
        )

    def _open_url(self, url: str, token: CancelToken) -> ActionResult:
        if refused := url_block_reason(url):
            return ActionResult("blocked", refused)
        browser = self._backend.default_browser()
        if blocked := self._off_limits(browser):
            return blocked
        _change(token, lambda: self._backend.open_url(url))
        if browser:
            # openURL has already launched it; activating again could add a blank window.
            self._bring_front(browser, token, activate=False)
        return SENT

    def _site(self, action: Action, token: CancelToken) -> ActionResult:
        return self._open_url(action.args["url"], token)

    def _search(self, action: Action, token: CancelToken) -> ActionResult:
        return self._open_url(SEARCH_URL + quote_plus(action.args["query"]), token)

    def _folder(self, action: Action, token: CancelToken) -> ActionResult:
        args = action.args
        path = args["path"]
        # Only folders the owner added, checked now: it may have been removed since.
        if path not in {folder.path for folder in self._config.folders}:
            return ActionResult("blocked", "That folder is not in SaySo Settings.")
        app = None
        if "bundle_id" in args:
            app = AppInfo(args["app_name"], args["bundle_id"], args.get("app_path"))
            if refused := folder_app_refusal(app, self._config):
                return ActionResult("blocked", refused)
        _change(token, lambda: self._backend.open_folder(path, app))
        self._bring_front(app or FINDER, token, activate=False)
        return SENT

    def _file(self, action: Action, token: CancelToken) -> ActionResult:
        """Open a file from a saved folder in an app. Never a key press; never runs it."""
        args = action.args
        path, folder = args["path"], args["folder"]
        # Only files in folders the owner added, checked now: it may have been removed since.
        if folder not in {saved.path for saved in self._config.folders} or not inside(path, folder):
            return ActionResult("blocked", "That file is not in a folder saved in SaySo Settings.")
        if refused := key_file_reason(os.path.basename(path)):
            return ActionResult("blocked", refused)
        facts = self._backend.file_facts(path)
        if not facts.exists or not facts.regular or facts.package:
            return ActionResult("blocked", "That is not a file SaySo can open.")
        app = None
        if "bundle_id" in args:
            app = AppInfo(args["app_name"], args["bundle_id"], args.get("app_path"))
            if refused := file_app_refusal(app, self._config):
                return ActionResult("blocked", refused)
        else:
            app = self._backend.default_app(path)
            if refused := would_run_reason(os.path.basename(path), facts.executable, app):
                return ActionResult("blocked", refused)
            if app is None or (refused := file_app_refusal(app, self._config)):
                return ActionResult("blocked", refused or "No app is set to open that file.")
        _check(token)
        _change(token, lambda: self._backend.open_file(path, app))
        self._bring_front(app, token, activate=False)
        return SENT

    def _tab(self, action: Action, token: CancelToken) -> ActionResult:
        app = _app(action)
        if blocked := self._off_limits(app):
            return blocked
        if not self._backend.is_running(app.bundle_id):
            if action.name is ActionName.NEW_TAB:  # launching it is enough
                return self._open(action, token)
            return ActionResult("failed", f"{app.name} is not running.")
        if not self._backend.can_control():
            return NEEDS_ACCESSIBILITY
        if self._bring_front(app, token) == "not_front":
            return ActionResult("failed", f"{app.name} did not come to the front.")
        _check(token)
        if refused := keys_block_reason(self._backend.front_app(), app.bundle_id):
            return ActionResult("blocked", refused)
        _change(token, lambda: self._backend.press(shortcut_for(action)))
        return SENT

    def _front_keys(self, action: Action, token: CancelToken) -> ActionResult:
        """send, undo, redo, back, forward, save: a key in the app already in front.

        Never brings an app forward. The front app must still be the one meant.
        """
        if not self._backend.can_control():
            return NEEDS_ACCESSIBILITY
        intended = action.args.get("bundle_id")
        front = self._backend.front_app()
        if refused := keys_block_reason(front, intended):
            return ActionResult("blocked", refused)
        assert front is not None
        if blocked := self._off_limits(front):
            return blocked
        shortcut = self._shortcut(action, front)
        if refused := key_refusal(front, shortcut.key, shortcut.modifiers, self._config):
            return ActionResult("blocked", refused)
        field = self._backend.focused_field(front)
        if refused := press_block_reason(
            front, intended, shortcut.key, shortcut.modifiers, self._backend.secure_input(), field
        ):
            return ActionResult("blocked", refused)
        _check(token)
        if not token.begin():
            raise _Cancelled
        for press in range(self._times(action)):
            if press:
                self._clock.sleep(SCROLL_PAUSE_S)
                _check(token)
            self._backend.press(shortcut)
        return SENT

    @staticmethod
    def _times(action: Action) -> int:
        """Undo and redo may repeat, up to MAX_REPEATS. Anything unreadable is once."""
        if action.name not in (ActionName.UNDO, ActionName.REDO):
            return 1
        value = action.args.get("times", "1")
        return min(MAX_REPEATS, int(value)) if value.isdecimal() and int(value) > 0 else 1

    def _shortcut(self, action: Action, front: AppInfo) -> Shortcut:
        if action.name is ActionName.CLOSE_WINDOW and front.bundle_id in BROWSER_IDS:
            return Shortcut("w", ("command", "shift"))  # Command-W would only close a tab
        if action.name is not ActionName.SEND:
            return shortcut_for(action)
        title = ""
        if front.bundle_id in BROWSER_IDS:  # a web mail page sends with a different key
            try:
                title = self._backend.front_details(front).title
            except BackendError:
                title = ""
        return send_shortcut(front.bundle_id, title)

    def _mail(self, action: Action, token: CancelToken) -> ActionResult:
        """A Gmail draft from a link. It is never sent from here."""
        args = action.args
        if not is_address(args.get("to", "")):
            return ActionResult("blocked", "That is not an email address.")
        url = compose_url(Draft(args["to"], args.get("subject", ""), args.get("body", "")))
        if refused := link_refusal(url, self._config):
            return ActionResult("blocked", refused)
        return self._open_url(url, token)

    def _fill(self, action: Action, token: CancelToken) -> ActionResult:
        """Click the field with this label, then type into it. Nothing else is ever pressed."""
        name, spoken = action.args["field"], action.args["text"]
        if name not in FIELD_LABELS:
            return ActionResult("blocked", "SaySo does not know that field.")
        words = spoken_address(spoken) if name in ("cc", "bcc") else spoken
        text = sanitize_text(words or "")
        if not text.strip():
            return ActionResult("blocked", "That is not an email address." if words is None else "There was nothing to type.")
        if not self._config.screen_reading:
            return ActionResult("blocked", "Screen reading is switched off in SaySo Settings.")
        if not self._backend.can_control():
            return NEEDS_ACCESSIBILITY
        front = self._backend.front_app()
        if front is None:
            return ActionResult("blocked", "Could not tell which app is in front.")
        if front.bundle_id in TERMINAL_IDS:
            return ActionResult("blocked", "SaySo does not type into terminals.")
        if blocked := self._off_limits(front):
            return blocked
        if self._backend.secure_input():
            return ActionResult("blocked", "SaySo does not type during secure input.")
        found = [
            element
            for element in self._backend.read_screen(front, fields_only=True).elements
            if element.role in TEXT_ROLES
            and element.label.casefold().strip(" \u202a\u202c:") in FIELD_LABELS[name]
        ]
        shown = name.capitalize()
        if len(found) != 1:
            kind = "I couldn't find" if not found else "More than one field is called"
            return ActionResult("failed", f"{kind} a {shown} field here. Nothing was typed.")
        element = found[0]
        if refused := click_refusal(front, element.label, self._config):
            return ActionResult("blocked", refused)
        _check(token)
        if not token.begin():
            raise _Cancelled
        self._backend.press_element(element.handle)
        self._clock.sleep(FOCUS_WAIT_S)
        _check(token)
        refused = typing_block_reason(self._backend.front_app(), front.bundle_id, self._backend.secure_input())
        field = self._backend.focused_field(front)
        if refused or (refused := field_block_reason(field)) or field is None:
            return ActionResult("blocked", refused or "No text field has the cursor.")
        _check(token)
        self._backend.press(Shortcut("a", ("command",)))  # a correction replaces what was there
        self._clock.sleep(FOCUS_WAIT_S)
        return VERIFIED if self._backend.insert_text(field, text) else SENT

    def _scroll(self, action: Action, token: CancelToken) -> ActionResult:
        if not self._backend.can_control():
            return NEEDS_ACCESSIBILITY
        if blocked := self._off_limits(self._backend.front_app()):
            return blocked
        sign = 1 if action.args["direction"] == "down" else -1
        steps, pixels = self._scroll_plan(action.args.get("amount", "page"))
        for step in range(steps):
            if step:
                self._clock.sleep(SCROLL_PAUSE_S)
                _check(token)
            _change(token, lambda: self._backend.scroll(sign * pixels))
        return SENT

    def _scroll_plan(self, amount: str) -> tuple[int, int]:
        """How many wheel steps, and how big. An unknown amount is a plain scroll."""
        pixels = self._config.scroll_pixels
        plans = {
            "little": (1, max(1, pixels // 4)),
            "more": (1, pixels * 2),
            "edge": (EDGE_STEPS, pixels * EDGE_FACTOR),
        }
        return plans.get(amount, (1, pixels))

    def _typing_refusal(self, intended_id: str | None) -> str | None:
        front = self._backend.front_app()
        if refused := typing_block_reason(front, intended_id, self._backend.secure_input()):
            return refused
        return None if front is None else app_refusal(front, self._config)

    def _type(self, action: Action, token: CancelToken) -> ActionResult:
        if not self._backend.can_control():
            return NEEDS_ACCESSIBILITY
        text = sanitize_text(action.args["text"])
        if not text.strip():
            return ActionResult("blocked", "There was nothing to type.")
        intended = action.args.get("bundle_id")
        front = self._backend.front_app()
        refused = typing_block_reason(front, intended, self._backend.secure_input())
        if refused or front is None:
            return ActionResult("blocked", refused or "Could not tell which app is in front.")
        if blocked := self._off_limits(front):
            return blocked
        field = self._backend.focused_field(front)
        page_ok = front.bundle_id in self._config.typing_apps and front.bundle_id not in NO_PAGE_TYPING_IDS
        refused = field_block_reason(field, page_ok=page_ok)
        if refused or field is None:
            return ActionResult("blocked", refused or "No text field has the cursor.")
        _check(token)
        if refused := self._typing_refusal(intended):  # looked up again just before acting
            return ActionResult("blocked", refused)
        if not token.begin():
            raise _Cancelled
        # Inserted once. An unconfirmed insert is never tried again.
        return VERIFIED if self._backend.insert_text(field, text) else SENT
