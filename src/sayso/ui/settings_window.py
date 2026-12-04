"""The glass settings window (macOS only). Main thread only.

A web page drawn over the system's frosted-glass material. It loads nothing from
anywhere: the page is built in, and every other navigation is refused.
"""

from typing import Any

import AppKit
import Foundation
import WebKit

from sayso.ui.settings_model import SettingsService
from sayso.ui.settings_page import page_html, render_call

WIDTH, HEIGHT = 880.0, 640.0
MIN_WIDTH, MIN_HEIGHT = 760.0, 520.0
CHANNEL = "sayso"
BLANK = "about:blank"
CANCEL, ALLOW = 0, 1


class _Bridge(AppKit.NSObject):  # type: ignore[misc]
    owner: Any = None

    def userContentController_didReceiveScriptMessage_(self, _controller: Any, message: Any) -> None:
        self.owner.receive(str(message.body()))

    def webView_didFinishNavigation_(self, _view: Any, _navigation: Any) -> None:
        self.owner.show_state(self.owner.service.state())

    def webView_decidePolicyForNavigationAction_decisionHandler_(
        self, _view: Any, action: Any, handler: Any
    ) -> None:
        url = action.request().URL()
        handler(ALLOW if url is None or str(url.absoluteString()) == BLANK else CANCEL)

    def windowDidBecomeKey_(self, _notification: Any) -> None:
        # Permissions may have changed in System Settings meanwhile.
        self.owner.show_state(self.owner.service.state())


def _add_edit_menu() -> None:
    """A menu bar app has no menus, so copy and paste would not work without these."""
    app = AppKit.NSApplication.sharedApplication()
    if app.mainMenu() is not None and app.mainMenu().itemWithTitle_("Edit") is not None:
        return
    bar = app.mainMenu() or AppKit.NSMenu.alloc().init()
    item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Edit", None, "")
    menu = AppKit.NSMenu.alloc().initWithTitle_("Edit")
    for title, action, key in (
        ("Undo", "undo:", "z"),
        ("Cut", "cut:", "x"),
        ("Copy", "copy:", "c"),
        ("Paste", "paste:", "v"),
        ("Select All", "selectAll:", "a"),
        ("Close Window", "performClose:", "w"),
    ):
        menu.addItemWithTitle_action_keyEquivalent_(title, action, key)
    item.setSubmenu_(menu)
    bar.addItem_(item)
    app.setMainMenu_(bar)


def pick_folder() -> str | None:
    panel = AppKit.NSOpenPanel.openPanel()
    panel.setCanChooseDirectories_(True)
    panel.setCanChooseFiles_(False)
    panel.setAllowsMultipleSelection_(False)
    panel.setPrompt_("Add folder")
    if panel.runModal() != AppKit.NSModalResponseOK:
        return None
    return str(panel.URL().path())


class SettingsWindow:
    def __init__(self, service: SettingsService) -> None:
        self.service = service
        self._window: Any = None
        self._web: Any = None
        self._bridge: Any = None

    def show(self) -> None:
        if self._window is None:
            self._build()
        else:
            self.show_state(self.service.state())
        AppKit.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        self._window.makeKeyAndOrderFront_(None)

    def receive(self, raw: str) -> None:
        self.show_state(self.service.handle(raw))

    def show_state(self, state: dict[str, Any]) -> None:
        if self._web is not None:
            self._web.evaluateJavaScript_completionHandler_(render_call(state), None)

    def _build(self) -> None:
        _add_edit_menu()
        style = (
            AppKit.NSWindowStyleMaskTitled
            | AppKit.NSWindowStyleMaskClosable
            | AppKit.NSWindowStyleMaskMiniaturizable
            | AppKit.NSWindowStyleMaskResizable
            | AppKit.NSWindowStyleMaskFullSizeContentView
        )
        window = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            Foundation.NSMakeRect(0, 0, WIDTH, HEIGHT), style, AppKit.NSBackingStoreBuffered, False
        )
        window.setTitle_("SaySo Settings")
        window.setTitleVisibility_(AppKit.NSWindowTitleHidden)
        window.setTitlebarAppearsTransparent_(True)
        window.setReleasedWhenClosed_(False)
        window.setMinSize_(Foundation.NSMakeSize(MIN_WIDTH, MIN_HEIGHT))
        window.setAppearance_(
            AppKit.NSAppearance.appearanceNamed_(AppKit.NSAppearanceNameVibrantDark)
        )
        window.setOpaque_(False)
        window.setBackgroundColor_(AppKit.NSColor.clearColor())

        glass = AppKit.NSVisualEffectView.alloc().initWithFrame_(window.contentView().bounds())
        glass.setMaterial_(AppKit.NSVisualEffectMaterialHUDWindow)
        glass.setBlendingMode_(AppKit.NSVisualEffectBlendingModeBehindWindow)
        glass.setState_(AppKit.NSVisualEffectStateActive)
        window.setContentView_(glass)

        self._bridge = _Bridge.alloc().init()
        self._bridge.owner = self
        configuration = WebKit.WKWebViewConfiguration.alloc().init()
        configuration.userContentController().addScriptMessageHandler_name_(self._bridge, CHANNEL)
        # Below the title bar, so the window can still be dragged by it.
        web = WebKit.WKWebView.alloc().initWithFrame_configuration_(
            window.contentLayoutRect(), configuration
        )
        web.setAutoresizingMask_(AppKit.NSViewWidthSizable | AppKit.NSViewHeightSizable)
        web.setValue_forKey_(False, "drawsBackground")
        web.setNavigationDelegate_(self._bridge)
        glass.addSubview_(web)
        web.loadHTMLString_baseURL_(page_html(), None)

        window.setDelegate_(self._bridge)
        window.center()
        self._window, self._web = window, web

