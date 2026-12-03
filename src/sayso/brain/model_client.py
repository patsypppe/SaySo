"""One question to an OpenAI-compatible chat model. Standard library only.

The key goes only to the configured address: redirects are not followed. Error
messages never repeat anything the server said.
"""

import json
import urllib.error
import urllib.request
from typing import Any, Protocol

from sayso.safety import is_safe_base_url

MAX_REPLY_BYTES = 1_000_000
MAX_OUTPUT_TOKENS = 800  # room for models that think before answering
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


class ModelError(Exception):
    """Safe to show: a short sentence with no server text, key or transcript."""


class Opener(Protocol):
    def open(self, request: urllib.request.Request, timeout: float) -> Any: ...


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args: object) -> None:
        return None  # a redirect would send the key somewhere else


class ModelClient:
    def __init__(
        self,
        base_url: str,
        model: str,
        key: str,
        *,
        timeout_s: float,
        opener: Opener | None = None,
    ) -> None:
        if not is_safe_base_url(base_url):
            raise ValueError("the model address must be an https URL")
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._model = model
        self._key = key
        self._timeout_s = timeout_s
        self._opener = opener or urllib.request.build_opener(NoRedirect)

    def ask(self, system: str, user: str) -> str:
        body = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
            "max_tokens": MAX_OUTPUT_TOKENS,
        }
        request = urllib.request.Request(
            self._url,
            data=json.dumps(body).encode(),
            headers={
                "Authorization": f"Bearer {self._key}",
                "Content-Type": "application/json",
                "User-Agent": USER_AGENT,
            },
        )
        return _text_of(self._send(request))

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


def _text_of(raw: bytes) -> str:
    try:
        if len(raw) > MAX_REPLY_BYTES:
            raise ValueError("too large")
        choice = json.loads(raw)["choices"][0]
        content = choice["message"]["content"]
        if choice.get("finish_reason") == "length" or not isinstance(content, str):
            raise ValueError("no complete answer")
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError):
        raise ModelError(BAD_ANSWER) from None
    return content
