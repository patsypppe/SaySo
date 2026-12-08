"""Running the everyday actions: windows, desktops, media keys, an earlier copy, a site in a
named browser. The same rules as every action: the front app is checked, apps the owner
switched off are left alone, and nothing is done after a cancel."""

from collections.abc import Callable

from sayso.actions.backend_base import ActionBackend
from sayso.actions.cancel import CancelToken, _Cancelled, _change, _check
from sayso.actions.keys import Shortcut
from sayso.brain.everyday import MEDIA_KEYS, PLACES
from sayso.clock import Clock
from sayso.models import Action, ActionResult, AppInfo
from sayso.policy import app_refusal, key_refusal, link_refusal
from sayso.safety import BROWSER_IDS, keys_block_reason, press_block_reason, url_block_reason
from sayso.storage.config import Config

SENT = ActionResult("sent_unconfirmed")
NEEDS_ACCESSIBILITY = ActionResult("blocked", "Allow Accessibility in Permissions.")
PASTE = Shortcut("v", ("command",))
CLIPBOARD_SETTLE_S = 0.05
MAX_BACK = 5


class EverydayActions:
    def __init__(
        self,
        backend: ActionBackend,
        clock: Clock,
        config: Callable[[], Config],
        bring_front: Callable[[AppInfo, CancelToken], object],
    ) -> None:
        self._backend = backend
        self._clock = clock
        self._config = config
        self._bring_front = bring_front

    def _off_limits(self, app: AppInfo | None) -> ActionResult | None:
        refused = None if app is None else app_refusal(app, self._config())
        return None if refused is None else ActionResult("blocked", refused)

    def arrange(self, action: Action, token: CancelToken) -> ActionResult:
        place = action.args.get("place", "")
        if place not in PLACES:
            return ActionResult("blocked", "SaySo does not know that window place.")
        if not self._backend.can_control():
            return NEEDS_ACCESSIBILITY
        front = self._backend.front_app()
        if front is None or front.bundle_id != action.args.get("bundle_id"):
            return ActionResult("blocked", "The front app changed, so SaySo stopped.")
        if blocked := self._off_limits(front):
            return blocked
        _change(token, lambda: self._backend.arrange_window(front, place))
        return SENT

    def desktop(self, action: Action, token: CancelToken) -> ActionResult:
        direction = action.args.get("direction", "")
        if direction not in ("next", "previous"):
            return ActionResult("blocked", "Say next or previous desktop.")
        if not self._backend.can_control():
            return NEEDS_ACCESSIBILITY
        if self._backend.secure_input():
            return ActionResult("blocked", "A password field is active. SaySo does not press keys there.")
        _change(token, lambda: self._backend.switch_desktop(direction))
        return SENT

    def media(self, action: Action, token: CancelToken) -> ActionResult:
        key = action.args.get("key", "")
        if key not in MEDIA_KEYS:
            return ActionResult("blocked", "SaySo does not know that media key.")
        if not self._backend.can_control():
            return NEEDS_ACCESSIBILITY
        _change(token, lambda: self._backend.media_key(key))
        return SENT

    def paste_earlier(self, action: Action, token: CancelToken) -> ActionResult:
        """Put an earlier copy back on the clipboard and paste it, with the rules for Paste."""
        config = self._config()
        if not config.clipboard_history:
            return ActionResult("blocked", "Copy history is switched off in SaySo Settings.")
        if not self._backend.can_control():
            return NEEDS_ACCESSIBILITY
        back = action.args.get("back", "1")
        index = min(MAX_BACK, int(back)) if back.isdecimal() and int(back) > 0 else 1
        intended = action.args.get("bundle_id")
        front = self._backend.front_app()
        if refused := keys_block_reason(front, intended):
            return ActionResult("blocked", refused)
        assert front is not None
        if blocked := self._off_limits(front):
            return blocked
        if refused := key_refusal(front, PASTE.key, PASTE.modifiers, config):
            return ActionResult("blocked", refused)
        field = self._backend.focused_field(front)
        secure = self._backend.secure_input()
        if refused := press_block_reason(front, intended, PASTE.key, PASTE.modifiers, secure, field):
            return ActionResult("blocked", refused)
        clips = self._backend.clipboard_history()
        if len(clips) <= index:
            return ActionResult("failed", "There is no earlier copy to paste.")
        _check(token)
        if not token.begin():
            raise _Cancelled
        self._backend.set_clipboard(clips[index])
        self._clock.sleep(CLIPBOARD_SETTLE_S)
        _check(token)
        self._backend.press(PASTE)
        return SENT

    def site_in(self, action: Action, token: CancelToken) -> ActionResult:
        """A saved website in the browser the owner named."""
        args = action.args
        browser = AppInfo(args["app_name"], args["bundle_id"], args.get("app_path"))
        if browser.bundle_id not in BROWSER_IDS:
            return ActionResult("blocked", f"{browser.name} is not a browser SaySo knows.")
        url = args["url"]
        if refused := url_block_reason(url) or link_refusal(url, self._config()):
            return ActionResult("blocked", refused)
        if blocked := self._off_limits(browser):
            return blocked
        _change(token, lambda: self._backend.open_url_in(url, browser))
        self._bring_front(browser, token)
        return SENT
