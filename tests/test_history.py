"""The owner's command history and how many tokens the model used."""

import json
import stat
from pathlib import Path

from sayso.storage.history import MAX_ENTRIES, HistoryStore, Tokens, UsageMeter


class Days:
    def __init__(self) -> None:
        self.today = "2026-12-04"

    def __call__(self) -> str:
        return self.today


def meter(tmp_path: Path, days: Days | None = None) -> UsageMeter:
    return UsageMeter(tmp_path / "usage.json", days or Days())


def store(tmp_path: Path, enabled: bool = True) -> HistoryStore:
    return HistoryStore(
        tmp_path / "history.json", lambda: enabled, now=lambda: "2026-12-04T10:00:00Z"
    )


def test_tokens_are_added_up_by_day_and_survive_a_restart(tmp_path: Path) -> None:
    days = Days()
    first = meter(tmp_path, days)
    days.today = "2026-11-20"
    first.add(1000, 100)
    days.today = "2026-11-29"
    first.add(2000, 200)
    days.today = "2026-12-04"
    first.add(1800, 40)
    first.add(1900, 60)
    again = meter(tmp_path, days)
    assert again.last_days(1) == Tokens(3700, 100, 2)
    assert again.last_days(7) == Tokens(5700, 300, 3)
    assert again.all_time() == Tokens(6700, 400, 4)
    assert again.all_time().total == 7100


def test_the_difference_between_two_readings_is_one_commands_cost(tmp_path: Path) -> None:
    counting = meter(tmp_path)
    before = counting.all_time()
    counting.add(1800, 40)
    assert counting.all_time() - before == Tokens(1800, 40, 1)


def test_impossible_counts_are_ignored(tmp_path: Path) -> None:
    counting = meter(tmp_path)
    for bad in ((-1, 5), (5, -1), (10**9, 0)):
        counting.add(*bad)
    assert counting.all_time() == Tokens()


def test_a_damaged_usage_file_is_left_alone(tmp_path: Path) -> None:
    path = tmp_path / "usage.json"
    path.write_text("not json", encoding="utf-8")
    counting = meter(tmp_path)
    counting.add(1, 1)
    assert counting.all_time() == Tokens(1, 1, 1)  # still counted while running
    assert path.read_text(encoding="utf-8") == "not json"


def test_history_is_newest_first_limited_and_private(tmp_path: Path) -> None:
    history = store(tmp_path)
    for number in range(MAX_ENTRIES + 5):
        history.add(f"open notes {number}", result="ok", steps=("open_app",), tokens=number)
    entries = store(tmp_path).entries()
    assert len(entries) == MAX_ENTRIES
    assert entries[0] == {
        "at": "2026-12-04T10:00:00Z", "heard": f"open notes {MAX_ENTRIES + 4}", "result": "ok",
        "steps": ["open_app"], "tokens": MAX_ENTRIES + 4,
    }
    mode = stat.S_IMODE((tmp_path / "history.json").stat().st_mode)
    assert mode == 0o600  # only the owner may read it


def test_nothing_is_kept_while_history_is_off(tmp_path: Path) -> None:
    history = store(tmp_path, enabled=False)
    history.add("open notes", result="ok", steps=(), tokens=0)
    assert history.entries() == () and not (tmp_path / "history.json").exists()


def test_clearing_removes_everything(tmp_path: Path) -> None:
    history = store(tmp_path)
    history.add("open notes", result="ok", steps=(), tokens=0)
    history.clear()
    assert history.entries() == () and store(tmp_path).entries() == ()


def test_a_damaged_history_file_is_left_alone_until_cleared(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    path.write_text(json.dumps({"entries": "nonsense"}), encoding="utf-8")
    history = store(tmp_path)
    history.add("open notes", result="ok", steps=(), tokens=0)
    assert path.read_text(encoding="utf-8") == json.dumps({"entries": "nonsense"})
    history.clear()
    history.add("open notes", result="ok", steps=(), tokens=0)
    assert len(store(tmp_path).entries()) == 1


def test_subscribers_hear_each_add_with_today_and_total(tmp_path) -> None:
    meter = UsageMeter(tmp_path / "usage.json", today=lambda: "2026-12-06")
    heard = []
    meter.subscribe(lambda today, total: heard.append((today.total, total.total)))
    meter.add(100, 5)
    meter.add(10, 1)
    assert heard == [(105, 105), (116, 116)]


def test_a_failing_subscriber_does_not_break_counting(tmp_path) -> None:
    meter = UsageMeter(tmp_path / "usage.json", today=lambda: "2026-12-06")

    def broken(_today, _total) -> None:
        raise RuntimeError("no")

    meter.subscribe(broken)
    meter.add(100, 5)
    assert meter.all_time().total == 105


def test_out_of_range_counts_do_not_notify(tmp_path) -> None:
    meter = UsageMeter(tmp_path / "usage.json", today=lambda: "2026-12-06")
    heard = []
    meter.subscribe(lambda today, total: heard.append(1))
    meter.add(-1, 5)
    assert heard == []
