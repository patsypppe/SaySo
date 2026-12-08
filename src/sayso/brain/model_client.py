"""One request to an OpenAI-compatible chat model with tools. Standard library only.

The key goes only to the configured address: redirects are not followed. Error
messages never repeat anything the server said.
"""

import json
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any, Protocol

from sayso.brain.keepalive import KeepAliveOpener
from sayso.safety import is_safe_base_url

MAX_REPLY_BYTES = 1_000_000
MAX_OUTPUT_TOKENS = 2000  # room for models that think before answering
USER_AGENT = "sayso"

UNREACHABLE = "Could not reach the model."
TOO_SLOW = "The model took too long."
BAD_ANSWER = "The model's answer could not be read."
_BY_STATUS = {
    401: "The model service rejected the key.",
    403: "The model service rejected the key.",
    400: "The model service did not accept the model name.",
    404: "The model service did not accept the model name or address.",
    429: "The model service is busy. Try again shortly.",
}
SERVICE_ERROR = "The model service returned an error."
# Worth one more try: nothing was wrong with the request itself.
RETRYABLE = frozenset({UNREACHABLE, SERVICE_ERROR, _BY_STATUS[429]})


class ModelError(Exception):
    """Safe to show: a short sentence with no server text, key or transcript."""


class Opener(Protocol):
    def open(self, request: urllib.request.Request, timeout: float) -> Any: ...


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args: object) -> None:
        return None  # a redirect would send the key somewhere else


def default_opener() -> Opener:
    if urllib.request.getproxies().get("https"):  # only urllib knows how to use a proxy
        return urllib.request.build_opener(NoRedirect)
    return KeepAliveOpener()


class ModelClient:
    def __init__(
        self,
        base_url: str,
        model: str,
        key: str,
        *,
        timeout_s: float,
        effort: str | None = None,
        opener: Opener | None = None,
    ) -> None:
        if not is_safe_base_url(base_url):
            raise ValueError("the model address must be an https URL")
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._model = model
        self._key = key
        self._timeout_s = timeout_s
        self.effort = effort  # how long the model may think before answering
        # Told the input and output tokens the service counted for each answer.
        self.on_usage: Callable[[int, int], None] | None = None
        self._opener = opener or default_opener()

    def chat(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> tuple[dict[str, Any], str]:
        """The assistant message, unchanged, and why the model stopped."""
        body = {
            "model": self._model,
            "messages": messages,
            **({"tools": tools, "tool_choice": "auto"} if tools else {}),  # a rewrite has none
            "temperature": 0,
            "max_tokens": MAX_OUTPUT_TOKENS,
        }
        if self.effort:
            body["reasoning_effort"] = self.effort
        request = urllib.request.Request(
            self._url,
            data=json.dumps(body).encode(),
            headers={
                "Authorization": f"Bearer {self._key}",
                "Content-Type": "application/json",
                "User-Agent": USER_AGENT,
            },
        )
        raw = self._send(request)
        # Before reading the answer: the tokens were used even if it cannot be read.
        if self.on_usage is not None and (used := _usage_of(raw)) is not None:
            self.on_usage(*used)
        return _message_of(raw)

    def _send(self, request: urllib.request.Request) -> bytes:
        # "from None": the original error may carry the address, headers or server text.
        try:
            with self._opener.open(request, timeout=self._timeout_s) as response:
                return response.read(MAX_REPLY_BYTES + 1)
        except urllib.error.HTTPError as error:
            raise ModelError(_BY_STATUS.get(error.code, SERVICE_ERROR)) from None
        except urllib.error.URLError as error:
            slow = isinstance(error.reason, TimeoutError)
            raise ModelError(TOO_SLOW if slow else UNREACHABLE) from None
        except TimeoutError:
            raise ModelError(TOO_SLOW) from None
        except Exception:  # noqa: BLE001 - any other network or protocol failure
            raise ModelError(UNREACHABLE) from None


def _usage_of(raw: bytes) -> tuple[int, int] | None:
    if len(raw) > MAX_REPLY_BYTES:
        return None
    try:
        usage = json.loads(raw)["usage"]
        counts = usage["prompt_tokens"], usage["completion_tokens"]
    except (ValueError, KeyError, IndexError, TypeError, RecursionError):
        return None
    if all(type(count) is int and count >= 0 for count in counts):
        return counts
    return None


def _message_of(raw: bytes) -> tuple[dict[str, Any], str]:
    try:
        if len(raw) > MAX_REPLY_BYTES:
            raise ValueError("too large")
        choice = json.loads(raw)["choices"][0]
        message, reason = choice["message"], choice["finish_reason"]
        calls = message.get("tool_calls") or []
        if not isinstance(message, dict) or not isinstance(reason, str):
            raise ValueError("not a message")
        if not isinstance(calls, list) or not all(isinstance(call, dict) for call in calls):
            raise ValueError("bad tool calls")
        if not all(isinstance(call.get("function"), dict) for call in calls):
            raise ValueError("bad tool call")
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError):
        raise ModelError(BAD_ANSWER) from None
    return message, reason
