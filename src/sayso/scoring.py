"""Compare what SaySo heard with what the owner meant to say.

Phrases and transcripts are matched by position, so say each phrase once, in order.
"""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ScoreReport:
    exact: int
    total: int
    word_error_rate: float
    misses: tuple[tuple[str, str], ...]  # (expected, heard)
    extra: int = 0  # heard lines with no phrase to match


def normalize(text: str) -> str:
    """Lowercase, drop punctuation, collapse spaces."""
    return " ".join(re.sub(r"[^\w\s]", "", text.casefold()).split())


def _word_edits(expected: list[str], heard: list[str]) -> int:
    previous = list(range(len(heard) + 1))
    for row, word in enumerate(expected, start=1):
        current = [row]
        for column, other in enumerate(heard, start=1):
            current.append(
                min(
                    previous[column] + 1,
                    current[column - 1] + 1,
                    previous[column - 1] + (word != other),
                )
            )
        previous = current
    return previous[-1]


def score(expected: Sequence[str], heard: Sequence[str]) -> ScoreReport:
    padded = [heard[index] if index < len(heard) else "" for index in range(len(expected))]
    misses: list[tuple[str, str]] = []
    edits = 0
    words = 0
    for want, got in zip(expected, padded, strict=True):
        want_words, got_words = normalize(want).split(), normalize(got).split()
        words += len(want_words)
        edits += _word_edits(want_words, got_words)
        if want_words != got_words:
            misses.append((want, got))
    return ScoreReport(
        exact=len(expected) - len(misses),
        total=len(expected),
        word_error_rate=edits / words if words else 0.0,
        misses=tuple(misses),
        extra=max(0, len(heard) - len(expected)),
    )


def _load_field(path: Path, field: str) -> list[str]:
    values: list[str] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        try:
            value = json.loads(line)[field]
        except (ValueError, KeyError, TypeError):
            raise ValueError(f"line {number} is not a valid entry") from None
        if not isinstance(value, str):
            raise ValueError(f"line {number} is not a valid entry")  # noqa: TRY004
        values.append(value)
    return values


def load_phrases(path: Path) -> list[str]:
    return _load_field(path, "expected")


def load_heard(path: Path) -> list[str]:
    return _load_field(path, "heard")


def run(phrases_path: Path, heard_path: Path) -> str:
    report = score(load_phrases(phrases_path), load_heard(heard_path))
    lines = [
        f"Exactly right: {report.exact} of {report.total}",
        f"Word error rate: {report.word_error_rate:.1%}",
    ]
    if report.extra:
        lines.append(f"Extra lines heard with no phrase to match: {report.extra}")
    lines.extend(f"  wanted: {want!r}  heard: {got!r}" for want, got in report.misses)
    return "\n".join(lines)
