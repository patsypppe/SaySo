"""The words and numbers for the token count (pure: no macOS imports)."""

from sayso.storage.history import Tokens


def short_count(count: int) -> str:
    """950, 12.4k, 1.2M: at most five characters."""
    if count < 1000:
        return str(count)
    value, unit = (count / 1000, "k") if count < 1_000_000 else (count / 1_000_000, "M")
    rounded = round(value, 1)
    text = f"{rounded:.1f}" if rounded < 100 else str(round(value))
    return f"{text.removesuffix('.0')}{unit}"


def menu_title(glyph: str, today: int, mode: str) -> str:
    """The text beside the menu bar icon: the state glyph, then today's total."""
    if mode == "off":
        return glyph
    count = short_count(today)
    return f"{glyph} {count}" if glyph else count


def meter_line(today: Tokens, total: Tokens) -> str:
    return f"Tokens: {today.total:,} today · {short_count(total.total)} all time"
