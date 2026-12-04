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


MESSAGES = [{"role": "system", "content": "s"}, {"role": "user", "content": "go right"}]
TOOLS = [{"type": "function", "function": {"name": "finish"}}]


def answer(text: str, **extra: object) -> dict[str, object]:
    message = {"role": "assistant", "content": text, **extra}
    return {"choices": [{"finish_reason": "stop", "message": message}]}


def ask(target: ModelClient) -> object:
    return target.chat(MESSAGES, TOOLS)


def client(opener: Opener, base: str = BASE) -> ModelClient:
    return ModelClient(base, "glm-5.3-flash", KEY, timeout_s=15.0, opener=opener)


def test_sends_history_and_tools_and_returns_the_message_unchanged() -> None:
    opener = Opener(answer("ok", extra_field="kept"))
    message, reason = ask(client(opener, BASE + "/"))
    assert message == {"role": "assistant", "content": "ok", "extra_field": "kept"}
    assert reason == "stop"
    request = opener.requests[0]
    assert request.full_url == BASE + "/chat/completions"
    assert request.get_header("Authorization") == f"Bearer {KEY}"
    body = json.loads(request.data)
    assert body["model"] == "glm-5.3-flash" and body["temperature"] == 0
    assert body["messages"] == MESSAGES and body["tools"] == TOOLS
    assert body["tool_choice"] == "auto"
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
        ask(client(Opener(error=error)))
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
        {"choices": [{"finish_reason": "stop", "message": "text"}]},
        {"choices": [{"message": {"content": "x"}}]},
        {"choices": [{"finish_reason": "tool_calls", "message": {"tool_calls": "x"}}]},
        {"choices": [{"finish_reason": "tool_calls", "message": {"tool_calls": [{}]}}]},
        b"x" * 2_000_000,
    ],
    ids=["not-json", "empty", "no-choices", "not-message", "no-reason", "bad-calls",
         "no-function", "huge"],
)
def test_unreadable_answers_are_errors(reply: object) -> None:
    with pytest.raises(ModelError, match="read"):
        ask(client(Opener(reply)))


def test_the_key_is_not_shown_when_printed() -> None:
    assert KEY not in repr(client(Opener()))


def test_redirects_are_not_followed() -> None:
    from sayso.brain.model_client import NoRedirect

    assert NoRedirect().redirect_request(None, None, 302, "x", {}, "https://evil.example") is None


@pytest.mark.parametrize(("effort", "sent"), [("low", "low"), (None, None)])
def test_effort_is_sent_only_when_set(effort: str | None, sent: str | None) -> None:
    opener = Opener(answer("ok"))
    ask(ModelClient(BASE, "m", KEY, timeout_s=15.0, effort=effort, opener=opener))
    assert json.loads(opener.requests[0].data).get("reasoning_effort") == sent


@pytest.mark.parametrize(
    ("usage", "counted"),
    [
        ({"prompt_tokens": 1800, "completion_tokens": 40}, [(1800, 40)]),
        (None, []),
        ({"prompt_tokens": "many"}, []),
        ({"prompt_tokens": -3, "completion_tokens": 1}, []),
    ],
)
def test_the_services_token_count_is_reported(usage: object, counted: list[object]) -> None:
    target = client(Opener(answer("ok") | {"usage": usage}))
    seen: list[tuple[int, int]] = []
    target.on_usage = lambda used, made: seen.append((used, made))
    ask(target)
    assert seen == counted


def test_tokens_are_counted_even_when_the_answer_cannot_be_read() -> None:
    target = client(Opener({"choices": [], "usage": {"prompt_tokens": 9, "completion_tokens": 1}}))
    seen: list[tuple[int, int]] = []
    target.on_usage = lambda used, made: seen.append((used, made))
    with pytest.raises(ModelError):
        ask(target)
    assert seen == [(9, 1)]
