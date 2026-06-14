#!/usr/bin/env python3
"""Local dev server for the Portfolio Intelligence Brief UI.

Serves the static files AND proxies the Claude API call so the ANTHROPIC_API_KEY
stays server-side (read from the environment / .env) and never reaches the browser.

    python serve.py            # then open http://127.0.0.1:8000/ui.html

The browser posts the request body to /api/anthropic; this server injects the key
and forwards it to api.anthropic.com. Binds to localhost only and refuses to serve
dotfiles (so .env is never exposed over HTTP).
"""

from __future__ import annotations

import http.server
import json
import os
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
API_URL = "https://api.anthropic.com/v1/messages"
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8000"))


def get_api_key() -> str | None:
    """Prefer the environment; fall back to parsing .env (works without python-dotenv)."""
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key:
        return key.strip()
    try:
        from dotenv import dotenv_values

        return (dotenv_values(os.path.join(HERE, ".env")).get("ANTHROPIC_API_KEY") or "").strip() or None
    except Exception:
        pass
    env_path = os.path.join(HERE, ".env")
    if os.path.exists(env_path):
        for line in open(env_path):
            line = line.strip()
            if line.startswith("ANTHROPIC_API_KEY="):
                return line.split("=", 1)[1].strip() or None
    return None


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=HERE, **kw)

    def _json(self, status: int, obj: dict) -> None:
        payload = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self) -> None:
        if self.path.rstrip("/") != "/api/anthropic":
            self._json(404, {"error": "not found"})
            return
        key = get_api_key()
        if not key:
            self._json(500, {"error": "ANTHROPIC_API_KEY not set on the server (.env)."})
            return
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        req = urllib.request.Request(
            API_URL,
            data=body,
            method="POST",
            headers={
                "content-type": "application/json",
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
            },
        )
        try:
            with urllib.request.urlopen(req) as r:
                data, status = r.read(), r.status
        except urllib.error.HTTPError as e:  # forward Anthropic's error body verbatim
            data, status = e.read(), e.code
        except Exception as e:  # network/DNS/etc.
            self._json(502, {"error": f"upstream request failed: {e}"})
            return
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        # Never serve dotfiles (.env, .git, ...), even though we're bound to localhost.
        if any(part.startswith(".") for part in self.path.split("?")[0].split("/") if part):
            self._json(404, {"error": "not found"})
            return
        super().do_GET()


if __name__ == "__main__":
    key_present = "yes" if get_api_key() else "NO — set it in .env"
    httpd = http.server.ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Serving http://{HOST}:{PORT}/ui.html   (ANTHROPIC_API_KEY present: {key_present})")
    print("Ctrl-C to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped.")
