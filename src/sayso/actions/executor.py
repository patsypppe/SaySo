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
SEARCH_URL = "https://www.google.com/search?q="
NEEDS_ACCESSIBILITY = ActionResult("blocked", "Allow Accessibility in Permissions.")
SENT = ActionResult("sent_unconfirmed")
VERIFIED = ActionResult("verified")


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


class Executor:
    def __init__(self, backend: ActionBackend, clock: Clock, config: Config) -> None:
        self._backend = backend
        self._clock = clock
        self._config = config

    @property
    def backend(self) -> ActionBackend:
        return self._backend

    def run(self, action: Action, token: CancelToken) -> ActionResult:
        handlers: dict[ActionName, Callable[[Action, CancelToken], ActionResult]] = {
            ActionName.OPEN_APP: self._open,
            ActionName.SWITCH_APP: self._open,
            ActionName.QUIT_APP: self._quit,
            ActionName.OPEN_SITE: self._site,
            ActionName.SEARCH_GOOGLE: self._search,
            ActionName.SCROLL: self._scroll,
            ActionName.TYPE_TEXT: self._type,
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

    def _bring_front(self, app: AppInfo, token: CancelToken) -> bool:
        _change(token, lambda: self._backend.activate(app))
        next_force = self._clock.monotonic() + FALLBACK_AFTER_S

        def front() -> bool:
            nonlocal next_force
            if self._is_front(app):
                return True
            if self._clock.monotonic() >= next_force:
                next_force += FALLBACK_AFTER_S
                if self._backend.is_running(app.bundle_id):
                    _change(token, lambda: self._backend.force_front(app))
            return False

        return self._wait(front, self._config.app_front_timeout_s, token)

    # --- one method per kind of action ---

    def _open(self, action: Action, token: CancelToken) -> ActionResult:
        app = _app(action)
        if self._bring_front(app, token):
            return VERIFIED
        return ActionResult("failed", f"{app.name} did not come to the front.")

    def _quit(self, action: Action, token: CancelToken) -> ActionResult:
        app = _app(action)
        if refused := quit_block_reason(app):
            return ActionResult("blocked", refused)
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
        _change(token, lambda: self._backend.open_url(url))
        return SENT

    def _site(self, action: Action, token: CancelToken) -> ActionResult:
        return self._open_url(action.args["url"], token)

    def _search(self, action: Action, token: CancelToken) -> ActionResult:
        return self._open_url(SEARCH_URL + quote_plus(action.args["query"]), token)

    def _tab(self, action: Action, token: CancelToken) -> ActionResult:
        app = _app(action)
        if not self._backend.is_running(app.bundle_id):
            if action.name is ActionName.NEW_TAB:  # launching it is enough
                return self._open(action, token)
            return ActionResult("failed", f"{app.name} is not running.")
        if not self._backend.can_control():
            return NEEDS_ACCESSIBILITY
        if not self._bring_front(app, token):
            return ActionResult("failed", f"{app.name} did not come to the front.")
        _check(token)
        if refused := keys_block_reason(self._backend.front_app(), app.bundle_id):
            return ActionResult("blocked", refused)
        _change(token, lambda: self._backend.press(shortcut_for(action)))
        return SENT

    def _scroll(self, action: Action, token: CancelToken) -> ActionResult:
        if not self._backend.can_control():
            return NEEDS_ACCESSIBILITY
        sign = 1 if action.args["direction"] == "down" else -1
        _change(token, lambda: self._backend.scroll(sign * self._config.scroll_pixels))
        return SENT

    def _typing_refusal(self, intended_id: str | None) -> str | None:
        return typing_block_reason(
            self._backend.front_app(), intended_id, self._backend.secure_input()
        )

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
