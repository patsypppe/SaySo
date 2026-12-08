"""Phrases worth turning into shortcuts: said often, and each time the assistant was asked."""

from sayso.brain.suggestions import MIN_TIMES, suggest


def entry(heard: str, *, tokens: int = 900, result: str = "ok", steps: tuple[str, ...] = ("open Slack",)) -> dict:
    return {"at": "2026-12-07T10:00:00Z", "heard": heard, "result": result,
            "steps": list(steps), "tokens": tokens}


def test_a_phrase_said_often_through_the_assistant_is_suggested() -> None:
    entries = [entry("get me ready for standup")] * 3 + [entry("open notes", tokens=0)] * 9
    found = suggest(entries)
    assert [s["phrase"] for s in found] == ["get me ready for standup"]
    assert found[0]["times"] == 3 and found[0]["tokens"] == 2700


def test_wording_differences_in_case_and_end_marks_are_one_phrase() -> None:
    entries = [entry("Get me ready for standup."), entry("get me ready for standup"), entry("GET ME READY FOR STANDUP!")]
    assert suggest(entries)[0]["times"] == 3


def test_phrases_the_built_in_commands_already_handle_are_not_suggested() -> None:
    assert suggest([entry("open notes", tokens=0)] * 5) == []


def test_fewer_than_the_minimum_is_not_a_habit() -> None:
    assert suggest([entry("do the thing")] * (MIN_TIMES - 1)) == []


def test_failed_runs_do_not_count() -> None:
    assert suggest([entry("do the thing", result="failed")] * 5) == []


def test_dictation_and_hidden_words_are_never_suggested() -> None:
    entries = [entry("type hello there")] * 4 + [entry("(words not saved)")] * 4
    entries += [entry("write an email to sam")] * 4
    assert suggest(entries) == []


def test_most_costly_first_and_only_a_few() -> None:
    entries = [entry(f"phrase {n}", tokens=100 * n) for n in range(1, 12) for _ in range(MIN_TIMES)]
    found = suggest(entries)
    assert len(found) == 8 and found[0]["phrase"] == "phrase 11"


def test_it_lists_the_steps_the_assistant_took() -> None:
    found = suggest([entry("get ready", steps=("open Slack", "open Notes"))] * 3)
    assert found[0]["steps"] == ["open Slack", "open Notes"]
