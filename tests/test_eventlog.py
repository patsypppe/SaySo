import json
import threading
from pathlib import Path

import pytest

from sayso.storage.eventlog import SCHEMA_VERSION, EventLog
from tests.fakes import FakeClock


def make_log(path: Path, **kwargs: int) -> EventLog:
    return EventLog(path, FakeClock(5.0), wall=lambda: 1000.0, **kwargs)


def read_lines(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_writes_one_json_line_with_schema_fields(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    make_log(path).log("r1", "press", duration_ms=12)
    [line] = read_lines(path)
    assert line == {
        "schema_version": SCHEMA_VERSION,
        "request_id": "r1",
        "event": "press",
        "wall": 1000.0,
        "mono": 5.0,
        "duration_ms": 12,
    }


def test_request_id_may_be_none(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    make_log(path).log(None, "app_started")
    assert read_lines(path)[0]["request_id"] is None


def test_creates_missing_parent_folder(tmp_path: Path) -> None:
    path = tmp_path / "a" / "b" / "events.jsonl"
    make_log(path).log("r1", "press")
    assert path.exists()


def test_rotates_at_max_bytes_and_keeps_backups(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    log = make_log(path, max_bytes=300, backups=2)
    for number in range(40):
        log.log("r1", "press", chunks=number)
    assert path.exists()
    assert (tmp_path / "events.jsonl.1").exists()
    assert (tmp_path / "events.jsonl.2").exists()
    assert not (tmp_path / "events.jsonl.3").exists()
    assert path.stat().st_size <= 300 + 200  # one line may cross the limit


def test_unknown_field_name_is_dropped_and_counted(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    log = make_log(path)
    log.log("r1", "press", transcript="ok")
    [line] = read_lines(path)
    assert "transcript" not in line
    assert log.rejected == 1


@pytest.mark.parametrize("value", ["open a new tab", "UPPER", "x" * 41, "", "café"])
def test_free_text_value_is_dropped(tmp_path: Path, value: str) -> None:
    path = tmp_path / "events.jsonl"
    log = make_log(path)
    log.log("r1", "final", reason=value)
    [line] = read_lines(path)
    assert "reason" not in line
    assert log.rejected == 1


def test_sentinel_text_never_reaches_disk(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    log = make_log(path)
    log.log("r1", "final", reason="SENTINEL TEXT", status="sentinel text", code="ok")
    assert "sentinel" not in path.read_text(encoding="utf-8").lower()


def test_unwritable_path_never_raises_and_counts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = make_log(tmp_path / "events.jsonl")

    def refuse(*args: object, **kwargs: object) -> None:
        raise PermissionError("no")

    monkeypatch.setattr(Path, "open", refuse)
    log.log("r1", "press")
    assert log.write_failures == 1


def test_parallel_writers_produce_whole_lines(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    log = make_log(path, max_bytes=10_000_000)

    def work() -> None:
        for number in range(100):
            log.log("r1", "press", chunks=number)

    threads = [threading.Thread(target=work) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(read_lines(path)) == 800


def test_default_log_path_is_in_the_library_logs_folder(monkeypatch: pytest.MonkeyPatch) -> None:
    from sayso.storage.eventlog import default_log_path

    monkeypatch.setenv("HOME", "/Users/someone")
    assert default_log_path() == Path("/Users/someone/Library/Logs/SaySo/events.jsonl")
