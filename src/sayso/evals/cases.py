"""Saved cases: what was heard and what SaySo should have done.

One JSON object per line. Errors name the line, never its words.
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType

EXPECTATIONS = ("do", "ask", "refuse", "skip")
NOT_LABELLED = "not labelled"


@dataclass(frozen=True)
class Case:
    id: str
    heard: str
    expect: Mapping[str, object]
    alternatives: tuple[str, ...] = ()
    marked: str | None = None
    mac: Mapping[str, object] = field(default_factory=lambda: MappingProxyType({}))
    cut_off: bool = False
    tags: tuple[str, ...] = ()
    skip: str = ""
    before: tuple[str, ...] = ()  # earlier things said, run first and not scored
    unsure: tuple[str, ...] = ()  # words heard with low confidence


def _texts(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError
    return tuple(value)


def _steps(value: object) -> None:
    if not isinstance(value, list) or not all(
        isinstance(step, dict) and isinstance(step.get("step"), str) for step in value
    ):
        raise ValueError


def _check_mac(mac: object) -> Mapping[str, object]:
    if not isinstance(mac, dict):
        raise ValueError
    for key in ("running",):
        if key in mac:
            _texts(mac[key])
    for key in ("front", "title"):
        if key in mac and not isinstance(mac[key], str):
            raise ValueError
    if "field" in mac and not isinstance(mac["field"], dict):
        raise ValueError
    if "files" in mac:
        _texts(mac["files"])
    if "document" in mac and not isinstance(mac["document"], str):
        raise ValueError
    if "folders" in mac and not (
        isinstance(mac["folders"], list)
        and all(
            isinstance(row, dict) and isinstance(row.get("name"), str) and isinstance(row.get("path"), str)
            for row in mac["folders"]
        )
    ):
        raise ValueError
    if "controls" in mac and not (
        isinstance(mac["controls"], list)
        and all(isinstance(row, list) and len(row) >= 2 for row in mac["controls"])
    ):
        raise ValueError
    for key in ("menus", "screen"):
        if key in mac and not all(isinstance(row, list) for row in mac[key]):
            raise ValueError
    return mac


def parse_case(raw: object, line: int) -> Case:
    try:
        if not isinstance(raw, dict) or not isinstance(raw["heard"], str):
            raise ValueError
        expect = raw["expect"]
        if not isinstance(expect, dict):
            raise ValueError
        kinds = [kind for kind in EXPECTATIONS if kind in expect]
        if len(kinds) != 1 or set(expect) - {kinds[0], "never"}:
            raise ValueError
        if kinds[0] == "do":
            _steps(expect["do"])
        _steps(expect.get("never", []))
        marked = raw.get("marked")
        if marked is not None and not isinstance(marked, str):
            raise ValueError
        skip = str(expect["skip"]) if kinds[0] == "skip" else ""
        if raw.get("verdict") == "?":
            skip = NOT_LABELLED
        return Case(
            id=str(raw.get("id") or f"line-{line}"),
            heard=raw["heard"],
            expect=expect,
            alternatives=_texts(raw.get("alternatives", [])),
            marked=marked,
            mac=_check_mac(raw.get("mac", {})),
            cut_off=raw.get("cut_off") is True,
            tags=_texts(raw.get("tags", [])),
            skip=skip,
            before=_texts(raw.get("before", [])),
            unsure=_texts(raw.get("unsure", [])),
        )
    except (ValueError, KeyError, TypeError):
        raise ValueError(f"line {line} is not a valid case") from None


def _lines(path: Path) -> list[tuple[int, object]]:
    found: list[tuple[int, object]] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").split("\n"), start=1):
        if not line.strip():
            continue
        try:
            found.append((number, json.loads(line)))
        except (ValueError, RecursionError):
            raise ValueError(f"line {number} is not valid JSON") from None
    return found


def load_cases(path: Path) -> tuple[Case, ...]:
    return tuple(parse_case(raw, number) for number, raw in _lines(path))


def load_records(path: Path) -> list[dict[str, object]]:
    records = [raw for _, raw in _lines(path)]
    return [record for record in records if isinstance(record, dict)]


def draft_from_records(records: Sequence[Mapping[str, object]]) -> list[dict[str, object]]:
    """One draft per heard press, prefilled with what SaySo did. The owner corrects them."""
    drafts: list[dict[str, object]] = []
    for number, record in enumerate(records, start=1):
        heard = record.get("heard")
        if not isinstance(heard, str) or not heard:
            continue
        did = record.get("did") if isinstance(record.get("did"), list) else []
        result = record.get("result")
        if result == "asked":
            expect: dict[str, object] = {"ask": True}
        elif result == "refused":
            expect = {"refuse": True}
        else:
            expect = {"do": [{"step": str(name)} for name in did]}
        draft: dict[str, object] = {
            "id": f"{str(record.get('at', ''))[:10] or 'case'}-{number:03}",
            "heard": heard,
            "expect": expect,
            "verdict": "?",
            "cut_off": False,
            "mac": {"front": record["front_app"]} if record.get("front_app") else {},
        }
        for key in ("alternatives", "marked"):
            if record.get(key):
                draft[key] = record[key]
        drafts.append(draft)
    return drafts
