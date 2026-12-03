import threading

from sayso.action_thread import ActionThread


def test_action_thread_runs_in_order_and_survives_a_failing_job() -> None:
    seen: list[object] = []
    done = threading.Event()
    errors = threading.Event()
    thread = ActionThread(on_error=errors.set)
    thread.start()

    def broken() -> None:
        raise RuntimeError("boom")

    thread.submit(lambda: seen.append(1))
    thread.submit(broken)
    thread.submit(lambda: seen.append(2))
    thread.submit(done.set)
    assert done.wait(2)
    assert seen == [1, 2] and errors.is_set()
    thread.stop()
    assert not thread.is_alive()


def test_nothing_runs_after_stop() -> None:
    seen: list[int] = []
    thread = ActionThread()
    thread.start()
    thread.stop()
    thread.submit(lambda: seen.append(1))
    assert seen == [] and not thread.is_alive()
