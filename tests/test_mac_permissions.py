"""macOS gives no pop-up for Input Monitoring, so SaySo opens the settings page.

Nothing is requested or opened for real. Run with SAYSO_MAC_TESTS=1.
"""

import pytest

from sayso.ui.permissions import Permission

pytestmark = pytest.mark.mac


@pytest.mark.parametrize(("allowed", "opened"), [(False, [Permission.INPUT_MONITORING]), (True, [])])
def test_a_refused_input_monitoring_request_opens_its_settings_page(
    monkeypatch: pytest.MonkeyPatch, allowed: bool, opened: list[Permission]
) -> None:
    from sayso.ui import permissions_mac

    monkeypatch.setattr(permissions_mac, "request_input_monitoring", lambda: allowed)
    pages: list[Permission] = []
    permissions = permissions_mac.MacPermissions()
    monkeypatch.setattr(permissions, "open_settings", pages.append)
    monkeypatch.setattr(permissions_mac.AppHelper, "callAfter", lambda done: done())
    finished: list[bool] = []
    permissions.request(Permission.INPUT_MONITORING, lambda: finished.append(True))
    assert pages == opened and finished == [True]
