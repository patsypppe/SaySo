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
from sayso.ui.overlay_text import Card, card

WIDTH = 600.0
MIN_HEIGHT = 92.0
EDGE_MARGIN = 96.0
PADDING = 20.0
BADGE = 44.0
GAP = 16.0  # between the badge and the text
CAPTION_GAP = 2.0  # between the caption row and the title
BLOCK_GAP = 8.0  # between the title, the detail and the choices
CAPTION_SIZE = 12.0
TITLE_SIZE = 21.0
DETAIL_SIZE = 14.0
CHOICE_SIZE = 16.0
CHOICE_LINE_GAP = 5.0
TITLE_LINES = 3  # two when a detail or choices follow
DETAIL_LINES = 2
MAX_CHOICES = 3
CORNER_RADIUS = 26.0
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
ASKING = ("Choose one", "questionmark", LISTENING_COLOUR)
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
        19.0, AppKit.NSFontWeightSemibold, AppKit.NSImageSymbolScaleMedium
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
        self._colour = LISTENING_COLOUR
        self.panel = self._make_panel()
        self._badge = self._make_badge()
        self._icon = self._make_icon()
        self._caption = _label(CAPTION_SIZE, AppKit.NSFontWeightSemibold, secondary=True, lines=1)
        self._meta = _label(CAPTION_SIZE, AppKit.NSFontWeightMedium, secondary=True, lines=1)
        self._meta.setAlignment_(AppKit.NSTextAlignmentRight)
        self._label = _label(TITLE_SIZE, AppKit.NSFontWeightMedium, lines=TITLE_LINES)
        self._detail = _label(DETAIL_SIZE, AppKit.NSFontWeightRegular, secondary=True, lines=DETAIL_LINES)
        self._choices = _label(CHOICE_SIZE, AppKit.NSFontWeightRegular, lines=MAX_CHOICES)
        glass = self.panel.contentView()
        self._badge.addSubview_(self._icon)
        for view in (self._badge, self._caption, self._meta, self._label, self._detail, self._choices):
            glass.addSubview_(view)

    @property
    def text(self) -> str:
        """The title line: the main words on the card."""
        return str(self._label.stringValue())

    def apply(self, update: UiUpdate) -> None:
        if update.kind == "state":
            self._on_state(update.state, update.text)
        elif update.kind == "listening":
            self._show(LISTENING, Card(update.text or PLACEHOLDER), dim=True)
        elif update.kind == "interim":
            self._request = update.text
            self._show(LISTENING, Card(update.text))
        elif update.kind == "heard":
            self._request = update.text
            self._show(HEARD, Card(update.text))  # a result or notice follows
        else:
            shown = card(update.text)
            look = ASKING if shown.choices else NOTICE if update.kind == "notice" else DONE
            self._show(look, shown)
            self._linger()

    def _on_state(self, state: State, step: str) -> None:
        if state is State.EXECUTING:
            same = step.casefold().strip(" .") == self._request.casefold().strip(" .")
            detail = "" if same else self._request
            self._show(WORKING, Card(f"{step[:1].upper()}{step[1:]}…", detail=detail))
        elif state is State.THINKING:
            self._show(WORKING, Card(self._request or "Working…"))
        elif state is State.ROUTING:
            return
        elif state is State.LISTENING:
            self._show(LISTENING, Card(step or PLACEHOLDER), dim=True)
        elif state is State.FINALIZING:
            if not self._has_text:
                self._show(WORKING, Card("Working…"))
        elif not self._lingering:
            self._hide_later(IDLE_HIDE_S)

    def _linger(self) -> None:
        self._lingering = True
        self._hide_later(self._config.result_linger_s)

    def _show(
        self, look: tuple[str, str, tuple[float, float, float]], shown: Card, *, dim: bool = False
    ) -> None:
        caption, symbol, colour = look
        self._token += 1
        self._lingering = False
        self._has_text = bool(shown.title) and shown.title != PLACEHOLDER and not dim
        self._colour = colour
        self._style(caption, symbol, colour, pulsing=caption == LISTENING[0], dim=dim)
        self._label.setStringValue_(shown.title)
        self._label.setMaximumNumberOfLines_(
            TITLE_LINES if not (shown.detail or shown.choices) else TITLE_LINES - 1
        )
        self._meta.setStringValue_(shown.meta)
        self._detail.setStringValue_(shown.detail)
        self._choices.setAttributedStringValue_(self._choice_list(shown.choices))
        self._layout(shown)
        self._place()
        self.panel.orderFrontRegardless()

    def _choice_list(self, choices: tuple[str, ...]) -> AppKit.NSAttributedString:
        """"1  Claude" per line, the number in the card's colour."""
        listed = AppKit.NSMutableAttributedString.alloc().init()
        style = AppKit.NSMutableParagraphStyle.alloc().init()
        style.setParagraphSpacing_(CHOICE_LINE_GAP)
        style.setLineBreakMode_(AppKit.NSLineBreakByTruncatingTail)
        number_font = AppKit.NSFont.monospacedDigitSystemFontOfSize_weight_(
            CHOICE_SIZE, AppKit.NSFontWeightSemibold
        )
        label_font = AppKit.NSFont.systemFontOfSize_weight_(CHOICE_SIZE, AppKit.NSFontWeightRegular)
        for number, choice in enumerate(choices[:MAX_CHOICES], start=1):
            ending = "\n" if number < min(len(choices), MAX_CHOICES) else ""
            for text, font, colour in (
                (f"{number}   ", number_font, _colour(self._colour)),
                (f"{choice}{ending}", label_font, AppKit.NSColor.labelColor()),
            ):
                part = AppKit.NSAttributedString.alloc().initWithString_attributes_(
                    text,
                    {
                        AppKit.NSFontAttributeName: font,
                        AppKit.NSForegroundColorAttributeName: colour,
                        AppKit.NSParagraphStyleAttributeName: style,
                    },
                )
                listed.appendAttributedString_(part)
        return listed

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

    def _layout(self, shown: Card) -> None:
        """Stack the caption row, the title, the detail and the choices; size the card to them."""
        text_x = PADDING + BADGE + GAP
        text_w = WIDTH - text_x - PADDING
        caption_h = math.ceil(self._caption.font().boundingRectForFont().size.height)
        blocks = [(self._label, _height(self._label, text_w), CAPTION_GAP)]
        for view, present in ((self._choices, shown.choices), (self._detail, shown.detail)):
            view.setHidden_(not present)
            if present:
                blocks.append((view, _height(view, text_w), BLOCK_GAP))
        content_h = caption_h + sum(height + gap for _, height, gap in blocks)
        self._height = max(MIN_HEIGHT, content_h + 2 * PADDING)
        self.panel.setContentSize_(Foundation.NSMakeSize(WIDTH, self._height))
        top = (self._height + content_h) / 2
        meta_w = 140.0 if shown.meta else 0.0
        self._caption.setFrame_(Foundation.NSMakeRect(text_x, top - caption_h, text_w - meta_w, caption_h))
        self._meta.setFrame_(Foundation.NSMakeRect(WIDTH - PADDING - meta_w, top - caption_h, meta_w, caption_h))
        y = top - caption_h
        for view, height, gap in blocks:
            y -= gap + height
            view.setFrame_(Foundation.NSMakeRect(text_x, y, text_w, height))
        # The badge sits beside the caption and title, not the middle of a long list.
        head_h = caption_h + CAPTION_GAP + blocks[0][1]
        badge_y = top - head_h / 2 - BADGE / 2 if len(blocks) > 1 else (self._height - BADGE) / 2
        self._badge.setFrame_(Foundation.NSMakeRect(PADDING, badge_y, BADGE, BADGE))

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


def _label(size: float, weight: float, *, secondary: bool = False, lines: int) -> AppKit.NSTextField:
    label = AppKit.NSTextField.wrappingLabelWithString_("")
    label.setFont_(AppKit.NSFont.systemFontOfSize_weight_(size, weight))
    label.setTextColor_(AppKit.NSColor.secondaryLabelColor() if secondary else AppKit.NSColor.labelColor())
    label.setAlignment_(AppKit.NSTextAlignmentLeft)
    label.setMaximumNumberOfLines_(lines)
    label.setLineBreakMode_(AppKit.NSLineBreakByWordWrapping)
    label.cell().setTruncatesLastVisibleLine_(True)  # "…" after the last line, not a cut
    return label


def _height(label: AppKit.NSTextField, width: float) -> float:
    """The wrapped height, at least one line and at most the label's line limit."""
    font = label.font()
    line = math.ceil(AppKit.NSLayoutManager.alloc().init().defaultLineHeightForFont_(font))
    wrapped = label.cell().cellSizeForBounds_(Foundation.NSMakeRect(0, 0, width, 10_000))
    limit = label.maximumNumberOfLines() or 1
    return float(min(max(wrapped.height, line), (line + CHOICE_LINE_GAP) * limit))
