import time
from collections.abc import Callable
from pathlib import Path

from sayso.controller import State
from sayso.runner import Runner
from sayso.voice.hotkey import HOTKEYS, HotkeyTranslator, KeyEvent
from tests.rig import Rig, make_rig

SPEC = HOTKEYS["right_option"]
DOWN = KeyEvent("flags", SPEC.keycode, SPEC.family_mask | SPEC.device_mask)
UP = KeyEvent("flags", SPEC.keycode, 0)


def wait_for(condition: Callable[[], bool], seconds: float = 2.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.005)
    return condition()


def started(rig: Rig) -> Runner:
    runner = Runner(rig.controller, HotkeyTranslator(SPEC), tick_s=0.005)
    runner.start()
    return runner


def test_key_events_reach_the_controller(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    runner = started(rig)
    try:
        runner.submit(DOWN)
        assert wait_for(lambda: rig.controller.state is State.LISTENING)
        runner.submit(UP)  # shorter than the minimum press, so it only cancels
        assert wait_for(lambda: rig.controller.state is State.IDLE)
    finally:
        runner.stop()


def test_tick_runs_even_when_no_events_arrive(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    runner = started(rig)
    try:
        runner.submit(DOWN)
        assert wait_for(lambda: rig.audio.starts == 1)
        rig.clock.sleep(31.0)  # the recording limit passes with no key event
        assert wait_for(lambda: rig.controller.state is State.IDLE)
    finally:
        runner.stop()


def test_an_error_in_the_controller_does_not_kill_the_runner(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    original = rig.controller.on_signal
    calls: list[int] = []

    def flaky(signal: object) -> None:
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("SENTINEL-TEXT")
        original(signal)  # type: ignore[arg-type]

    rig.controller.on_signal = flaky  # type: ignore[method-assign]
    runner = started(rig)
    try:
        runner.submit(DOWN)
        runner.submit(UP)
        runner.submit(DOWN)
        assert wait_for(lambda: rig.controller.state is State.LISTENING)
    finally:
        runner.stop()
    assert "SENTINEL-TEXT" not in rig.log_path.read_text(encoding="utf-8")
    assert any(event["event"] == "worker_error" for event in rig.events())


def test_stop_ends_the_thread_and_is_safe_twice(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    runner = started(rig)
    runner.stop()
    runner.stop()
    assert not runner.is_alive()


def test_submit_after_stop_is_ignored(tmp_path: Path) -> None:
    rig = make_rig(tmp_path)
    runner = started(rig)
    runner.stop()
    runner.submit(DOWN)
    assert rig.controller.state is State.IDLE
