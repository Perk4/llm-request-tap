import json
import socket
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from tap import dump, listen, parse_tap

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "agent_turn.json"
CACHE_HEADERS = {
    "anthropic-beta": "prompt-caching-2024-07-31",
    "cache-control": "no-cache",
}


def test_parse_tap_dump_contains_labels_and_fixture() -> None:
    body = json.loads(FIXTURE_PATH.read_text())
    text = dump(
        parse_tap(
            body,
            {
                **CACHE_HEADERS,
                "authorization": "Bearer secret-should-not-appear",
            },
        )
    )
    assert "=== system ===" in text
    assert "=== tools ===" in text
    assert "=== messages ===" in text
    assert "=== cache-related headers ===" in text
    assert "You are a coding agent. Read files before you edit them." in text
    assert "mcp__github__search_issues" in text
    assert "Open src/app.py and tell me what it does." in text
    assert "prompt-caching-2024-07-31" in text
    assert "no-cache" in text
    assert "secret-should-not-appear" not in text


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_port(port: int) -> None:
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                return
        except OSError:
            time.sleep(0.05)
    raise AssertionError(f"nothing listening on 127.0.0.1:{port}")


def test_proxy_forwards_fixture_and_returns_upstream_body() -> None:
    captured: list[bytes] = []

    class Dummy(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            captured.append(self.rfile.read(length))
            payload = b'{"ok": true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, fmt: str, *args: object) -> None:
            return

    upstream = ThreadingHTTPServer(("127.0.0.1", 0), Dummy)
    threading.Thread(target=upstream.serve_forever, daemon=True).start()
    upstream_port = int(upstream.server_address[1])
    tap_port = _free_port()
    threading.Thread(
        target=listen,
        args=(tap_port, f"http://127.0.0.1:{upstream_port}"),
        daemon=True,
    ).start()
    _wait_for_port(tap_port)

    raw = FIXTURE_PATH.read_bytes()
    request = urllib.request.Request(
        f"http://127.0.0.1:{tap_port}/v1/messages",
        data=raw,
        headers={
            "Content-Type": "application/json",
            **CACHE_HEADERS,
            "x-api-key": "sk-ant-test",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        assert response.status == 200
        assert json.loads(response.read()) == {"ok": True}

    assert captured, "dummy upstream received no request"
    forwarded = json.loads(captured[0])
    fixture = json.loads(raw)
    assert forwarded["system"] == fixture["system"]
    assert forwarded["tools"] == fixture["tools"]
    assert forwarded["messages"] == fixture["messages"]

    upstream.shutdown()
