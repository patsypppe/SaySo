"""The token count shown beside the menu bar icon, and kept there."""

import pytest

from sayso.storage.history import Tokens
from sayso.ui.token_text import menu_title, meter_line, short_count


@pytest.mark.parametrize(
    ("count", "text"),
    [(0, "0"), (950, "950"), (999, "999"), (1000, "1k"), (12_431, "12.4k"), (99_999, "100k"),
     (1_200_000, "1.2M"), (25_000_000, "25M")],
)
def test_short_count_steps(count: int, text: str) -> None:
    assert short_count(count) == text


def test_menu_title_off_shows_only_the_glyph() -> None:
    assert menu_title("●", 12_431, "off") == "●"
    assert menu_title("", 12_431, "off") == ""


def test_menu_title_joins_glyph_and_count() -> None:
    assert menu_title("●", 12_431, "menu_bar") == "● 12.4k"
    assert menu_title("", 12_431, "menu_bar") == "12.4k"
    assert menu_title("…", 0, "menu_bar_and_panel") == "… 0"


def test_meter_line() -> None:
    line = meter_line(Tokens(12_000, 431, 4), Tokens(1_100_000, 90_000, 400))
    assert line == "Tokens: 12,431 today · 1.2M all time"
