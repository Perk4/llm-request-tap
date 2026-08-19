import argparse
import json
from collections.abc import Mapping
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "host",
    "content-length",
}


@dataclass(frozen=True)
class Tap:
    system: object | None
    tools: object | None
    messages: object | None
    cache_headers: dict[str, str]


def listen(port: int, upstream: str) -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            tap = parse_tap(json.loads(raw), self.headers)
            print(dump(tap), flush=True)
            try:
                status, headers, body = forward(
                    upstream, self.command, self.path, raw, self.headers
                )
            except URLError:
                payload = b"upstream unreachable\n"
                self.send_response(502)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            self.send_response(status)
            for name, value in headers:
                if name.lower() in HOP_BY_HOP:
                    continue
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt: str, *args: object) -> None:
            return

    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


def forward(
    upstream: str,
    method: str,
    path: str,
    body: bytes,
    headers: Mapping[str, str],
) -> tuple[int, list[tuple[str, str]], bytes]:
    url = upstream.rstrip("/") + path
    outgoing: dict[str, str] = {}
    for name, value in headers.items():
        if name.lower() in HOP_BY_HOP:
            continue
        outgoing[name] = value
    outgoing["Host"] = urlparse(upstream).netloc
    outgoing["Content-Length"] = str(len(body))
    request = Request(url, data=body, headers=outgoing, method=method)
    try:
        with urlopen(request, timeout=30) as response:
            return response.status, list(response.headers.items()), response.read()
    except HTTPError as err:
        err_headers = list(err.headers.items()) if err.headers is not None else []
        return err.code, err_headers, err.read()


def parse_tap(body: dict, headers: Mapping[str, str]) -> Tap:
    if "system" in body:
        system: object | None = body["system"]
    else:
        system = None
        raw_messages = body.get("messages")
        if isinstance(raw_messages, list):
            found = [
                message
                for message in raw_messages
                if isinstance(message, dict) and message.get("role") == "system"
            ]
            if found:
                system = found
    cache_headers = {
        name: value
        for name, value in headers.items()
        if "cache" in name.lower() or name.lower() == "anthropic-beta"
    }
    return Tap(
        system=system,
        tools=body.get("tools"),
        messages=body.get("messages"),
        cache_headers=cache_headers,
    )


def dump(tap: Tap) -> str:
    return "\n".join(
        [
            "=== system ===",
            json.dumps(tap.system, indent=2),
            "=== tools ===",
            json.dumps(tap.tools, indent=2),
            "=== messages ===",
            json.dumps(tap.messages, indent=2),
            "=== cache-related headers ===",
            json.dumps(tap.cache_headers, indent=2),
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Dump one LLM agent-turn request, then forward it."
    )
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--upstream", required=True)
    args = parser.parse_args()
    listen(args.port, args.upstream)


if __name__ == "__main__":
    main()
