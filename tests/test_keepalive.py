"""Reusing the connection to the model, against a server on this Mac only."""

import json
import socket
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from sayso.brain.keepalive import KeepAliveOpener


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.connections = 0
        self.paths: list[str] = []
        self.status = 200
        self.hang_up = False  # close after answering, without saying so

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}/v1/chat/completions"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: Server

    def setup(self) -> None:
        super().setup()
        self.server.connections += 1

    def do_POST(self) -> None:
        sent = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.paths.append(self.path)
        body = json.dumps({"echo": sent.decode(), "auth": self.headers["Authorization"]}).encode()
        self.send_response(self.server.status)
        if self.server.status == 302:
            self.send_header("Location", "/elsewhere")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = self.server.hang_up

    def log_message(self, *_args: object) -> None:
        pass


@pytest.fixture
def server() -> Iterator[Server]:
    running = Server()
    threading.Thread(target=running.serve_forever, daemon=True).start()
    yield running
    running.shutdown()
    running.server_close()


@pytest.fixture
def opener() -> Iterator[KeepAliveOpener]:
    made = KeepAliveOpener()
    yield made
    made.close()


def post(opener: KeepAliveOpener, url: str, text: str) -> dict[str, str]:
    request = urllib.request.Request(url, data=text.encode(), headers={"Authorization": "Bearer k"})
    with opener.open(request, timeout=2.0) as response:
        return json.loads(response.read())


def test_the_connection_is_reused(server: Server, opener: KeepAliveOpener) -> None:
    assert post(opener, server.url, "one") == {"echo": "one", "auth": "Bearer k"}
    assert post(opener, server.url, "two")["echo"] == "two"
    assert server.connections == 1


def test_a_connection_the_server_dropped_is_replaced(
    server: Server, opener: KeepAliveOpener
) -> None:
    server.hang_up = True
    assert post(opener, server.url, "one")["echo"] == "one"
    assert post(opener, server.url, "two")["echo"] == "two"
    assert server.connections == 2


@pytest.mark.parametrize("status", [302, 401, 500])
def test_other_statuses_are_errors_and_redirects_are_not_followed(
    server: Server, opener: KeepAliveOpener, status: int
) -> None:
    server.status = status
    with pytest.raises(urllib.error.HTTPError) as caught:
        post(opener, server.url, "one")
    assert caught.value.code == status
    assert server.paths == ["/v1/chat/completions"]


def test_nobody_listening_is_a_url_error() -> None:
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        port = unused.getsockname()[1]
    with pytest.raises(urllib.error.URLError):
        post(KeepAliveOpener(), f"http://127.0.0.1:{port}/v1", "one")


def test_a_silent_server_times_out() -> None:
    with socket.socket() as silent:
        silent.bind(("127.0.0.1", 0))
        silent.listen()
        request = urllib.request.Request(
            f"http://127.0.0.1:{silent.getsockname()[1]}/v1", data=b"x"
        )
        with pytest.raises(TimeoutError):
            KeepAliveOpener().open(request, timeout=0.2)
