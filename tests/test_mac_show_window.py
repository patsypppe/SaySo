"""Putting an app's window on screen, against a pretend app. Nothing real is touched.

Run with SAYSO_MAC_TESTS=1.
"""

from typing import Any

import pytest

from sayso.models import AppInfo

pytestmark = pytest.mark.mac
APP = AppInfo("Notes", "com.apple.Notes")


class _Process:
    def __init__(self, done: list[object]) -> None:
        self.done = done

    def processIdentifier(self) -> int:
        return 42

    def unhide(self) -> None:
        self.done.append("unhide")

    def activateWithOptions_(self, _options: int) -> None:
        self.done.append("activate")


def shown(
    monkeypatch: pytest.MonkeyPatch, root: dict[str, Any], *, minimized: bool
) -> list[object]:
    from sayso.actions import backend_mac

    done: list[object] = []

    def attribute(element: object, name: str) -> object:
        if element == "root":
            return root.get(name)
        return minimized if name == "AXMinimized" else None

    monkeypatch.setattr(backend_mac, "_attribute", attribute)
    monkeypatch.setattr(backend_mac, "_on_main", lambda read: read())
    monkeypatch.setattr(backend_mac, "_running", lambda _bundle: [_Process(done)])
    ax = backend_mac.AS
    monkeypatch.setattr(ax, "AXUIElementCreateApplication", lambda _pid: "root")
    monkeypatch.setattr(ax, "AXUIElementSetMessagingTimeout", lambda *_: 0)
    monkeypatch.setattr(
        ax, "AXUIElementSetAttributeValue", lambda e, name, v: done.append((e, name, v)) or 0
    )
    monkeypatch.setattr(
        ax, "AXUIElementPerformAction", lambda e, name: done.append((e, name)) or 0
    )
    backend_mac.MacBackend().show_window(APP)
    return done


def test_the_window_is_raised_above_the_others(monkeypatch: pytest.MonkeyPatch) -> None:
    done = shown(monkeypatch, {"AXFocusedWindow": "window"}, minimized=False)
    assert done == [
        "unhide",
        "activate",
        ("root", "AXFrontmost", True),
        ("window", "AXRaise"),
    ]


def test_a_minimized_window_is_brought_back(monkeypatch: pytest.MonkeyPatch) -> None:
    done = shown(monkeypatch, {"AXWindows": ["window"]}, minimized=True)
    assert ("window", "AXMinimized", False) in done and done[-1] == ("window", "AXRaise")


def test_an_app_with_no_window_is_only_brought_forward(monkeypatch: pytest.MonkeyPatch) -> None:
    done = shown(monkeypatch, {}, minimized=False)
    assert done == ["unhide", "activate", ("root", "AXFrontmost", True)]
