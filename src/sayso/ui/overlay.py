"""A small frosted-glass panel with the live transcript and the result (macOS only).

It never takes keyboard focus and never changes the front app. Call apply()
on the main thread.
"""

import AppKit
import Foundation
from PyObjCTools import AppHelper

from sayso.controller import State, UiUpdate
from sayso.storage.config import Config

WIDTH = 480.0
HEIGHT = 96.0
EDGE_MARGIN = 96.0
PADDING = 18.0
SIDE = 40.0  # room for the status dot
FONT_SIZE = 19.0
CORNER_RADIUS = 22.0
DOT = 12.0
EDGE_ALPHA = 0.16
# Mint while listening or done; amber while working or when something did not work.
MINT = (0.43, 0.91, 0.85)
AMBER = (1.0, 0.77, 0.42)
IDLE_HIDE_S = 0.3
MESSAGE_KINDS = frozenset({"heard", "notice"})


def _under(result: str, status: str) -> str:
    """The last result stays above the status while SaySo listens again."""
    return f"{result}\n{status}" if result else status


class _Panel(AppKit.NSPanel):  # type: ignore[misc]
    def canBecomeKeyWindow(self) -> bool:
        return False

    def canBecomeMainWindow(self) -> bool:
        return False


def _colour(rgb: tuple[float, float, float], alpha: float = 1.0) -> AppKit.NSColor:
    return AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(*rgb, alpha)


class Overlay:
    def __init__(self, config: Config | None = None) -> None:
        AppKit.NSApplication.sharedApplication()
        self._config = config or Config()
        self._token = 0
        self._lingering = False
        self._has_text = False
        self.panel = self._make_panel()
        self._label = self._make_label()
        self._dot = self._make_dot()
        self.panel.contentView().addSubview_(self._label)
        self.panel.contentView().addSubview_(self._dot)

    @property
    def text(self) -> str:
        return str(self._label.stringValue())

    def apply(self, update: UiUpdate) -> None:
        working = update.state not in (State.IDLE, State.LISTENING)
        amber = update.kind == "notice" or working
        self._dot.layer().setBackgroundColor_(_colour(AMBER if amber else MINT).CGColor())
        if update.kind == "state":
            self._on_state(update.state, update.text)
        elif update.kind == "listening":
            self._show(_under(update.text, "Listening…"))
        elif update.kind == "interim":
            self._show(update.text)
        elif update.kind == "heard":
            self._show(f"Heard: {update.text}")  # a result or notice follows
        else:
            self._show(update.text)
            self._linger()

    def _on_state(self, state: State, step: str) -> None:
        if state is State.EXECUTING:
            self._show(f"{step[:1].upper()}{step[1:]}…")
        elif state is State.THINKING:
            self._show("Thinking…")
        elif state is State.ROUTING:
            return
        elif state is State.LISTENING:
            self._show(_under(step, "Starting…"))
        elif state is State.FINALIZING:
            if not self._has_text:
                self._show("Working…")
        elif not self._lingering:
            self._hide_later(IDLE_HIDE_S)

    def _linger(self) -> None:
        self._lingering = True
        self._hide_later(self._config.result_linger_s)

    def _show(self, text: str) -> None:
        self._token += 1
        self._lingering = False
        self._has_text = bool(text) and not text.endswith(("Starting…", "Listening…"))
        self._label.setStringValue_(text)
        self._place()
        self.panel.orderFrontRegardless()

    def _hide_later(self, delay: float) -> None:
        self._token += 1
        AppHelper.callLater(delay, self._hide_if_current, self._token)

    def _hide_if_current(self, token: int) -> None:
        if token == self._token:
            self.panel.orderOut_(None)
            self._lingering = False
            self._has_text = False

    def _place(self) -> None:
        screen = AppKit.NSScreen.mainScreen()
        if screen is None:
            return
        area = screen.visibleFrame()
        x = area.origin.x + (area.size.width - WIDTH) / 2
        if self._config.overlay_position == "top":
            y = area.origin.y + area.size.height - HEIGHT - EDGE_MARGIN / 4
        else:
            y = area.origin.y + EDGE_MARGIN
        self.panel.setFrameOrigin_(Foundation.NSMakePoint(x, y))

    def _make_panel(self) -> AppKit.NSPanel:
        style = AppKit.NSWindowStyleMaskBorderless | AppKit.NSWindowStyleMaskNonactivatingPanel
        panel = _Panel.alloc().initWithContentRect_styleMask_backing_defer_(
            Foundation.NSMakeRect(0, 0, WIDTH, HEIGHT), style, AppKit.NSBackingStoreBuffered, False
        )
        panel.setLevel_(AppKit.NSStatusWindowLevel)
        panel.setOpaque_(False)
        panel.setBackgroundColor_(AppKit.NSColor.clearColor())
        panel.setHasShadow_(True)
        panel.setIgnoresMouseEvents_(True)
        panel.setHidesOnDeactivate_(False)
        panel.setCollectionBehavior_(
            AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
            | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary
            | AppKit.NSWindowCollectionBehaviorStationary
        )
        panel.setAppearance_(
            AppKit.NSAppearance.appearanceNamed_(AppKit.NSAppearanceNameVibrantDark)
        )
        glass = AppKit.NSVisualEffectView.alloc().initWithFrame_(
            Foundation.NSMakeRect(0, 0, WIDTH, HEIGHT)
        )
        glass.setMaterial_(AppKit.NSVisualEffectMaterialHUDWindow)
        glass.setBlendingMode_(AppKit.NSVisualEffectBlendingModeBehindWindow)
        glass.setState_(AppKit.NSVisualEffectStateActive)  # frosted though never focused
        glass.setWantsLayer_(True)
        layer = glass.layer()
        layer.setCornerRadius_(CORNER_RADIUS)
        layer.setMasksToBounds_(True)
        layer.setBorderWidth_(1.0)
        layer.setBorderColor_(_colour((1.0, 1.0, 1.0), EDGE_ALPHA).CGColor())
        panel.setContentView_(glass)
        return panel

    def _make_dot(self) -> AppKit.NSView:
        frame = Foundation.NSMakeRect(PADDING, (HEIGHT - DOT) / 2, DOT, DOT)
        dot = AppKit.NSView.alloc().initWithFrame_(frame)
        dot.setWantsLayer_(True)
        dot.layer().setCornerRadius_(DOT / 2)
        dot.layer().setBackgroundColor_(_colour(MINT).CGColor())
        return dot

    def _make_label(self) -> AppKit.NSTextField:
        label = AppKit.NSTextField.wrappingLabelWithString_("")
        label.setFrame_(
            Foundation.NSMakeRect(SIDE, PADDING, WIDTH - 2 * SIDE, HEIGHT - 2 * PADDING)
        )
        label.setFont_(AppKit.NSFont.systemFontOfSize_(FONT_SIZE))
        label.setTextColor_(AppKit.NSColor.whiteColor())
        label.setAlignment_(AppKit.NSTextAlignmentCenter)
        return label
