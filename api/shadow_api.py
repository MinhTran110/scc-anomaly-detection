"""Read-only HTTP view of isolated Bytewax shadow output."""
from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from streaming.shadow_store import ShadowObservationStore

HOST = os.getenv("SHADOW_API_HOST", "127.0.0.1")
PORT = int(os.getenv("SHADOW_API_PORT", "8002"))
STORE = ShadowObservationStore(os.getenv("BYTEWAX_STORE_PATH", "/var/lib/bytewax/output/shadow.sqlite3"))


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path != "/api/v1/shadow/observations":
            self.send_error(404)
            return
        query = parse_qs(parsed.query)
        final = query.get("finalized", [None])[0]
        finalized = None if final in (None, "all") else final.lower() == "true"
        body = json.dumps({
            "data": STORE.latest(finalized=finalized, limit=min(int(query.get("limit", [500])[0]), 2000)),
            "meta": {"source": "bytewax_shadow", "official_baseline": "sql", "read_only": True},
            "errors": [],
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        print(f"[shadow-api] {self.address_string()} - {fmt % args}")


if __name__ == "__main__":
    print(f"Bytewax shadow API listening on http://{HOST}:{PORT}")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
