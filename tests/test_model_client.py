import io
import json
import urllib.error

import pytest

from sayso.brain.model_client import ModelClient, ModelError

KEY = "sk-secret-key"
BASE = "https://models.example.org/v1"


class Opener:
    def __init__(self, reply: object = None, error: Exception | None = None) -> None:
        self.reply = reply
        self.error = error
        self.requests: list[object] = []
        self.timeouts: list[float] = []

    def open(self, request: object, timeout: float) -> io.BytesIO:
        self.requests.append(request)
        self.timeouts.append(timeout)
        if self.error is not None:
            raise self.error
        raw = self.reply if isinstance(self.reply, bytes) else json.dumps(self.reply).encode()
        return io.BytesIO(raw)


def answer(text: str) -> dict[str, object]:
    return {"choices": [{"finish_reason": "stop", "message": {"content": text}}]}


def client(opener: Opener, base: str = BASE) -> ModelClient:
    return ModelClient(base, "glm-5.3-flash", KEY, timeout_s=15.0, opener=opener)


def test_sends_the_prompt_and_returns_the_answer() -> None:
    opener = Opener(answer("next tab"))
    assert client(opener, BASE + "/").ask("SYSTEM", "go right") == "next tab"
    request = opener.requests[0]
    assert request.full_url == BASE + "/chat/completions"
    assert request.get_header("Authorization") == f"Bearer {KEY}"
    body = json.loads(request.data)
    assert body["model"] == "glm-5.3-flash" and body["temperature"] == 0
    assert body["messages"] == [
        {"role": "system", "content": "SYSTEM"},
        {"role": "user", "content": "go right"},
    ]
    assert opener.timeouts == [15.0]


@pytest.mark.parametrize(
    "base", ["http://models.example.org/v1", "ftp://x", "models.example.org", "", "https://u:p@x.org"]
)
def test_refuses_an_unsafe_address(base: str) -> None:
    with pytest.raises(ValueError, match="https"):
        client(Opener(), base)


def test_http_is_allowed_only_on_this_mac() -> None:
    client(Opener(), "http://127.0.0.1:11434/v1")
    client(Opener(), "http://localhost:11434/v1")


def http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(BASE, code, "x", {}, io.BytesIO(b"SECRET BODY"))


@pytest.mark.parametrize(
    ("error", "part"),
    [
        (http_error(401), "key"),
        (http_error(403), "key"),
        (http_error(400), "model name"),
        (http_error(404), "model name"),
        (http_error(429), "busy"),
        (http_error(500), "error"),
        (http_error(302), "error"),
        (urllib.error.URLError("no route"), "reach"),
        (TimeoutError(), "too long"),
        (urllib.error.URLError(TimeoutError()), "too long"),
        (ConnectionResetError(), "reach"),
    ],
)
def test_failures_have_short_messages_without_details(error: Exception, part: str) -> None:
    with pytest.raises(ModelError) as caught:
        client(Opener(error=error)).ask("s", "u")
    message = str(caught.value)
    assert part in message
    assert "SECRET" not in message and KEY not in message
    assert caught.value.__cause__ is None and caught.value.__suppress_context__


@pytest.mark.parametrize(
    "reply",
    [
        b"not json",
        {},
        {"choices": []},
        {"choices": [{"message": {"content": None}}]},
        {"choices": [{"finish_reason": "length", "message": {"content": "next"}}]},
        b"x" * 2_000_000,
    ],
    ids=["not-json", "empty", "no-choices", "no-text", "cut-off", "huge"],
)
def test_unreadable_answers_are_errors(reply: object) -> None:
    with pytest.raises(ModelError, match="read"):
        client(Opener(reply)).ask("s", "u")


def test_the_key_is_not_shown_when_printed() -> None:
    assert KEY not in repr(client(Opener()))


def test_redirects_are_not_followed() -> None:
    from sayso.brain.model_client import NoRedirect

    assert NoRedirect().redirect_request(None, None, 302, "x", {}, "https://evil.example") is None
