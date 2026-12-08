"""Phrases the owner says often that still go to the assistant (pure).

Built from the local history only: how often, and how many model tokens each cost.
A phrase that spent no tokens was handled by the built-in commands already.
"""

from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

from sayso.brain.literal import find_dictation
from sayso.brain.mail import find_draft, find_fill

MIN_TIMES = 3
MAX_SUGGESTIONS = 8
HIDDEN = "(words not saved)"


def _key(heard: str) -> str:
    return " ".join(heard.split()).casefold().strip(" .!?,")


def suggest(entries: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The phrases worth a shortcut, the costliest first."""
    times: Counter[str] = Counter()
    tokens: Counter[str] = Counter()
    steps: dict[str, list[str]] = {}
    for entry in entries:
        heard = str(entry.get("heard", ""))
        spent = entry.get("tokens", 0)
        if heard == HIDDEN or entry.get("result") != "ok" or not isinstance(spent, int) or spent <= 0:
            continue
        key = _key(heard)
        typing = find_dictation(heard) or find_draft(heard) or find_fill(heard)
        if not key or typing or key.startswith("write "):
            continue
        times[key] += 1
        tokens[key] += spent
        steps.setdefault(key, [str(step) for step in entry.get("steps", [])][:6])
    ranked = sorted(
        (key for key, count in times.items() if count >= MIN_TIMES),
        key=lambda key: (-tokens[key], key),
    )
    return [
        {"phrase": key, "times": times[key], "tokens": tokens[key], "steps": steps[key]}
        for key in ranked[:MAX_SUGGESTIONS]
    ]
