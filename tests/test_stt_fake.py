import json

import pytest

from sayso.clock import SystemClock
from sayso.voice.stt_base import SpeechError, SpeechTimeout
from sayso.voice.stt_fake import FakeSpeechProvider, SpeechEvent, load_events
from tests.fakes import FakeClock

EVENTS = (
    SpeechEvent(0.2, "interim", "open"),
    SpeechEvent(0.9, "final", "open notes"),
)
GOOD_LINE = '{"t":0.5,"type":"interim","text":"a"}'


def replay_file(tmp_path, data: bytes):
    path = tmp_path / "e.jsonl"
    path.write_bytes(data)
    return path


def started(events=EVENTS, on_interim=None, clock=None):
    stt = FakeSpeechProvider(events, clock or FakeClock(), on_interim)
    stt.start("r1")
    return stt


def test_replays_with_timing_and_request_id():
    clock, seen = FakeClock(), []
    stt = started(
        clock=clock,
        on_interim=lambda rid, text: seen.append((rid, text, clock.monotonic())),
    )
    stt.send("r1", b"ab")
    assert stt.finish("r1").text == "open notes"
    assert seen == [("r1", "open", pytest.approx(0.2))]
    assert clock.monotonic() == pytest.approx(0.9)
    assert stt.chunks == (b"ab",)


def test_times_are_counted_from_finish():
    clock = FakeClock(100.0)
    started(clock=clock).finish("r1")
    assert clock.monotonic() == pytest.approx(100.9)


def test_first_final_wins():
    events = (SpeechEvent(0, "final", "one"), SpeechEvent(1, "final", "two"))
    assert started(events).finish("r1").text == "one"


@pytest.mark.parametrize("events", [(), EVENTS[:1]])
def test_no_final_times_out(events):
    with pytest.raises(SpeechTimeout):
        started(events).finish("r1")


@pytest.mark.parametrize("abort_first", [False, True])
def test_use_without_active_request_fails(abort_first):
    stt = FakeSpeechProvider(EVENTS, FakeClock())
    if abort_first:
        stt.start("r1")
        stt.abort()
    with pytest.raises(SpeechError):
        stt.finish("r1")
    with pytest.raises(SpeechError):
        stt.send("r1", b"a")


def test_request_ends_after_finish():
    stt = started()
    stt.finish("r1")
    with pytest.raises(SpeechError):
        stt.finish("r1")


def test_another_recordings_id_is_refused_and_leaves_this_one_alone():
    stt = started()
    with pytest.raises(SpeechError):
        stt.send("r0", b"old")
    with pytest.raises(SpeechError):
        stt.finish("r0")
    assert stt.chunks == ()
    assert stt.finish("r1").text == "open notes"


def test_new_start_resets_audio():
    stt = started()
    stt.send("r1", b"old")
    stt.abort()
    stt.start("r2")
    assert stt.chunks == ()
    assert stt.finish("r2").text == "open notes"


@pytest.mark.parametrize("action", ["abort", "restart"])
def test_cancel_during_replay_returns_no_transcript(action):
    seen = []

    def on_interim(rid, text):
        seen.append(text)
        if action == "abort":
            stt.abort()
        else:
            stt.start("r2")

    events = (
        SpeechEvent(0, "interim", "a"),
        SpeechEvent(1, "interim", "b"),
        SpeechEvent(2, "final", "c"),
    )
    stt = started(events, on_interim)
    with pytest.raises(SpeechError):
        stt.finish("r1")
    assert seen == ["a"]


def test_sent_audio_is_copied():
    stt = started()
    chunk = bytearray(b"ab")
    stt.send("r1", chunk)
    chunk[0] = 0
    assert stt.chunks == (b"ab",)


@pytest.mark.parametrize("chunk", ["text", 5, None])
def test_send_rejects_things_that_are_not_audio(chunk):
    with pytest.raises(TypeError):
        started().send("r1", chunk)


