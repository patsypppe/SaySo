"""A small panel in the corner that keeps today's token count on screen (macOS only).

It never fades, never takes the mouse or keyboard, and joins every Space and full-screen
app. It is separate from the listening panel. Call these on the main thread.
"""

import AppKit
import Foundation
import Quartz  # noqa: F401 - registers the CGColor type, so CGColor() is not a bare pointer

WIDTH = 124.0
HEIGHT = 30.0
MARGIN = 10.0
FONT_SIZE = 13.0
CORNER_RADIUS = 15.0
EDGE_ALPHA = 0.35  # a grey hairline that shows on light and dark glass


class _ChipPanel(AppKit.NSPanel):  # type: ignore[misc]
    def canBecomeKeyWindow(self) -> bool:
        return False

    def canBecomeMainWindow(self) -> bool:
        return False


class TokenChip:
    def __init__(self) -> None:
        AppKit.NSApplication.sharedApplication()
        self.panel = self._make_panel()
        self._label = self._make_label()
        self.panel.contentView().addSubview_(self._label)

    @property
    def text(self) -> str:
        return str(self._label.stringValue())

    def show(self, text: str) -> None:
        self._label.setStringValue_(text)
        self._place()
        self.panel.orderFrontRegardless()

    def hide(self) -> None:
        self.panel.orderOut_(None)

    def _place(self) -> None:
        screen = AppKit.NSScreen.mainScreen()
        if screen is None:
            return
        area = screen.visibleFrame()
        x = area.origin.x + area.size.width - WIDTH - MARGIN
        y = area.origin.y + MARGIN
        self.panel.setFrameOrigin_(Foundation.NSMakePoint(x, y))

    @staticmethod
    def _make_panel() -> AppKit.NSPanel:
        style = AppKit.NSWindowStyleMaskBorderless | AppKit.NSWindowStyleMaskNonactivatingPanel
        panel = _ChipPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            Foundation.NSMakeRect(0, 0, WIDTH, HEIGHT), style, AppKit.NSBackingStoreBuffered, False
        )
        panel.setLevel_(AppKit.NSStatusWindowLevel)
        panel.setOpaque_(False)
        panel.setBackgroundColor_(AppKit.NSColor.clearColor())
        panel.setHasShadow_(False)
        panel.setIgnoresMouseEvents_(True)
        panel.setHidesOnDeactivate_(False)
        panel.setCollectionBehavior_(
            AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
            | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary
            | AppKit.NSWindowCollectionBehaviorStationary
        )
        glass = AppKit.NSVisualEffectView.alloc().initWithFrame_(
            Foundation.NSMakeRect(0, 0, WIDTH, HEIGHT)
        )
        glass.setMaterial_(AppKit.NSVisualEffectMaterialPopover)
        glass.setBlendingMode_(AppKit.NSVisualEffectBlendingModeBehindWindow)
        glass.setState_(AppKit.NSVisualEffectStateActive)
        glass.setWantsLayer_(True)
        layer = glass.layer()
        layer.setCornerRadius_(CORNER_RADIUS)
        layer.setCornerCurve_("continuous")
        layer.setMasksToBounds_(True)
        layer.setBorderWidth_(1.0)
        border = AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(0.5, 0.5, 0.5, EDGE_ALPHA)
        layer.setBorderColor_(border.CGColor())
        panel.setContentView_(glass)
        return panel

    @staticmethod
    def _make_label() -> AppKit.NSTextField:
        label = AppKit.NSTextField.labelWithString_("")
        label.setFrame_(Foundation.NSMakeRect(0, (HEIGHT - 17) / 2, WIDTH, 17))
        label.setFont_(AppKit.NSFont.monospacedDigitSystemFontOfSize_weight_(
            FONT_SIZE, AppKit.NSFontWeightMedium
        ))
        label.setTextColor_(AppKit.NSColor.labelColor())
        label.setAlignment_(AppKit.NSTextAlignmentCenter)
        return label
