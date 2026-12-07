import os

import pytest


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Tests marked `mac` touch real macOS frameworks. They run only when asked."""
    if os.environ.get("SAYSO_MAC_TESTS") == "1":
        return
    skip = pytest.mark.skip(reason="Mac-only smoke test; set SAYSO_MAC_TESTS=1 to run")
    for item in items:
        if "mac" in item.keywords:
            item.add_marker(skip)
