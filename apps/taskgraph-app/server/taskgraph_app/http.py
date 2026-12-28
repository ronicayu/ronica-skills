"""The HTTP handler (spec 7 of the standalone spec, section 8 of the session view spec): loopback, Host check, CSP, CSRF, one set of headers."""
from __future__ import annotations

import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from taskgraph_app.api import Api, problem
from taskgraph_app.pictures import PictureError
from taskgraph_app.sources import Project, Sources
from taskgraph_app.tgclient import TgClient, TgError

CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; style-src-attr 'unsafe-inline'; img-src 'self' data:; "
       "font-src 'self'; connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'")
GRAPH_CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; "
             "connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'")  # the page is one file with inline script and style
CSRF_META = re.compile(r'<meta name="tg-csrf" content="[^"]*"\s*/?>')
ASSET_TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2", ".json": "application/json"}
ASSET_NAME = re.compile(r"[A-Za-z0-9._-]+")
ANSWER_PATH = re.compile(r"/api/decisions/(\d+)/answer")
LOOPBACK = ("127.0.0.1", "::1", "::ffff:127.0.0.1")
APP_NAME = "taskgraph-app"
UNREADABLE = {"old": 503, "contract": 503, "missing": 503, "project": 502, "failed": 502, "timeout": 502}


