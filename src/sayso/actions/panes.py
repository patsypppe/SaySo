"""Which scrollable part of a window a spoken name means (pure)."""

from collections.abc import Sequence

from sayso.models import Pane

NAMES = {
    "sidebar": "sidebar", "left": "left pane", "right": "right pane",
    "main": "main area", "top": "top pane", "bottom": "bottom pane",
}
MAX_SIDEBAR_SHARE = 0.5  # a sidebar is the narrower side, never most of the window


def pane_name(pane: str) -> str:
    return NAMES.get(pane, pane)


def choose_pane(name: str, panes: Sequence[Pane]) -> Pane | None:
    """The area meant by "sidebar", "left", "right", "main", "top" or "bottom", or None.

    "main" is the largest. The others are relative, so they need at least two areas side by
    side (or stacked): one area alone is the whole window, not a part of it.
    """
    if not panes:
        return None
    if name == "main":
        return max(panes, key=lambda pane: pane.area)
    if len(panes) < 2:
        return None
    if name in ("sidebar", "left", "right"):
        if len({round(pane.x) for pane in panes}) < 2:
            return None  # all in one column
        left = min(panes, key=lambda pane: pane.x)
        right = max(panes, key=lambda pane: pane.x + pane.width)
        if name == "right":
            return right
        whole = max(pane.x + pane.width for pane in panes) - min(pane.x for pane in panes)
        if name == "sidebar" and left.width > MAX_SIDEBAR_SHARE * whole:
            return None
        return left
    if name in ("top", "bottom"):
        if len({round(pane.y) for pane in panes}) < 2:
            return None  # all in one row
        pick = min if name == "top" else max
        return pick(panes, key=lambda pane: pane.y)
    return None
