"""Local HTTP server for the serverless public demo."""

from __future__ import annotations

import importlib.util
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

HANDLER_PATH = Path(__file__).resolve().parent / "lambda" / "handler.py"
SPEC = importlib.util.spec_from_file_location("arxivlens_public_handler", HANDLER_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)
from src.arxivlens.public_search import get_index

get_index()


class PublicHandler(BaseHTTPRequestHandler):
    def _dispatch(self) -> None:
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length).decode("utf-8") if length else ""
        query = {key: values[-1] for key, values in parse_qs(parsed.query).items()}
        event = {
            "rawPath": unquote(parsed.path),
            "queryStringParameters": query or None,
            "body": body,
            "requestContext": {"http": {"method": self.command}},
        }
        result = MODULE.handler(event)
        payload = result.get("body") or ""
        self.send_response(int(result.get("statusCode") or 500))
        headers = dict(result.get("headers") or {})
        headers["Access-Control-Allow-Origin"] = "*"
        headers["Access-Control-Allow-Headers"] = "content-type"
        headers["Access-Control-Allow-Methods"] = "GET,POST,OPTIONS"
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload.encode("utf-8"))

    def do_GET(self) -> None:  # noqa: N802
        self._dispatch()

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch()

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._dispatch()

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        print("%s - %s" % (self.address_string(), format % args))


def main() -> None:
    host = "0.0.0.0"
    port = 8088
    server = ThreadingHTTPServer((host, port), PublicHandler)
    print(f"public api http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
