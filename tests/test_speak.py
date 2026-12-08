"""What may be said aloud: SaySo's own short sentences, never the owner's words or screen text."""

from sayso.command import CommandOutcome, CommandTrace
from sayso.voice.speak import MAX_CHARS, NoSpeaker, spoken_text


def fixed(text: str, kind: str = "result", result: str = "ok") -> CommandOutcome:
    return CommandOutcome(kind, text, CommandTrace(route="matched", result=result))  # type: ignore[arg-type]


def assistant(text: str, *, did: tuple[str, ...] = ("open_app",), **extra: str) -> CommandOutcome:
    return CommandOutcome(
        extra.get("kind", "result"),  # type: ignore[arg-type]
        text,
        CommandTrace(route="no_match", did=did, result=extra.get("result", "ok")),
    )


def test_fixed_result_is_spoken_without_notes_or_tokens() -> None:
    outcome = fixed('Opened Notes (heard "nodes").')
    assert spoken_text(outcome, secure=False) == "Opened Notes."
    assert spoken_text(fixed("Opened Notes. (1,234 tokens)"), secure=False) == "Opened Notes."


def test_open_file_result_names_file_and_app() -> None:
    text = "Opened keys.py in Visual Studio Code."
    assert spoken_text(fixed(text), secure=False) == text


def test_assistant_success_says_done_only() -> None:
    outcome = assistant("The password hunter2 is on the page (1,200 tokens)")
    assert spoken_text(outcome, secure=False) == "Done."


def test_assistant_that_did_nothing_says_nothing() -> None:
    assert spoken_text(assistant("Nothing to do.", did=()), secure=False) is None


def test_question_and_notice_use_fixed_sentences() -> None:
    asked = assistant("Which Alex do you mean, the one in Mail?", kind="notice", result="asked")
    assert spoken_text(asked, secure=False) == "Choose one on screen."
    refused = fixed("SaySo does not type into terminals, so nothing was typed.", "notice", "refused")
    assert spoken_text(refused, secure=False) == "I can't do that."
    failed = assistant("Could not find 'Quarterly Plan'", kind="notice", result="failed")
    assert spoken_text(failed, secure=False) == "That didn't work."


def test_typed_text_never_spoken() -> None:
    typed = fixed("Typed, not sent. Say “send it” to send.")
    said = spoken_text(typed, secure=False)
    assert said is None or "hunter2" not in said
    long_text = assistant("x" * 500)
    assert len(spoken_text(long_text, secure=False) or "") <= MAX_CHARS


def test_secure_input_is_silent() -> None:
    assert spoken_text(fixed("Opened Notes."), secure=True) is None


def test_no_outcome_is_silent_and_no_speaker_does_nothing() -> None:
    assert spoken_text(None, secure=False) is None
    speaker = NoSpeaker()
    speaker.say("hello")
    assert speaker.speaking() is False
    speaker.stop()


def test_a_draft_result_never_speaks_the_address() -> None:
    outcome = fixed("Opened a draft to pranavpat401@gmail.com. Not sent. Say “send it” to send.")
    assert spoken_text(outcome, secure=False) == "Opened a draft. Not sent."


def test_events_and_reminders_are_spoken_without_their_words() -> None:
    added = CommandOutcome(
        "result", "Added “Dentist” to Calendar.\nTomorrow, 3 PM to 4 PM.", CommandTrace(route="event_added", result="ok")
    )
    assert spoken_text(added, secure=False) == "Added to your calendar."
    refused = CommandOutcome("notice", "Say when.", CommandTrace(route="event_refused", result="refused"))
    assert spoken_text(refused, secure=False) == "I can't do that."


def test_a_crash_is_logged_by_type_and_place_never_its_message() -> None:
    from sayso.controller import error_place

    try:
        {}["give me the best recipe for pizza"]
    except KeyError as error:
        kind, place = error_place(error)
    assert kind == "keyerror" and place.startswith("test_speak.")
    assert "pizza" not in kind + place
