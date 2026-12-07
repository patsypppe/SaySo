import json
from pathlib import Path

import pytest

from sayso.storage.transcripts import TranscriptStore
from sayso.voice.hotkey import HotkeySignal
from tests.fakes import RecordingProvider
from tests.rig import make_rig


def lines(path: Path) -> list[dict[str, str]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def heard(path: Path) -> list[str]:
    return [str(line["heard"]) for line in lines(path)]


def test_disabled_store_writes_nothing(tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl"
    TranscriptStore(path, lambda: False).add("open claude")
    assert not path.exists()


def test_enabled_store_appends_and_delete_removes_file(tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl"
    store = TranscriptStore(path, lambda: True)
    store.add("open claude")
    store.add("next tab")
    assert lines(path) == [{"heard": "open claude"}, {"heard": "next tab"}]
    store.delete()
    assert not path.exists()
    store.delete()  # deleting twice is fine


def test_setting_is_read_each_time(tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl"
    enabled = [False]
    store = TranscriptStore(path, lambda: enabled[0])
    store.add("one")
    enabled[0] = True
    store.add("two")
    assert lines(path) == [{"heard": "two"}]


def test_describe_names_the_path_and_that_audio_is_not_saved(tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl"
    text = TranscriptStore(path, lambda: True).describe()
    assert str(path) in text
    assert "audio" in text.lower()


def test_unwritable_path_does_not_raise(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    TranscriptStore(blocker / "sub" / "t.jsonl", lambda: True).add("hello")


def test_text_with_odd_characters_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl"
    text = 'say "hi"\nnew line ☃ café'
    TranscriptStore(path, lambda: True).add(text)
    assert lines(path) == [{"heard": text}]


def test_controller_records_heard_and_empty_results_in_order(tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl"
    store = TranscriptStore(path, lambda: True)
    provider = RecordingProvider("open claude")
    rig = make_rig(tmp_path, provider=provider, transcripts=store)
    rig.hold()
    rig.background.run_pending()
    provider.text = ""
    rig.hold()
    rig.background.run_pending()
    assert heard(path) == ["open claude", ""]


def test_controller_does_not_record_cancelled_presses(tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl"
    rig = make_rig(tmp_path, transcripts=TranscriptStore(path, lambda: True))
    rig.hold(0.1)
    rig.controller.on_signal(HotkeySignal.PRESS)
    rig.controller.on_signal(HotkeySignal.CANCEL)
    assert not path.exists()


def test_controller_records_an_empty_line_when_no_final_arrives(tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl"
    rig = make_rig(tmp_path, transcripts=TranscriptStore(path, lambda: True))
    rig.hold(1.0, settle=False)
    rig.clock.sleep(0.15)
    rig.controller.tick()  # tail over, now waiting for the final
    rig.clock.sleep(2.0)
    rig.controller.tick()
    assert heard(path) == [""]


def test_default_transcripts_path_is_in_application_support(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sayso.storage.transcripts import default_transcripts_path

    monkeypatch.setenv("HOME", "/Users/someone")
    assert default_transcripts_path() == Path(
        "/Users/someone/Library/Application Support/SaySo/test_transcripts.jsonl"
    )
