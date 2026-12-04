"""Web-based apps show their text boxes only once an accessibility client asks.

Seen on macOS 26.4 on 2026-12-04: Claude went from 15 elements to 422 after
being asked. Nothing real is touched. Run with SAYSO_MAC_TESTS=1.
"""

from typing import Any

import pytest

from sayso.models import AppInfo

pytestmark = pytest.mark.mac
APP = AppInfo("Claude", "com.anthropic.claudefordesktop")
ASKS = {"AXManualAccessibility", "AXEnhancedUserInterface"}


class _Process:
    def processIdentifier(self) -> int:
        return 42


class PretendApp:
    def __init__(self, *, native_focus: str | None = None, looks_needed: int = 2) -> None:
        self.asked: list[str] = []
        self.looks = 0
        self.looks_needed = looks_needed
        self.native_focus = native_focus

    def attribute(self, element: object, name: str) -> object:
        if element == "root":
            if name == "AXFocusedUIElement":
                return self.native_focus
            return "window" if name == "AXFocusedWindow" else None
        if element == "window" and name == "AXChildren":
            if not self.asked:
                return []
            self.looks += 1  # the list takes a moment to appear
            return ["box"] if self.looks >= self.looks_needed else []
        if element in ("box", "native"):
            return {"AXRole": "AXTextArea", "AXFocused": True}.get(name)
        return None


def backend_for(monkeypatch: pytest.MonkeyPatch, app: PretendApp) -> Any:
    from sayso.actions import backend_mac

    monkeypatch.setattr(backend_mac, "_attribute", app.attribute)
    monkeypatch.setattr(backend_mac, "_on_main", lambda read: read())
    monkeypatch.setattr(backend_mac, "_running", lambda _bundle: [_Process()])
    monkeypatch.setattr(backend_mac, "WAKE_POLL_S", 0.001)
    monkeypatch.setattr(backend_mac, "WAKE_LIMIT_S", 0.2)
    monkeypatch.setattr(backend_mac, "WAKE_SETTLE_S", 0.0)
    ax = backend_mac.AS
    monkeypatch.setattr(ax, "AXUIElementCreateApplication", lambda _pid: "root")
    monkeypatch.setattr(ax, "AXUIElementSetMessagingTimeout", lambda *_: 0)
    monkeypatch.setattr(ax, "AXUIElementIsAttributeSettable", lambda *_: (0, True))
    monkeypatch.setattr(
        ax, "AXUIElementSetAttributeValue", lambda _e, name, _v: app.asked.append(name) or 0
    )
    return backend_mac.MacBackend()


def test_a_silent_app_is_asked_and_its_text_box_is_found(monkeypatch: pytest.MonkeyPatch) -> None:
    app = PretendApp()
    field = backend_for(monkeypatch, app).focused_field(APP)
    assert field is not None and field.role == "AXTextArea"
    assert set(app.asked) == ASKS


def test_an_app_that_reports_its_focus_is_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    app = PretendApp(native_focus="native")
    assert backend_for(monkeypatch, app).focused_field(APP) is not None
    assert app.asked == []


def test_an_app_is_asked_only_once(monkeypatch: pytest.MonkeyPatch) -> None:
    app = PretendApp(looks_needed=10_000)
    backend = backend_for(monkeypatch, app)
    assert backend.focused_field(APP) is None
    assert backend.focused_field(APP) is None
    assert len(app.asked) == len(ASKS)


def test_reading_the_screen_asks_too(monkeypatch: pytest.MonkeyPatch) -> None:
    app = PretendApp()
    backend_for(monkeypatch, app).read_screen(APP)
    assert set(app.asked) == ASKS
