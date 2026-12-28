import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

from sebastian.lichess import LichessError, export_games


@pytest.fixture
def server():
    """A local HTTP server that plays the part of Lichess."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.server.request_path = urlparse(self.path).path
            self.server.query = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            self.server.authorization = self.headers.get("Authorization")
            self.send_response(self.server.status)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            self.wfile.write(self.server.body)

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    httpd.status, httpd.body = 200, b""
    httpd.url = f"http://127.0.0.1:{httpd.server_port}"
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    yield httpd
    httpd.shutdown()
    httpd.server_close()


def test_games_arrive_with_millisecond_times(server, make_game):
    server.body = (json.dumps(make_game(createdAt=1_790_000_000_123)) + "\n").encode()

    [game] = export_games("Sebastian", "lip_x", since=5, base_url=server.url)

    assert game["createdAt"] == 1_790_000_000_123
    assert game["moves"] == "f3 e5 g4 Qh4#"


def test_request_asks_for_clocks_and_ongoing_games_but_not_lichess_evaluations(server):
    list(export_games("Sebastian", "lip_x", since=1_790_000_000_000, base_url=server.url))

    assert server.request_path == "/api/games/user/Sebastian"
    assert server.authorization == "Bearer lip_x"
    assert server.query["since"] == "1790000000000"
    assert server.query["clocks"].lower() == "true"
    assert server.query["ongoing"].lower() == "true"
    assert server.query["evals"].lower() == "false"
    assert server.query["sort"] == "dateAsc"


def test_no_token_sends_no_authorization(server):
    list(export_games("Sebastian", None, since=5, base_url=server.url))

    assert server.authorization is None


@pytest.mark.parametrize(
    ("status", "token", "message"),
    [
        (401, "bad", "LICHESS_TOKEN"),
        (404, None, r"LICHESS_TOKEN in \.env"),
        (404, "lip_x", "Sebastian"),
        (429, "lip_x", "minute"),
        (500, "lip_x", "500"),
    ],
)
def test_failures_say_what_to_do(server, status, token, message):
    server.status, server.body = status, b'{"error": "nope"}'

    with pytest.raises(LichessError, match=message):
        list(export_games("Sebastian", token, since=5, base_url=server.url))


def test_an_unreachable_server_is_reported(server):
    with pytest.raises(LichessError):
        list(export_games("Sebastian", None, since=5, base_url="http://127.0.0.1:1"))
