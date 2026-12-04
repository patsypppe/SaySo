"""Builds the settings page as one self-contained document. No macOS imports."""

import json
from pathlib import Path
from typing import Any

WEB = Path(__file__).parent / "web"


def page_html() -> str:
    def read(name: str) -> str:
        return (WEB / name).read_text(encoding="utf-8")

    return (
        read("settings.html")
        .replace("/*STYLE*/", read("settings.css"))
        .replace("/*SCRIPT*/", read("settings.js"))
    )


def render_call(state: dict[str, Any]) -> str:
    """The script that hands the page new data. JSON escaping keeps names as data."""
    return f"window.sayso.render({json.dumps(state)})"
