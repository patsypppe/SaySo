"""Mail by voice end to end on a pretend Mac: a draft, a field, then "send it"."""

from pathlib import Path

from sayso.actions.keys import Shortcut
from sayso.models import FocusedField, FrontDetails, Screen, ScreenElement
from tests.fakes import FakeBackend, RecordingProvider
from tests.rig import CHROME, Rig, make_rig

BODY = FocusedField("AXTextArea", "Message Body", True)
GMAIL = FrontDetails("Compose Mail - me@x.com - Gmail")


def say(rig: Rig, words: str) -> None:
    rig.provider.text = words
    rig.hold()
    rig.background.run_pending()
    rig.actions.run_pending()


def shown(rig: Rig) -> str:
    return " ".join(update.text for update in rig.ui.updates)


def build(tmp_path: Path, backend: FakeBackend) -> Rig:
    return make_rig(tmp_path, provider=RecordingProvider(""), backend=backend)


def test_a_draft_then_send_it_uses_gmails_send_key(tmp_path: Path) -> None:
    backend = FakeBackend(front=CHROME, default_browser=CHROME, field=BODY, details=GMAIL)
    rig = build(tmp_path, backend)
    say(rig, "email to pranavpat401 at gmail dot com subject is test mail body hello")
    (url,) = backend.calls_to("open_url")
    assert "to=pranavpat401%40gmail.com" in str(url) and "su=test%20mail" in str(url)
    assert "Opened a draft to pranavpat401@gmail.com. Not sent." in shown(rig)
    say(rig, "send it")
    assert backend.calls_to("press") == [Shortcut("return", ("command",))]


def test_a_field_phrase_fills_it_with_no_assistant(tmp_path: Path) -> None:
    screen = Screen("Compose", (ScreenElement("AXTextField", "Subject", "", handle="s"),))
    backend = FakeBackend(
        front=CHROME, default_browser=CHROME, field=FocusedField("AXTextField", "Subject", True),
        screen=screen, details=GMAIL,
    )
    rig = build(tmp_path, backend)
    say(rig, "Subject is test mail")
    assert backend.calls_to("insert_text") == ["test mail"]
    assert "Filled in the subject. Not sent." in shown(rig)
    say(rig, "send it")
    assert len(backend.calls_to("press")) == 2  # select-all in the field, then the send key


def test_failed_mail_words_are_not_kept_in_history(tmp_path: Path) -> None:
    from sayso.storage.history import HistoryStore

    store = HistoryStore(tmp_path / "history.json", lambda: True)
    backend = FakeBackend(front=CHROME, default_browser=CHROME, screen=Screen("x", ()), details=GMAIL)
    rig = make_rig(tmp_path, provider=RecordingProvider(""), backend=backend, history=store)
    say(rig, "Subject is my secret plan")
    assert all("secret" not in str(entry) for entry in store.entries())