def make_handler(web: Path, sources: Sources, client: TgClient, api: Api, app_version: str):
    class Handler(BaseHTTPRequestHandler):
        timeout = 15  # seconds a connection may sit idle: a client that stalls does not hold a thread for ever

        def send(self, body, content_type, status=200, extra=()):
            raw = body if isinstance(body, bytes) else body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            if not any(name.lower() == "cache-control" for name, _ in extra):  # one Cache-Control: an extra one replaces this
                self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for name, value in extra:
                self.send_header(name, value)
            self.end_headers()
            try:
                self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError):
                pass  # the browser left before the reply

        def send_json(self, payload, status=200):
            self.send(json.dumps(payload, ensure_ascii=False), "application/json; charset=utf-8", status)

        def unreadable(self, e: TgError):
            """A tg that cannot answer. The page gets a code and a sentence, never a path or a system text."""
            code = "tg_too_old" if e.kind in ("old", "contract", "missing") else "project_error" if e.kind == "project" else "store_unavailable"
            body = problem(UNREADABLE[e.kind], code, e.message)
            if e.kind == "project":  # the switcher stays usable
                if self.reading:
                    sources.note(self.reading, e.message)
                try:
                    body["projects"] = api.projects()
                except TgError:
                    pass
            self.send_json(body, UNREADABLE[e.kind])

        def allowed(self):
            if self.client_address[0] not in LOOPBACK:
                self.send_error(403)
            elif self.headers.get("Host") not in (f"127.0.0.1:{self.server.server_address[1]}", f"localhost:{self.server.server_address[1]}"):
                self.send_error(421)
            else:
                return True
            return False

        def project_of(self, query) -> Project | None:
            """The project that `?project=` names, or the first readable one. None, after a 404, for a project that no source lists."""
            wanted = (query.get("project") or [""])[0] or sources.default_project() or ""
            project = sources.get(wanted) if wanted else None
            if project is None:
                self.send_json(problem(404, "unknown_project", f"No project {wanted}." if wanted else "No project is listed."), 404)
            return project

        def guarded(self, fn):
            try:
                fn()
            except TgError as e:
                self.unreadable(e)

        def do_GET(self):
            if not self.allowed():
                return
            url = urlsplit(self.path)
            path, query = url.path, parse_qs(url.query)
            if path == "/":
                self.index()
            elif path.startswith("/assets/"):
                self.asset(path[len("/assets/"):])
            elif path == "/api/projects":
                self.guarded(lambda: self.send_json(api.projects()))
            elif path == "/version" and not query.get("project"):  # the probe of `tg serve` and of a second app: who answers here
                try:
                    project = sources.get(sources.default_project() or "")
                    token = client.version(sources.store(project), project.name).token if project else None
                except TgError:
                    token = None
                self.send_json({"app": APP_NAME, "version": token})
            elif path in ("/graph", "/version", "/data.json", "/details.json", "/api/decisions", "/api/live", "/api/settings", "/api/picture"):
                task = (query.get("task") or [""])[0]
                if task and not re.fullmatch(r"[0-9]+", task):  # str.isdigit() accepts "²" and int() then fails
                    return self.send_json({"error": "bad_task", "message": "task must be a number"}, 400)
                self.guarded(lambda: self.route(path, query, int(task) if task else None))
            else:
                self.send_error(404)

        reading = None

        def route(self, path, query, task):
            project = self.project_of(query)
            if project is None:
                return
            self.reading = project.name if project.config else None
            if project.error:  # the switcher stays usable: the body lists the projects
                return self.send_json(dict(problem(502, "project_error", project.error), projects=api.projects()), 502)
            if path == "/api/decisions":
                self.send_json(api.decisions(project, self.headers))
                sources.note(project.name, None)
            elif path == "/api/picture":
                try:
                    data, kind = api.picture(project, task or 0, (query.get("link") or [""])[0])
                except PictureError as e:
                    return self.send_json(problem(404, "no_picture", str(e)), 404)
                self.send(data, kind, extra=[("Cache-Control", "private, max-age=300")])
            elif path == "/api/live":
                self.send_json(api.live(project, task))
            elif path == "/api/settings":
                self.send_json(api.settings(project, self.headers))
            elif path == "/version":
                version = client.version(sources.store(project), project.name)
                self.send_json({"app": APP_NAME, "version": version.token})
            elif path == "/data.json":
                finished = (query.get("finished") or ["full"])[0]  # a page that cannot fill slim tasks in does not ask for them
                if finished not in ("full", "slim"):
                    return self.send_json({"error": "bad_finished", "message": "finished must be full or slim"}, 400)
                data, hint = api.graph(project, finished)
                self.send_json(dict(data, live=True, version=data.get("token"), store=dict(hint, project=project.name)))
            elif path == "/details.json":
                data, hint = api.graph(project, "details")
                if task is not None:  # one task: the reply for all of them is several MB in a large store
                    data = dict(data, details={key: value for key, value in data["details"].items() if key == str(task)})
                self.send_json(dict(data, store=dict(hint, project=project.name)))
            else:
                page, _ = client.page(sources.store(project), project.name)
                self.send(page, "text/html; charset=utf-8", extra=[("Content-Security-Policy", GRAPH_CSP), ("Referrer-Policy", "no-referrer")])

        def do_POST(self):
            if not self.allowed():
                return
            url = urlsplit(self.path)
            m = ANSWER_PATH.fullmatch(url.path)
            if not m and url.path != "/api/settings":
                self.send_error(404)
            elif "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
                self.send_json({"http_status": 411, "state": "refused", "message": "Chunked bodies are not accepted."}, 411)
            else:
                self.guarded(lambda: self.answer(int(m[1]) if m else None, parse_qs(url.query)))

        def answer(self, decision_id, query):  # without a decision, the POST changes a setting
            project = self.project_of(query)
            if project is None:
                length = self.headers.get("Content-Length") or "0"
                self.rfile.read(min(int(length), 64 * 1024) if length.isascii() and length.isdigit() else 0)  # drain: a close with unread data would reset the connection
                return
            if decision_id is None:
                status, payload = api.change_setting(project, self.headers, self.rfile.read)
            else:
                status, payload = api.answer(project, decision_id, self.headers, self.rfile.read)
            self.send_json(payload, status)

        def index(self):
            try:
                page = (web / "index.html").read_text(encoding="utf-8")
            except OSError as e:
                print(f"taskgraph-app: the UI bundle cannot be read: {e}", file=sys.stderr)
                return self.send("The UI bundle is missing. Reinstall the Taskgraph app.", "text/plain; charset=utf-8", 503)
            self.send(CSRF_META.sub(f'<meta name="tg-csrf" content="{api.csrf}">', page, count=1), "text/html; charset=utf-8", extra=[("Content-Security-Policy", CSP), ("Referrer-Policy", "no-referrer")])

        def asset(self, name):
            file = web / "assets" / name
            if not ASSET_NAME.fullmatch(name) or name.startswith(".") or ".." in name or not file.is_file():
                return self.send_error(404)
            self.send(file.read_bytes(), ASSET_TYPES.get(file.suffix, "application/octet-stream"), extra=[("Cache-Control", "public, max-age=31536000, immutable")])

        def log_message(self, *a):
            pass

    return Handler


class ThreadedServer(ThreadingHTTPServer):
    # "All projects" asks for every project at once; the default of 5 waiting connections resets the rest.
    request_queue_size = 128
    daemon_threads = True
