"""Keeps the connection to the model open between requests. Standard library only.

A new secure connection cost about 0.16 s of every model round. Redirects are
never followed, so the key goes only to the configured address.
"""

import http.client
import io
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

MAX_BODY_BYTES = 1_000_001  # one more than the client accepts, so it can tell

Connect = Callable[[str, str, float], http.client.HTTPConnection]


def _connect(scheme: str, netloc: str, timeout: float) -> http.client.HTTPConnection:
    kind = http.client.HTTPSConnection if scheme == "https" else http.client.HTTPConnection
    return kind(netloc, timeout=timeout)


class KeepAliveOpener:
    """Like urllib's opener for one POST. A request never shares a connection in use."""

    def __init__(self, connect: Connect = _connect) -> None:
        self._connect = connect
        self._idle: dict[tuple[str, str], http.client.HTTPConnection] = {}
        self._lock = threading.Lock()

    def open(self, request: urllib.request.Request, timeout: float) -> io.BytesIO:
        parts = urlsplit(request.full_url)
        origin = (parts.scheme, parts.netloc)
        path = parts.path + (f"?{parts.query}" if parts.query else "")
        status, headers, body = self._exchange(origin, path, request, timeout)
        if status >= 300:
            raise urllib.error.HTTPError(request.full_url, status, "", headers, io.BytesIO(body))
        return io.BytesIO(body)

    def close(self) -> None:
        with self._lock:
            idle, self._idle = list(self._idle.values()), {}
        for connection in idle:
            connection.close()

    def _exchange(
        self, origin: tuple[str, str], path: str, request: urllib.request.Request, timeout: float
    ) -> tuple[int, Any, bytes]:
        with self._lock:
            idle = self._idle.pop(origin, None)
        if idle is not None:
            try:
                return self._send(idle, origin, path, request, timeout)
            except TimeoutError:
                raise
            except (http.client.HTTPException, OSError):
                pass  # the server dropped it while idle: asking again is safe
        try:
            fresh = self._connect(*origin, timeout)
            return self._send(fresh, origin, path, request, timeout)
        except TimeoutError:
            raise
        except (http.client.HTTPException, OSError) as error:
            raise urllib.error.URLError(error) from None

    def _send(
        self,
        connection: http.client.HTTPConnection,
        origin: tuple[str, str],
        path: str,
        request: urllib.request.Request,
        timeout: float,
    ) -> tuple[int, Any, bytes]:
        keep = False
        try:
            connection.timeout = timeout
            if connection.sock is not None:
                connection.sock.settimeout(timeout)
            connection.request("POST", path, body=request.data, headers=dict(request.header_items()))
            response = connection.getresponse()
            body = response.read(MAX_BODY_BYTES)
            keep = not response.will_close and response.isclosed()
            return response.status, response.headers, body
        finally:
            if keep:
                self._put_back(origin, connection)
            else:
                connection.close()

    def _put_back(self, origin: tuple[str, str], connection: http.client.HTTPConnection) -> None:
        with self._lock:
            older = self._idle.get(origin)
            self._idle[origin] = connection
        if older is not None:
            older.close()
