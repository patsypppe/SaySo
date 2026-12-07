"""Runs one action: waits, rechecks, and stops when cancelled (spec sections 4 and 7).

Called on the single action thread. Every call that changes something is claimed
on the cancel token first, so after a cancel nothing more is sent.
"""

import threading
from collections.abc import Callable
from urllib.parse import quote_plus

from sayso.actions.backend_base import ActionBackend, BackendError
from sayso.actions.keys import shortcut_for
from sayso.clock import Clock
from sayso.models import Action, ActionName, ActionResult, AppInfo
from sayso.policy import app_refusal, folder_app_refusal
from sayso.safety import (
    field_block_reason,
    keys_block_reason,
    quit_block_reason,
    sanitize_text,
    typing_block_reason,
    url_block_reason,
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

    def _scroll(self, action: Action, token: CancelToken) -> ActionResult:
        if not self._backend.can_control():
            return NEEDS_ACCESSIBILITY
        if blocked := self._off_limits(self._backend.front_app()):
            return blocked
        sign = 1 if action.args["direction"] == "down" else -1
        _change(token, lambda: self._backend.scroll(sign * self._config.scroll_pixels))
        return SENT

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
        refused = field_block_reason(field)
        if refused or field is None:
            return ActionResult("blocked", refused or "No text field has the cursor.")
        _check(token)
        if refused := self._typing_refusal(intended):  # looked up again just before acting
            return ActionResult("blocked", refused)
        if not token.begin():
            raise _Cancelled
        # Inserted once. An unconfirmed insert is never tried again.
        return VERIFIED if self._backend.insert_text(field, text) else SENT
