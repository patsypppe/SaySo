import pytest

from sayso.voice.endpoint import wait_for
from sayso.voice.turn_words import WordsKind

P = (0.5, 1.5, 3.0, 5.0)


@pytest.mark.parametrize("pause", P)
@pytest.mark.parametrize("kind", list(WordsKind))
@pytest.mark.parametrize("verdict", [None, 0.1, 0.5, 0.9])
def test_the_rules_that_always_hold(pause: float, kind: WordsKind, verdict: float | None) -> None:
    wait = wait_for(pause, kind, verdict, smart=True).seconds
    assert wait <= pause + 2.0
    if verdict is None or kind in (WordsKind.UNFINISHED, WordsKind.STRICT):
        assert wait >= pause  # nothing runs sooner without the model, and these never do
    assert wait_for(pause, kind, verdict, smart=False).seconds == pause


@pytest.mark.parametrize(
    ("kind", "verdict", "seconds", "reason"),
    [
        ("fixed", 0.9, 0.9, "fixed_short"), ("fixed", 0.2, 3.0, "pause"),
        ("fixed", 0.1, 4.0, "model_unsure"), ("fixed", None, 3.0, "pause"),
        ("other", 0.9, 1.5, "finished_short"), ("other", 0.5, 3.0, "pause"),
        ("other", 0.1, 4.0, "model_unsure"), ("composing", None, 4.0, "composing"),
        ("composing", 0.9, 3.0, "pause"), ("composing", 0.5, 4.0, "composing"),
        ("unfinished", 0.99, 5.0, "unfinished"), ("strict", 0.99, 3.0, "pause"),
    ],
)
def test_the_table_at_three_seconds(
    kind: str, verdict: float | None, seconds: float, reason: str
) -> None:
    wait = wait_for(3.0, WordsKind(kind), verdict, smart=True)
    assert (wait.seconds, wait.reason) == (pytest.approx(seconds), reason)


def test_short_pauses_never_get_longer_than_the_owner_set_when_the_model_is_sure() -> None:
    assert wait_for(0.5, WordsKind.FIXED, 0.9, smart=True).seconds == 0.5
    assert wait_for(1.5, WordsKind.FIXED, 0.9, smart=True).seconds == 0.7
    assert wait_for(1.5, WordsKind.OTHER, 0.9, smart=True).seconds == 1.0


def test_a_long_pause_does_not_make_a_finished_command_wait_long() -> None:
    assert wait_for(5.0, WordsKind.FIXED, 0.9, smart=True).seconds == 1.0
    assert wait_for(5.0, WordsKind.OTHER, 0.9, smart=True).seconds == 1.5
    assert wait_for(5.0, WordsKind.FIXED, None, smart=True).seconds == 5.0  # no verdict: the pause
