"""Reads the real window list and Dock. Nothing is moved, opened or pressed."""

import os

import pytest

pytestmark = [
    pytest.mark.mac,
    pytest.mark.skipif(
        os.environ.get("SAYSO_MAC_TESTS") != "1", reason="set SAYSO_MAC_TESTS=1 on a Mac"
    ),
]


def test_window_sizes_and_owners_can_be_read() -> None:
    from sayso.actions import backend_mac

    for window in backend_mac._screen_windows():
        assert window.pid > 0 and min(window.width, window.height) >= backend_mac.MIN_WINDOW_SIDE


def test_finders_dock_icon_is_found() -> None:
    from sayso.actions import backend_mac

    if not backend_mac.AS.AXIsProcessTrusted():
        pytest.skip("needs Accessibility")
    assert backend_mac._dock_item("/System/Library/CoreServices/Finder.app") is not None