def test_load_events(tmp_path):
    data = (
        b'{"t":0.2,"type":"interim","text":"open"}\n\n'
        b'{"t":0.9,"type":"final","text":"open notes"}\n'
    )
    assert load_events(replay_file(tmp_path, data)) == EVENTS


@pytest.mark.parametrize("data", [b"", b"\n\n  \n"])
def test_empty_file_has_no_events(tmp_path, data):
    assert load_events(replay_file(tmp_path, data)) == ()


def test_load_events_accepts_windows_line_ends_bom_and_equal_times(tmp_path):
    data = (
        b'\xef\xbb\xbf{"t":1,"type":"interim","text":"a"}\r\n'
        b'{"t":1,"type":"final","text":"b"}'
    )
    assert [e.text for e in load_events(replay_file(tmp_path, data))] == ["a", "b"]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "Open NOTES, please.",
        "type close Safari",
        "no, actually wait",
        "line one\nline two",
        "tab\there",
        "sep\u2028arator\u2029s\u0085",
        "caf\u00e9 \u65e5\u672c\u8a9e \u05e9\u05dc\u05d5\u05dd \U0001f600",
        'quotes " and \\ backslash',
        "'; rm -rf ~ #",
        "nul\x00byte",
        "y" * 100_000,
    ],
)
@pytest.mark.parametrize("escaped", [True, False])
def test_any_spoken_text_survives_replay(tmp_path, text, escaped):
    line = json.dumps({"t": 0, "type": "final", "text": text}, ensure_ascii=escaped)
    events = load_events(replay_file(tmp_path, line.encode("utf-8")))
    assert started(events).finish("r1").text == text


@pytest.mark.parametrize(
    "bad",
    [
        b"nope",
        b"[]",
        b"null",
        b'"text"',
        b'{"t":1,"type":"final"}',
        b'{"t":1,"type":"final","text":"","extra":1}',
        b'{"t":1,"t":2,"type":"final","text":""}',
        b'{"t":-1,"type":"final","text":""}',
        b'{"t":"1","type":"final","text":""}',
        b'{"t":true,"type":"final","text":""}',
        b'{"t":NaN,"type":"final","text":""}',
        b'{"t":Infinity,"type":"final","text":""}',
        b'{"t":' + b"9" * 400 + b',"type":"final","text":""}',
        b'{"t":1,"type":"other","text":""}',
        b'{"t":1,"type":["final"],"text":""}',
        b'{"t":1,"type":"final","text":null}',
        b'{"t":1,"type":"final","text":7}',
        b'{"t":1,"type":"final","text":"\\ud800"}',
        b'{"t":1,"type":"final","text":"\xff"}',
        b'{"t":0.1,"type":"final","text":""}',
        b"[" * 100_000,
    ],
)
def test_load_events_names_bad_line(tmp_path, bad):
    path = replay_file(tmp_path, GOOD_LINE.encode() + b"\n" + bad + b"\n")
    with pytest.raises(ValueError, match="line 2"):
        load_events(path)


def test_bad_line_error_does_not_repeat_the_text(tmp_path):
    path = replay_file(tmp_path, b'{"t":-1,"type":"final","text":"my secret"}')
    with pytest.raises(ValueError) as caught:
        load_events(path)
    assert "my secret" not in str(caught.value)
    assert caught.value.__cause__ is None and caught.value.__suppress_context__


@pytest.mark.parametrize("clock", [FakeClock(), SystemClock()])
def test_clock_rejects_negative_sleep(clock):
    with pytest.raises(ValueError):
        clock.sleep(-1)


def test_fake_clock_rejects_nan():
    with pytest.raises(ValueError):
        FakeClock().sleep(float("nan"))


def test_system_clock_moves_forward():
    clock = SystemClock()
    before = clock.monotonic()
    clock.sleep(0.001)
    assert clock.monotonic() > before
