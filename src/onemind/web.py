"""`onemind web`: your facts, tasks and notes in a browser. Runs while the terminal is open, on this computer only, behind a random key."""
from __future__ import annotations

import contextlib
import datetime as dt
import hmac
import json
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from urllib.parse import parse_qs, urlsplit

from . import facts
from .brain import Brain
from .notes import inboxed
from .store import Conflict, Home, key, write
from .sync import soon

CHANGED = "This changed meanwhile; nothing was saved"


def _overview(brain: Brain) -> dict:
    private, retired, hidden = brain.home.unlocked(), brain.notes.retired(), brain.notes.hidden()
    rows = brain.notes.seen().values()
    return {
        "unlocked": private, "today": dt.date.today().isoformat(),
        "facts": sorted((c | {"group": key(c["subject"]), "slot": key(c["key"])} for c in brain._facts()), key=lambda c: (c["group"], c["slot"])),
        "due": [c["id"] for c in facts.agenda(brain.home, private)],
        "notes": [{"name": n.id, "title": n.title, "updated": n.updated, "retired": n.id in retired, "private": n.id in hidden,
                   "inbox": inboxed(n.id)} for n in sorted(rows, key=lambda n: (n.updated, n.id), reverse=True)],
        "hidden": len(brain.notes.all()) - len(rows)}


def _post(brain: Brain, path: str, body: dict):
    if path == "/api/capture":
        return {"name": brain.capture(str(body["text"]), f"browser, {dt.date.today()}")}
    if path == "/api/archive":
        if body["name"] not in brain.notes.seen():  # exactly this note, not one that took over its name
            raise Conflict(CHANGED)
        return {"name": brain.notes.archive(str(body["name"])).id}
    if path == "/api/fact":  # the person at the keyboard is the source
        with brain.home.lock():
            if body.get("id"):
                old = next((c for c in brain._facts() if c["id"] == body["id"]), None)
                if not old:  # the page is older than the memory
                    raise Conflict(CHANGED)
                body = body | {k: old.get(k) for k in ("subject", "key", "private")}
            return facts.record(brain.home, body["subject"], body["key"], body["value"], "user", f"browser, {dt.date.today()}",
                                task=body.get("task"), due=body.get("due"), private=bool(body.get("private")), typed=True,
                                withdrawn=bool(body.get("withdrawn")))
    raise KeyError(path)


def handler(brain: Brain, token: str):
    page, font = ((files("onemind") / name).read_bytes() for name in ("web.html", "geist.woff"))
    lock = threading.Lock()  # the index is one SQLite connection

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def _send(self, status: int, data: bytes, type: str = "application/json") -> None:
            self.send_response(status)
            for name, value in (("Content-Type", f"{type}; charset=utf-8"), ("Content-Length", str(len(data))),
                                ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
                                ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                                 "connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")):
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        def _answer(self, body: dict | None) -> None:
            url = urlsplit(self.path)
            port = self.server.server_address[1]
            if self.headers.get("Host") not in {f"127.0.0.1:{port}", f"localhost:{port}"}:  # DNS rebinding
                return self._send(403, b"{}")
            if body is None and url.path == "/":  # the page holds no data; the key is in the address after #, which is never sent
                return self._send(200, page, "text/html")
            if body is None and url.path == "/geist.woff":
                return self._send(200, font, "font/woff")
            if not hmac.compare_digest(self.headers.get("X-Key", "").encode(), token.encode()):
                return self._send(401, b"{}")
            query = {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                with lock:
                    if body is not None:
                        result = _post(brain, url.path, body)
                        soon(brain.home)
                    elif url.path == "/api/overview":
                        result = _overview(brain)
                    elif url.path == "/api/search":
                        result = brain.search(query.get("q", ""), 20, "history" in query)
                    elif url.path == "/api/brief":
                        result = {"text": brain.brief(query["subject"])}
                    elif url.path == "/api/note":
                        result = brain.read(query["name"])
                    else:
                        return self._send(404, b"{}")
                self._send(200, json.dumps(result, ensure_ascii=False).encode())
            except (ValueError, KeyError, TypeError, OSError) as error:
                self._send(400, json.dumps({"error": str(error.args[0] if error.args else error)}, ensure_ascii=False).encode())

        def do_GET(self):
            self._answer(None)

        def do_POST(self):
            try:
                size = int(self.headers.get("Content-Length", ""))
                data = self.rfile.read(max(0, min(size, 20_000_000)))  # all of it: a browser hears no answer while it is still sending
                body = json.loads(data) if size <= 1_000_000 else None
            except ValueError:
                body = None
            self._answer(body) if isinstance(body, dict) else self._send(400, b'{"error": "Nothing was saved: this cannot be read or is longer than 1 MB"}')

    return Handler


def start(home: Home) -> tuple[ThreadingHTTPServer, str]:
    token = secrets.token_urlsafe(24)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler(Brain(home), token))
    return server, f"http://127.0.0.1:{server.server_address[1]}/#{token}"


def run(home: Home) -> None:
    server, address = start(home)
    print(f"{address}\nPress Ctrl+C to stop.")
    # Through a file only this user can read: other users of the computer see the address a program is started with.
    door = home.state / "open.html"
    write(door, f'<!doctype html><meta http-equiv="refresh" content="0;url={address}">'.encode())
    webbrowser.open(door.as_uri())
    try:
        with contextlib.suppress(KeyboardInterrupt):
            server.serve_forever()
    finally:
        door.unlink(missing_ok=True)
