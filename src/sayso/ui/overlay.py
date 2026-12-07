"""The floating panel: what SaySo is doing, what it heard and the result (macOS only).

A frosted-glass card in the system's own materials and colours, so it follows light and dark
mode. It never takes keyboard focus or the mouse and never changes the front app. Call apply()
on the main thread.
"""

import math

import AppKit
import Foundation
import Quartz  # noqa: F401 - registers the CGColor type, so CGColor() is not a bare pointer
from PyObjCTools import AppHelper

from sayso.controller import State, UiUpdate
from sayso.storage.config import Config

WIDTH = 640.0
MIN_HEIGHT = 104.0
EDGE_MARGIN = 96.0
PADDING = 22.0
BADGE = 48.0
GAP = 16.0  # between the badge and the text
LINE_GAP = 3.0  # between the caption and the words
CAPTION_SIZE = 12.5
TEXT_SIZE = 24.0
MAX_LINES = 3
CORNER_RADIUS = 28.0
EDGE_RGB = (0.5, 0.5, 0.5)  # a hairline that shows on light and dark glass
EDGE_ALPHA = 0.35
BADGE_ALPHA = 0.20
PULSE_S = 0.9
IDLE_HIDE_S = 0.3

LISTENING_COLOUR = (0.30, 0.82, 0.76)  # teal
WORKING_COLOUR = (1.0, 0.62, 0.24)  # amber
DONE_COLOUR = (0.30, 0.80, 0.45)  # green
NOTICE_COLOUR = (1.0, 0.62, 0.24)

# State -> (caption, system symbol, colour).
LISTENING = ("Listening", "mic.fill", LISTENING_COLOUR)
HEARD = ("Heard", "waveform", LISTENING_COLOUR)
WORKING = ("Working", "ellipsis", WORKING_COLOUR)
DONE = ("Done", "checkmark", DONE_COLOUR)
NOTICE = ("SaySo", "exclamationmark", NOTICE_COLOUR)
PLACEHOLDER = "Say a command"


class _Panel(AppKit.NSPanel):  # type: ignore[misc]
    def canBecomeKeyWindow(self) -> bool:
        return False

    def canBecomeMainWindow(self) -> bool:
        return False


def _colour(rgb: tuple[float, float, float], alpha: float = 1.0) -> AppKit.NSColor:
    return AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(*rgb, alpha)


def _symbol(name: str) -> AppKit.NSImage | None:
    image = AppKit.NSImage.imageWithSystemSymbolName_accessibilityDescription_(name, None)
    if image is None:
        return None
    sizing = AppKit.NSImageSymbolConfiguration.configurationWithPointSize_weight_scale_(
        21.0, AppKit.NSFontWeightSemibold, AppKit.NSImageSymbolScaleMedium
    )
    return image.imageWithSymbolConfiguration_(sizing)


def _reduce_motion() -> bool:
    return bool(AppKit.NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceMotion())


