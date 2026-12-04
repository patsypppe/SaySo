"""Can the owner see an app's window? Pure."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass

COVERED_SHARE = 0.5  # more of a window than this under another app means it is not seen


@dataclass(frozen=True)
class ScreenWindow:
    pid: int
    x: float
    y: float
    width: float
    height: float


def _share_covered(window: ScreenWindow, above: ScreenWindow) -> float:
    across = min(window.x + window.width, above.x + above.width) - max(window.x, above.x)
    down = min(window.y + window.height, above.y + above.height) - max(window.y, above.y)
    return max(0.0, across) * max(0.0, down) / (window.width * window.height)


def in_view(front_to_back: Sequence[ScreenWindow], pids: Collection[int]) -> bool:
    """True if one of these processes has a window that is not mostly under another app's."""
    others: list[ScreenWindow] = []
    for window in front_to_back:
        if window.pid not in pids:
            others.append(window)
        elif all(_share_covered(window, above) <= COVERED_SHARE for above in others):
            return True
    return False
