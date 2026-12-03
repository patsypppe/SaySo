"""A small panel with the live transcript and the result (macOS only).

It never takes keyboard focus and never changes the front app. Call apply()
on the main thread.
"""

import AppKit
import Foundation
from PyObjCTools import AppHelper

from sayso.controller import State, UiUpdate

WIDTH = 460.0
HEIGHT = 96.0
BOTTOM_MARGIN = 96.0
PADDING = 18.0
FONT_SIZE = 20.0
CORNER_RADIUS = 14.0
BACKGROUND_WHITE = 0.08
BACKGROUND_ALPHA = 0.88
RESULT_LINGER_S = 3.0
IDLE_HIDE_S = 0.3
MESSAGE_KINDS = frozenset({"heard", "notice"})


class _Panel(AppKit.NSPanel):  # type: ignore[misc]
    def canBecomeKeyWindow(self) -> bool:
        return False

    def canBecomeMainWindow(self) -> bool:
        return False


class Overlay:
    def __init__(self) -> None:
        AppKit.NSApplication.sharedApplication()
        self._token = 0
        self._lingering = False
        self._has_text = False
        self.panel = self._make_panel()
        self._label = self._make_label()
        self.panel.contentView().addSubview_(self._label)

    @property
    def text(self) -> str:
        return str(self._label.stringValue())

    def apply(self, update: UiUpdate) -> None:
        if update.kind == "state":
            self._on_state(update.state, update.text)
        elif update.kind == "listening":
            self._show("Listening…")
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
            self._show("Starting…")
        elif state is State.FINALIZING:
            if not self._has_text:
                self._show("Working…")
        elif not self._lingering:
            self._hide_later(IDLE_HIDE_S)

    def _linger(self) -> None:
        self._lingering = True
        self._hide_later(RESULT_LINGER_S)

    def _show(self, text: str) -> None:
        self._token += 1
        self._lingering = False
        self._has_text = bool(text) and text not in ("Starting…", "Listening…")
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
        self.panel.setFrameOrigin_(Foundation.NSMakePoint(x, area.origin.y + BOTTOM_MARGIN))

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
        content = panel.contentView()
        content.setWantsLayer_(True)
        layer = content.layer()
        layer.setCornerRadius_(CORNER_RADIUS)
        background = AppKit.NSColor.colorWithCalibratedWhite_alpha_(
            BACKGROUND_WHITE, BACKGROUND_ALPHA
        )
        layer.setBackgroundColor_(background.CGColor())
        return panel

    def _make_label(self) -> AppKit.NSTextField:
        label = AppKit.NSTextField.wrappingLabelWithString_("")
        label.setFrame_(
            Foundation.NSMakeRect(PADDING, PADDING, WIDTH - 2 * PADDING, HEIGHT - 2 * PADDING)
        )
        label.setFont_(AppKit.NSFont.systemFontOfSize_(FONT_SIZE))
        label.setTextColor_(AppKit.NSColor.whiteColor())
        label.setAlignment_(AppKit.NSTextAlignmentCenter)
        return label
