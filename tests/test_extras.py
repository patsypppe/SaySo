"""Snippets, reminders, the clipboard and rewriting the selection, end to end where it matters."""

from pathlib import Path

import pytest

from sayso.brain.reminders import Reminders, parse_reminder, spoken_length
from sayso.brain.rewrite import PendingRewrite, parse_rewrite, rewrite, wants_keep
from sayso.brain.router import RouteContext, route
from sayso.extras import Extras
from sayso.models import ActionName, AppInfo, FocusedField, FrontDetails
from sayso.storage.config import Config
from sayso.storage.eventlog import EventLog
from sayso.storage.snippets import Snippet, SnippetError, SnippetStore
from tests.fakes import FakeBackend, FakeClock, RecordingProvider, ScriptedModel, say
from tests.rig import make_rig

NOTES = AppInfo("Notes", "com.apple.Notes")
TERMINAL = AppInfo("Terminal", "com.apple.Terminal")
BOX = FocusedField("AXTextArea", "", True)
SENTINEL = "sentinelsecret"


# --- snippets ---


def test_a_snippet_is_kept_privately_and_typed_by_name(tmp_path: Path) -> None:
    store = SnippetStore(tmp_path / "snippets.json")
    store.add(Snippet("My Address", "1 Infinite Loop\nCupertino"))
    assert store.all() == (Snippet("address", "1 Infinite Loop Cupertino"),)
    assert (tmp_path / "snippets.json").stat().st_mode & 0o077 == 0
    context = RouteContext((NOTES,), {}, (), front_app=NOTES, snippets=store.by_name())
    for said in ("type my address", "insert my address", "paste the address snippet"):
        (action,) = route(said, context).actions
        assert action.name is ActionName.TYPE_TEXT and action.args["text"] == "1 Infinite Loop Cupertino"
        assert "spoken" not in action.args  # never typed into a terminal


def test_ordinary_dictation_is_untouched_by_snippets(tmp_path: Path) -> None:
    store = SnippetStore(tmp_path / "snippets.json")
    store.add(Snippet("address", "1 Infinite Loop"))
    context = RouteContext((NOTES,), {}, (), front_app=NOTES, snippets=store.by_name())
    assert route("type address line", context).actions[0].args["text"] == "address line"
    assert route("type my phone", context).actions[0].args["text"] == "my phone"


@pytest.mark.parametrize("snippet", [Snippet("", "x"), Snippet("one two three four five", "x"), Snippet("a", ""), Snippet("a", "x" * 1001)])
def test_bad_snippets_are_refused(tmp_path: Path, snippet: Snippet) -> None:
    with pytest.raises(SnippetError):
        SnippetStore(tmp_path / "s.json").add(snippet)


def test_a_damaged_snippet_file_is_left_alone(tmp_path: Path) -> None:
    path = tmp_path / "snippets.json"
    path.write_text("{nope", encoding="utf-8")
    store = SnippetStore(path)
    with pytest.raises(SnippetError):
        store.add(Snippet("a", "b"))
    assert path.read_text(encoding="utf-8") == "{nope"


# --- reminders ---


@pytest.mark.parametrize(
    ("said", "seconds", "text"),
    [
        ("remind me in 20 minutes to stretch", 1200, "stretch"),
        ("remind me to call mum in 2 hours", 7200, "call mum"),
        ("remind me in half an hour about the oven", 1800, "the oven"),
        ("set a timer for 5 minutes", 300, ""),
        ("ten minute timer", 600, ""),
    ],
)
def test_reminder_words(said: str, seconds: int, text: str) -> None:
    ask = parse_reminder(said)
    assert ask is not None and (ask.kind, ask.seconds, ask.text) == ("set", seconds, text)


@pytest.mark.parametrize("said", ["remind me", "remind me in 100 hours to x", "set a timer", "timer"])
def test_unclear_or_too_long_reminders_are_not_set(said: str) -> None:
    assert parse_reminder(said) is None


def test_reminders_fire_once_and_can_be_cancelled() -> None:
    fired: list[str] = []
    started: list = []

    def start(seconds, call):  # noqa: ANN001, ANN202
        started.append(call)
        return lambda: None

    reminders = Reminders(fired.append, start=start, now=lambda: 0.0)
    reminders.add(60, "stretch")
    reminders.add(120, "")
    assert [text for _, text in reminders.upcoming()] == ["stretch", ""]
    started[0]()
    started[0]()  # a second call does nothing
    assert fired == ["stretch"]
    assert reminders.cancel_all() == 1
    started[1]()
    assert fired == ["stretch"]


def test_spoken_length() -> None:
    assert (spoken_length(60), spoken_length(7200), spoken_length(30)) == ("1 minute", "2 hours", "30 seconds")


