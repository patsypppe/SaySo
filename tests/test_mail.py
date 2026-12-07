"""Spoken mail: addresses, "email X subject Y body Z", and "subject ..." for a field (pure)."""

import pytest

from sayso.brain.mail import Draft, Fill, compose_url, find_draft, find_fill, is_address, spoken_address


@pytest.mark.parametrize(
    ("said", "address"),
    [
        ("pranavpat401@gmail.com", "pranavpat401@gmail.com"),
        ("pranavpat401 at gmail.com", "pranavpat401@gmail.com"),
        ("Pranav Pat 401 at gmail dot com", "pranavpat401@gmail.com"),
        ("sam dot lee at example dot co dot uk", "sam.lee@example.co.uk"),
        ("pranavpat401@gmail.com.", "pranavpat401@gmail.com"),
    ],
)
def test_spoken_addresses(said: str, address: str) -> None:
    assert spoken_address(said) == address


@pytest.mark.parametrize("said", ["pranav", "pranav at", "at gmail dot com", "a b c", "x@y", ""])
def test_not_an_address(said: str) -> None:
    assert spoken_address(said) is None


def test_is_address() -> None:
    assert is_address("a.b+c@d-e.org") and not is_address("a b@c.com") and not is_address("a@b")


def test_full_draft() -> None:
    draft = find_draft("send an email to pranavpat401 at gmail dot com subject is test mail body hello there")
    assert draft == Draft("pranavpat401@gmail.com", "test mail", "hello there")


def test_draft_with_only_a_recipient() -> None:
    assert find_draft("compose a mail to pranavpat401@gmail.com") == Draft("pranavpat401@gmail.com")


def test_draft_with_subject_only_and_filler() -> None:
    draft = find_draft("Please write an email to sam@example.com with the subject lunch tomorrow")
    assert draft == Draft("sam@example.com", "lunch tomorrow")


def test_body_may_come_first() -> None:
    draft = find_draft("email to sam@example.com saying running late subject sorry")
    assert draft == Draft("sam@example.com", "sorry", "running late")


@pytest.mark.parametrize(
    "said",
    ["open mail", "email me later", "send an email to Sam", "mail to the post office",
     "what is the subject of this email", "email to pranav"],
)
def test_other_sentences_are_not_drafts(said: str) -> None:
    assert find_draft(said) is None


def test_compose_url_is_gmail_and_encodes_everything() -> None:
    url = compose_url(Draft("a@b.com", "hi & bye", "line 1\nline 2 #3"))
    assert url.startswith("https://mail.google.com/mail/?view=cm&fs=1&to=a%40b.com&su=")
    assert "hi%20%26%20bye" in url and "%0A" not in url and "%23" in url
    assert " " not in url and "\n" not in url


def test_compose_url_limits_length() -> None:
    assert len(compose_url(Draft("a@b.com", "s" * 900, "b" * 9000))) < 6000


@pytest.mark.parametrize(
    ("said", "field", "text"),
    [
        ("subject is test mail", "subject", "test mail"),
        ("Subject test mail", "subject", "test mail"),
        ("the subject line is lunch", "subject", "lunch"),
        ("body hello this is a test", "body", "hello this is a test"),
        ("message body: see you at five", "body", "see you at five"),
        ("cc sam@example.com", "cc", "sam@example.com"),
        ("now bcc sam at example dot com", "bcc", "sam at example dot com"),
    ],
)
def test_fill_a_field(said: str, field: str, text: str) -> None:
    assert find_fill(said) == Fill(field, text)


@pytest.mark.parametrize(
    "said",
    ["subject", "body", "open the subject", "what is the subject", "bodybuilding tips",
     "type subject is hello", "to sam@example.com", "message hello"],
)
def test_not_a_field(said: str) -> None:
    assert find_fill(said) is None
