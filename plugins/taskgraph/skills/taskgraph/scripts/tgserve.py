"""The local HTTP server of `tg serve`: the live graph page, its data and its version. Live and Decisions are in the Taskgraph app."""
from __future__ import annotations

import json
import queue
import threading
import urllib.request
from concurrent.futures import Future
from http.server import BaseHTTPRequestHandler
from typing import Any, Callable
from urllib.parse import urlsplit

PAGE_CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; "
            "connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'")  # the page is one file with inline script and style


class StoreThread:
    """Owns the one store connection. A SQLite connection stays on its thread, and data_version only moves on a long-lived one."""

    def __init__(self, store):
        self.store = store
        self.jobs: queue.Queue = queue.Queue()
        self.ready = threading.Event()
        self.failure: Exception | None = None
        threading.Thread(target=self.loop, daemon=True).start()
        self.ready.wait()
        if self.failure:
            raise self.failure

    def loop(self):
        try:
            conn = self.store.connect(mode="read")
        except Exception as e:
            self.failure = e
            self.ready.set()
            return
        self.ready.set()
        while True:
            fn, future = self.jobs.get()
            try:
                future.set_result(fn(conn))
            except Exception as e:
                future.set_exception(e)

    def call(self, fn):
        future: Future = Future()
        self.jobs.put((fn, future))
        return future.result()


def make_handler(store, payload: Callable[[Any], dict], render: Callable[[dict], str]) -> type[BaseHTTPRequestHandler]:
    """`payload(conn)` reads the plan, `render(payload)` makes the page of it."""
    db = StoreThread(store)
    identity = {"app": "taskgraph", "db": store.path()}

    def data() -> dict:
        return db.call(lambda conn: dict(payload(conn), live=True, version=store.version(conn)))

    class Handler(BaseHTTPRequestHandler):
        timeout = 15  # seconds a connection may sit idle: a client that stalls does not hold a thread for ever

        def send(self, body: str, content_type: str, extra=()):
            raw = body.encode("utf-8")
            self.send_response(200)
            for name, value in (("Content-Type", content_type), ("Content-Length", str(len(raw))), ("Cache-Control", "no-store"),
                                ("X-Content-Type-Options", "nosniff"), *extra):
                self.send_header(name, value)
            self.end_headers()
            try:
                self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError):
                pass  # the browser left before the reply

        def send_json(self, body: dict):
            self.send(json.dumps(body, ensure_ascii=False), "application/json; charset=utf-8")

        def do_GET(self):
            port = self.server.server_address[1]
            if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):  # another site's name that points here
                return self.send_error(421)
            path = urlsplit(self.path).path
            if path == "/":
                self.send(render(data()), "text/html; charset=utf-8", extra=(("Content-Security-Policy", PAGE_CSP), ("Referrer-Policy", "no-referrer")))
            elif path == "/version":
                self.send_json(dict(identity, version=db.call(store.version)))
            elif path == "/data.json":
                self.send_json(data())
            else:
                self.send_error(404)

        def log_message(self, *a):
            pass

    return Handler


def probe(url: str) -> dict:
    """What the server at `url` says it is, or {} when nothing there answers as one of ours."""
    try:
        with urllib.request.urlopen(url + "version", timeout=1) as r:
            found = json.load(r)
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}
