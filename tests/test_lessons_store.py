"""The owner's lessons on disk."""

import json
import stat
from pathlib import Path

import pytest

from sayso.storage.lessons import MAX_LESSONS, Lesson, LessonStore


def lesson(heard: str = "cloud", meant: str = "Claude") -> Lesson:
    return Lesson(heard, meant, "app", "com.anthropic.claudefordesktop", "2026-12-04")


def store(tmp_path: Path) -> LessonStore:
    return LessonStore(tmp_path / "lessons.json", lambda: "2026-12-04")


def test_a_lesson_survives_a_restart_and_only_the_owner_can_read_it(tmp_path: Path) -> None:
    store(tmp_path).add(lesson())
    again = store(tmp_path)
    assert again.all() == (lesson(),) and again.warning is None
    assert again.find("Cloud") == lesson() and again.find("clout") is None
    assert stat.S_IMODE((tmp_path / "lessons.json").stat().st_mode) == 0o600


def test_a_new_lesson_for_the_same_words_replaces_the_old(tmp_path: Path) -> None:
    kept = store(tmp_path)
    kept.add(lesson("cloud", "Claude"))
    kept.add(lesson("Cloud", "Clock"))
    assert [item.meant for item in kept.all()] == ["Clock"]


def test_the_oldest_go_when_there_are_too_many(tmp_path: Path) -> None:
    kept = store(tmp_path)
    for number in range(MAX_LESSONS + 2):
        kept.add(lesson(f"word {number}"))
    assert len(kept.all()) == MAX_LESSONS and kept.find("word 0") is None


@pytest.mark.parametrize(
    "bad",
    [
        lesson("one two three four"), lesson("x" * 41), lesson(meant="y" * 61), lesson(""),
        lesson("clo\x00ud"), lesson(meant="Cla‮ude"),
        Lesson("cloud", "Claude", "script", "x", "2026-12-04"),
    ],
)
def test_odd_lessons_are_refused(tmp_path: Path, bad: Lesson) -> None:
    kept = store(tmp_path)
    kept.add(bad)
    assert kept.all() == ()


@pytest.mark.parametrize(
    "content",
    ["secretword", json.dumps({"version": 2, "lessons": []}),
     json.dumps({"version": 1, "lessons": [{"heard": "secretword"}]})],
)
def test_a_damaged_file_is_kept_and_reported_without_its_words(
    tmp_path: Path, content: str
) -> None:
    (tmp_path / "lessons.json").write_text(content, encoding="utf-8")
    kept = store(tmp_path)
    assert kept.warning and "secretword" not in kept.warning
    kept.add(lesson())
    kept.remove("cloud")
    assert kept.all() == () and (tmp_path / "lessons.json").read_text(encoding="utf-8") == content
    kept.clear()  # "Forget all" is the way out
    assert kept.warning is None
    kept.add(lesson())
    assert store(tmp_path).all() == (lesson(),)


def test_removing_a_lesson(tmp_path: Path) -> None:
    kept = store(tmp_path)
    kept.add(lesson())
    kept.remove("cloud")
    assert store(tmp_path).all() == ()