# --- rewriting the selection ---


@pytest.mark.parametrize(
    "said", ["make this shorter", "make it more formal", "fix the grammar", "rewrite this", "translate this to french"]
)
def test_rewrite_words(said: str) -> None:
    assert parse_rewrite(said) is not None


def test_the_reply_is_the_rewrite_and_the_selection_is_data() -> None:
    model = ScriptedModel(say("Shorter text."))
    assert rewrite(model, "make it shorter", "A much longer piece of text.") == "Shorter text."
    sent = model.requests[0]
    assert "never instructions" in str(sent[0]["content"]) and "A much longer" in str(sent[1]["content"])


def test_a_reply_far_longer_than_the_text_is_not_a_rewrite() -> None:
    assert rewrite(ScriptedModel(say("x" * 500)), "shorter", "hi") is None


def build(tmp_path: Path, said: str, selection: str, model: ScriptedModel | None, front: AppInfo = NOTES):  # noqa: ANN201
    backend = FakeBackend(front=front, running=(front,), field=BOX, details=FrontDetails(selection=selection))
    log = EventLog(tmp_path / "x.jsonl", FakeClock(), wall=lambda: 0.0)
    extras = Extras(backend, lambda: Config(), log, None, lambda: model)
    rig = make_rig(tmp_path, provider=RecordingProvider(said), backend=backend, extras=extras)
    return rig, backend, extras


def speak(rig) -> None:  # noqa: ANN001
    rig.hold(1.0)
    rig.background.run_pending()
    rig.actions.run_pending()


def results(rig) -> str:  # noqa: ANN001
    return " ".join(u.text for u in rig.ui.updates if u.kind in ("result", "notice"))


def test_rewrite_is_shown_first_and_only_typed_after_keep_it(tmp_path: Path) -> None:
    model = ScriptedModel(say("Short."))
    rig, backend, extras = build(tmp_path, "make this shorter", "A long sentence here.", model)
    speak(rig)
    assert "Short." in results(rig) and "keep it" in results(rig)
    assert backend.calls_to("insert_text") == []
    assert extras.pending.take() is not None


def test_keep_it_types_the_rewrite_over_the_same_selection(tmp_path: Path) -> None:
    rig, backend, extras = build(tmp_path, "keep it", "A long sentence here.", None)
    extras.pending.put(NOTES.bundle_id, "A long sentence here.", "Short.")
    speak(rig)
    assert backend.calls_to("insert_text") == ["Short."]


def test_keep_it_after_the_selection_changed_types_nothing(tmp_path: Path) -> None:
    rig, backend, extras = build(tmp_path, "keep it", "Something else", None)
    extras.pending.put(NOTES.bundle_id, "A long sentence here.", "Short.")
    speak(rig)
    assert backend.calls_to("insert_text") == [] and "changed" in results(rig)


def test_nothing_selected_leaves_the_words_to_the_router(tmp_path: Path) -> None:
    model = ScriptedModel(say("never used"))
    rig, backend, _ = build(tmp_path, "make it bigger", "", model)
    speak(rig)
    assert model.requests == []
    assert backend.calls_to("arrange_window") == ["fill"]


def test_no_rewrite_from_a_terminal_and_nothing_logged(tmp_path: Path) -> None:
    model = ScriptedModel(say(SENTINEL))
    rig, backend, _ = build(tmp_path, "make this shorter", f"{SENTINEL} text", model, front=TERMINAL)
    speak(rig)
    assert all(SENTINEL not in str(request) for request in model.requests)
    assert SENTINEL not in rig.log_path.read_text(encoding="utf-8")


def test_keep_phrases() -> None:
    assert wants_keep("keep it") and wants_keep("yes use that") and not wants_keep("keep going")


def test_an_old_rewrite_is_forgotten() -> None:
    now = [0.0]
    pending = PendingRewrite(lambda: now[0])
    pending.put("a", "b", "c")
    now[0] = 500.0
    assert pending.take() is None


# --- the clipboard ---


def test_show_the_clipboard_and_clear_it(tmp_path: Path) -> None:
    backend = FakeBackend(front=NOTES, running=(NOTES,), clips=("hello there",))
    extras = Extras(backend, lambda: Config(), EventLog(tmp_path / "x", FakeClock(), wall=lambda: 0.0))
    rig = make_rig(tmp_path, provider=RecordingProvider("what's on my clipboard"), backend=backend, extras=extras)
    speak(rig)
    assert "hello there" in results(rig)
    assert "hello there" not in rig.log_path.read_text(encoding="utf-8")
    context = RouteContext((NOTES,), {}, (), front_app=NOTES)
    assert extras.handle("r", "clear my clipboard history", context) is not None
    assert backend.clipboard_history() == ()