class Overlay:
    def __init__(self, config: Config | None = None) -> None:
        AppKit.NSApplication.sharedApplication()
        self._config = config or Config()
        self._token = 0
        self._lingering = False
        self._has_text = False
        self._request = ""  # the words being worked on, kept in view while the assistant works
        self._height = MIN_HEIGHT
        self.panel = self._make_panel()
        self._badge = self._make_badge()
        self._icon = self._make_icon()
        self._caption = self._make_caption()
        self._label = self._make_label()
        glass = self.panel.contentView()
        self._badge.addSubview_(self._icon)
        for view in (self._badge, self._caption, self._label):
            glass.addSubview_(view)

    @property
    def text(self) -> str:
        return str(self._label.stringValue())

    def apply(self, update: UiUpdate) -> None:
        if update.kind == "state":
            self._on_state(update.state, update.text)
        elif update.kind == "listening":
            self._show(LISTENING, update.text or PLACEHOLDER, dim=True)
        elif update.kind == "interim":
            self._request = update.text
            self._show(LISTENING, update.text)
        elif update.kind == "heard":
            self._request = update.text
            self._show(HEARD, update.text)  # a result or notice follows
        elif update.kind == "notice":
            self._show(NOTICE, update.text)
            self._linger()
        else:
            self._show(DONE, update.text)
            self._linger()

    def _on_state(self, state: State, step: str) -> None:
        if state is State.EXECUTING:
            self._show(WORKING, f"{step[:1].upper()}{step[1:]}…")
        elif state is State.THINKING:
            self._show(WORKING, self._request or "Working…")
        elif state is State.ROUTING:
            return
        elif state is State.LISTENING:
            self._show(LISTENING, step or PLACEHOLDER, dim=True)
        elif state is State.FINALIZING:
            if not self._has_text:
                self._show(WORKING, "Working…")
        elif not self._lingering:
            self._hide_later(IDLE_HIDE_S)

    def _linger(self) -> None:
        self._lingering = True
        self._hide_later(self._config.result_linger_s)

    def _show(
        self, look: tuple[str, str, tuple[float, float, float]], text: str, *, dim: bool = False
    ) -> None:
        caption, symbol, colour = look
        self._token += 1
        self._lingering = False
        self._has_text = bool(text) and text != PLACEHOLDER and not dim
        self._style(caption, symbol, colour, pulsing=caption == LISTENING[0], dim=dim)
        self._label.setStringValue_(text)
        self._layout()
        self._place()
        self.panel.orderFrontRegardless()

    def _style(
        self, caption: str, symbol: str, colour: tuple[float, float, float], *,
        pulsing: bool, dim: bool,
    ) -> None:
        self._caption.setStringValue_(caption)
        self._icon.setImage_(_symbol(symbol))
        self._icon.setContentTintColor_(_colour(colour))
        self._badge.layer().setBackgroundColor_(_colour(colour, BADGE_ALPHA).CGColor())
        self._label.setTextColor_(
            AppKit.NSColor.secondaryLabelColor() if dim else AppKit.NSColor.labelColor()
        )
        self._badge.layer().removeAnimationForKey_("pulse")
        if pulsing and not _reduce_motion():
            pulse = Quartz.CABasicAnimation.animationWithKeyPath_("opacity")
            pulse.setFromValue_(1.0)
            pulse.setToValue_(0.45)
            pulse.setDuration_(PULSE_S)
            pulse.setAutoreverses_(True)
            pulse.setRepeatCount_(1e9)
            self._badge.layer().addAnimation_forKey_(pulse, "pulse")

    def _hide_later(self, delay: float) -> None:
        self._token += 1
        AppHelper.callLater(delay, self._hide_if_current, self._token)

    def _hide_if_current(self, token: int) -> None:
        if token == self._token:
            self._badge.layer().removeAnimationForKey_("pulse")
            self.panel.orderOut_(None)
            self._lingering = False
            self._has_text = False
            self._request = ""

    def _text_height(self, width: float) -> float:
        font = self._label.font()
        line = math.ceil(AppKit.NSLayoutManager.alloc().init().defaultLineHeightForFont_(font))
        wrapped = self._label.cell().cellSizeForBounds_(
            Foundation.NSMakeRect(0, 0, width, 10_000)
        )
        return float(min(max(wrapped.height, line), line * MAX_LINES))

    def _layout(self) -> None:
        """Size the card to its words, then place the badge and the two lines of text."""
        text_x = PADDING + BADGE + GAP
        text_w = WIDTH - text_x - PADDING
        caption_h = math.ceil(self._caption.font().boundingRectForFont().size.height)
        text_h = self._text_height(text_w)
        content_h = caption_h + LINE_GAP + text_h
        self._height = max(MIN_HEIGHT, content_h + 2 * PADDING)
        self.panel.setContentSize_(Foundation.NSMakeSize(WIDTH, self._height))
        top = (self._height + content_h) / 2
        self._badge.setFrame_(
            Foundation.NSMakeRect(PADDING, (self._height - BADGE) / 2, BADGE, BADGE)
        )
        self._caption.setFrame_(Foundation.NSMakeRect(text_x, top - caption_h, text_w, caption_h))
        self._label.setFrame_(
            Foundation.NSMakeRect(text_x, top - caption_h - LINE_GAP - text_h, text_w, text_h)
        )

    def _place(self) -> None:
        screen = AppKit.NSScreen.mainScreen()
        if screen is None:
            return
        area = screen.visibleFrame()
        x = area.origin.x + (area.size.width - WIDTH) / 2
        if self._config.overlay_position == "top":
            y = area.origin.y + area.size.height - self._height - EDGE_MARGIN / 4
        else:
            y = area.origin.y + EDGE_MARGIN
        self.panel.setFrameOrigin_(Foundation.NSMakePoint(x, y))

    def _make_panel(self) -> AppKit.NSPanel:
        style = AppKit.NSWindowStyleMaskBorderless | AppKit.NSWindowStyleMaskNonactivatingPanel
        panel = _Panel.alloc().initWithContentRect_styleMask_backing_defer_(
            Foundation.NSMakeRect(0, 0, WIDTH, MIN_HEIGHT), style, AppKit.NSBackingStoreBuffered,
            False,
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
        glass = AppKit.NSVisualEffectView.alloc().initWithFrame_(
            Foundation.NSMakeRect(0, 0, WIDTH, MIN_HEIGHT)
        )
        glass.setMaterial_(AppKit.NSVisualEffectMaterialPopover)
        glass.setBlendingMode_(AppKit.NSVisualEffectBlendingModeBehindWindow)
        glass.setState_(AppKit.NSVisualEffectStateActive)  # frosted though never focused
        glass.setWantsLayer_(True)
        layer = glass.layer()
        layer.setCornerRadius_(CORNER_RADIUS)
        layer.setCornerCurve_("continuous")  # the squircle the system's own cards use
        layer.setMasksToBounds_(True)
        layer.setBorderWidth_(0.75)
        layer.setBorderColor_(_colour(EDGE_RGB, EDGE_ALPHA).CGColor())
        panel.setContentView_(glass)
        return panel

    @staticmethod
    def _make_badge() -> AppKit.NSView:
        badge = AppKit.NSView.alloc().initWithFrame_(Foundation.NSMakeRect(0, 0, BADGE, BADGE))
        badge.setWantsLayer_(True)
        badge.layer().setCornerRadius_(BADGE / 2)
        return badge

    @staticmethod
    def _make_icon() -> AppKit.NSImageView:
        icon = AppKit.NSImageView.alloc().initWithFrame_(Foundation.NSMakeRect(0, 0, BADGE, BADGE))
        icon.setImageScaling_(AppKit.NSImageScaleNone)
        icon.setImageAlignment_(AppKit.NSImageAlignCenter)
        return icon

    @staticmethod
    def _make_caption() -> AppKit.NSTextField:
        caption = AppKit.NSTextField.labelWithString_("")
        caption.setFont_(AppKit.NSFont.systemFontOfSize_weight_(CAPTION_SIZE, AppKit.NSFontWeightSemibold))
        caption.setTextColor_(AppKit.NSColor.secondaryLabelColor())
        return caption

    @staticmethod
    def _make_label() -> AppKit.NSTextField:
        label = AppKit.NSTextField.wrappingLabelWithString_("")
        label.setFont_(AppKit.NSFont.systemFontOfSize_weight_(TEXT_SIZE, AppKit.NSFontWeightRegular))
        label.setTextColor_(AppKit.NSColor.labelColor())
        label.setAlignment_(AppKit.NSTextAlignmentLeft)
        label.setMaximumNumberOfLines_(MAX_LINES)
        label.setLineBreakMode_(AppKit.NSLineBreakByWordWrapping)
        label.cell().setTruncatesLastVisibleLine_(True)  # "…" after the last line, not a cut
        return label
