"""The API of the app, from the HTTP side, against the plugin's own tg.py."""
import http.client
import json
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from conftest import APP, FAKE_TG, PLUGIN_TG, RUN_PY, TG_FOR_TESTS, FakeTg

HERE = Path(__file__).resolve().parent
ENTRY = APP / "server" / "taskgraph-app"
LOGIN = "owner@example.com"
PROOF = "proof-0123456789"
ORIGIN = "https://gate.example.ts.net"
IDENTITY = {"X-Page-Gate-Login": LOGIN, "X-Page-Gate-Proof": PROOF}
YESTERDAY = (datetime.now(timezone.utc) - timedelta(days=1)).date().isoformat()  # an answer stays in the history for 30 days
OPTIONS = [{"key": "A", "label": "先迁移，再发布", "detail": "晚一天"}, {"key": "B", "label": "先发布", "detail": "下周迁移"}]


def stamp(delta):
    return (datetime.now(timezone.utc) + delta).isoformat()


class World:
    def __init__(self, tmp_path):
        self.db = tmp_path / "t.db"
        self.home = tmp_path / "home"
        self.providers = self.home / ".taskgraph" / "providers"
        self.state = tmp_path / "state"
        for folder in (self.providers, self.state):
            folder.mkdir(parents=True)
        self.work = tmp_path / "work"
        self.work.mkdir()
        self.provider(mode="ok")
        self.handler()
        self.serve_toml()

    def tg(self, *args, project="demo"):
        done = subprocess.run([sys.executable, str(PLUGIN_TG), "--db", str(self.db), "--project", project, "--json", *args], capture_output=True, text=True,
                              env={**os.environ, "TASKGRAPH_CONFIG": ""})
        assert done.returncode == 0, done.stderr
        return json.loads(done.stdout) if done.stdout.strip() else None

    def provider(self, **config):
        (self.state / "provider.json").write_text(json.dumps(config))

    def handler(self, **config):
        (self.state / "handler.json").write_text(json.dumps(config))

    def register(self, project="demo", handler=True, sessions=None, decide=None, **more):
        data = {
            **more,
            "version": 1, "project": project, "cwd": str(self.work),
            "sessions": sessions or [sys.executable, str(HERE / "fake_provider.py"), str(self.state)],
            "written_by": "tests",
        }
        if handler:
            data["decide"] = decide or [sys.executable, str(HERE / "fake_handler.py"), str(self.state)]
        path = self.providers / f"{project}.json"
        path.write_text(json.dumps(data))
        path.chmod(0o600)

    def serve_toml(self, deciders=(LOGIN,), origin=ORIGIN, trust=False, local_login=None):
        """serve.toml always names the default store. trust is trust_localhost: False (the default here, so a test does not depend on
        the accounts of the machine), True, or None to leave it out."""
        text = f'[app]\ndefault_db = "{self.db}"\n[serve]\n'
        if origin:
            text += f'origin = "{origin}"\n'
        if trust is not None:
            text += f"trust_localhost = {'true' if trust else 'false'}\n"
        if local_login:
            text += f'local_login = "{local_login}"\n'
        (self.home / ".taskgraph" / "serve.toml").write_text(text + f'\n[deciders]\noperator = {json.dumps(list(deciders))}\n')

    def gate(self, deciders=(LOGIN,), origin=ORIGIN, **trust):
        folder = self.home / ".taskgraph"
        (folder / "gate-proof").write_text(PROOF + "\n")
        (folder / "gate-proof").chmod(0o600)
        self.serve_toml(deciders, origin, **trust)

    def calls(self, name):
        path = self.state / name
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def decision(self, title, *, options=OPTIONS, blocks=0, chain=0, **meta):
        meta = {"decider": "operator", **({"options": options} if options else {}), **meta}
        made = self.tg("add", title, "--type", "decision", "--meta", *[f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in meta.items()])["id"]
        for n in range(blocks):
            last = self.tg("add", f"Waits {made} #{n}", "--depends", str(made))["id"]
            for m in range(chain):
                last = self.tg("add", f"Then {last} #{m}", "--depends", str(last))["id"]
        return made

    def row(self, task, status, body, by="operator", summary=""):
        self.tg("result", "add", str(task), "--kind", "decision", "--status", status, "--by", by, "--body", body, "--summary", summary or status)


class Server:
    def __init__(self, world, proc, port):
        self.world, self.proc, self.port = world, proc, port
        self._csrf = None

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            res = conn.getresponse()
            return res.status, {k.lower(): v for k, v in res.getheaders()}, res.read().decode("utf-8")
        finally:
            conn.close()

    def get(self, path, headers=None):
        status, head, text = self.request("GET", path, headers=headers)
        return status, head, json.loads(text) if "json" in head.get("content-type", "") else text

    @property
    def csrf(self):
        if self._csrf is None:
            self._csrf = re.search(r'name="tg-csrf" content="([^"]+)"', self.request("GET", "/")[2])[1]
        return self._csrf

    def post(self, target, body, *, identity=True, origin=ORIGIN, csrf=True, content_type="application/json", headers=None, project="demo"):
        head = {"Content-Type": content_type, **(IDENTITY if identity else {}), **({"Origin": origin} if origin else {}), **({"X-Taskgraph-CSRF": csrf if isinstance(csrf, str) else self.csrf} if csrf else {}), **(headers or {})}
        data = body if isinstance(body, (bytes, str)) else json.dumps(body, ensure_ascii=False)
        path = target if isinstance(target, str) else f"decisions/{target}/answer"
        status, _, text = self.request("POST", f"/api/{path}?project={project}", data.encode() if isinstance(data, str) else data, head)
        return status, json.loads(text)


def start(env, *flags):
    proc = subprocess.Popen([sys.executable, str(ENTRY), "--port", "0", "--rescan", "0", "--version-ttl", "0", "--projects-ttl", "0", *flags], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
    url = proc.stdout.readline().strip()
    return proc, int(re.search(r":(\d+)/", url)[1])


def stop(proc):
    proc.terminate()
    return proc.communicate(timeout=5)[1]


APP_OWN_CLAUDE_DIR = "/the/app/own"  # the app of the `server` fixture runs under it; no command of a project may get it


def app_env(home, providers, **more):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TASKGRAPH_", "CLAUDE_", "GH_", "GITHUB_"))}
    return {**env, "HOME": str(home), "TASKGRAPH_PROVIDERS": str(providers), "TASKGRAPH_TG": str(TG_FOR_TESTS), "TASKGRAPH_PROVIDER_TIMEOUT": "1.5",
            "TASKGRAPH_HANDLER_TIMEOUT": "1.5", **more}


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setenv("TASKGRAPH_TODAY", "2026-10-13")  # the app does not pass it on; only the writes of the tests see it


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


@pytest.fixture
def server(world):
    world.tg("add", "Seed")
    proc, port = start(app_env(world.home, world.providers, CLAUDE_CONFIG_DIR=APP_OWN_CLAUDE_DIR))
    yield Server(world, proc, port)
    stop(proc)


@pytest.fixture
def fake_server(tmp_path):
    """The app on a scripted tg: tests/fake_tg.py prints what the test says, and every call is logged."""
    world = World(tmp_path)
    fake = FakeTg(tmp_path / "fake-tg")
    (world.db).write_text("")
    fake.set(version={"project": "demo"}, commands={"projects": [{"project": "demo", "backend": "sqlite"}]})
    proc, port = start(app_env(world.home, world.providers, TASKGRAPH_TG=str(FAKE_TG), FAKE_TG_STATE=str(fake.folder), TASKGRAPH_APP_TEST_ENV="FAKE_TG_STATE"))
    yield Server(world, proc, port), world, fake
    stop(proc)


# ---------------------------------------------------------------- routes and headers


def test_index_has_csp_and_a_csrf_token(server):
    status, head, page = server.get("/")
    assert status == 200 and head["content-type"].startswith("text/html")
    assert "default-src 'none'" in head["content-security-policy"] and "script-src 'self'" in head["content-security-policy"]
    assert head["cache-control"] == "no-store"
    token = re.search(r'<meta name="tg-csrf" content="([^"]+)">', page)[1]
    assert len(token) >= 32
    assert server.get("/")[2].count(token) == 1


def test_assets_are_cached_and_names_are_strict(server):
    page = server.get("/")[2]
    name = re.search(r'assets/([A-Za-z0-9._-]+\.js)', page)[1]
    status, head, body = server.get(f"/assets/{name}")
    assert status == 200 and head["content-type"].startswith("text/javascript")
    assert head["cache-control"] == "public, max-age=31536000, immutable"
    for bad in ("/assets/../tg.py", "/assets/..%2Ftg.py", "/assets/%2e%2e/tg.py", "/assets/.hidden", "/assets/nope.js", "/assets/a/b.js", "/assets/..", "/assets/"):
        assert server.request("GET", bad)[0] == 404, bad


def test_graph_moved_and_data_stay(server, world):
    status, head, page = server.get("/graph?project=demo")
    assert status == 200 and '"live": true' in page and "default-src 'none'" in head["content-security-policy"]
    assert {n["title"] for n in server.get("/data.json?project=demo")[2]["nodes"]} == {"Seed"}
    assert server.get("/version?project=demo")[2]["app"] == "taskgraph-app"


def test_every_route_checks_the_host(server):
    for method, path in [("GET", "/"), ("GET", "/graph"), ("GET", "/version"), ("GET", "/data.json"), ("GET", "/api/projects"), ("GET", "/api/live"), ("GET", "/api/decisions"), ("GET", "/assets/x.js"), ("POST", "/api/decisions/1/answer")]:
        for host in ("evil.example", f"127.0.0.1:{server.port + 1}", "127.0.0.1", f"evil.example:{server.port}"):
            assert server.request(method, path, headers={"Host": host})[0] == 421, (method, path, host)
    assert server.request("GET", "/version?project=demo", headers={"Host": f"localhost:{server.port}"})[0] == 200


def test_options_and_unknown_methods_are_not_answered(server):
    assert server.request("OPTIONS", "/api/decisions/1/answer", headers={"Origin": ORIGIN, "Access-Control-Request-Method": "POST"})[0] >= 400
    assert server.request("PUT", "/api/live")[0] >= 400
    assert server.request("POST", "/api/live", body=b"{}")[0] == 404
    assert "access-control-allow-origin" not in server.request("GET", "/api/live")[1]


# ---------------------------------------------------------------- the provider


def test_live_passes_the_provider_reply_through(server, world):
    task = world.tg("add", "字幕编辑器 v2")["id"]
    world.tg("start", str(task))
    session = {"id": "a1", "role": "worker", "attempt": 2, "status": "busy", "tail": [{"at": "t", "kind": "text", "text": "hi"}]}
    world.provider(sessions={str(task): {"sessions": [session, {"id": "b2", "attempt": 1, "status": "idle"}]}}, manager={"online": True, "last_drain": "2026-12-02T09:18:00Z"})
    world.register()
    status, _, live = server.get("/api/live?project=demo")
    assert status == 200 and live["provider"] == "ok" and live["error"] is None and live["at"] == "2026-12-02T08:11:04Z"
    assert [t["id"] for t in live["tasks"]] == [task]
    entry = live["tasks"][0]
    assert entry["title"] == "字幕编辑器 v2" and entry["attempt"] == 2 and entry["sessions"][0] == session
    assert live["manager"] == {"online": True, "last_drain": "2026-12-02T09:18:00Z"}
    request = world.calls("provider-calls.jsonl")[0]
    assert request["request"] == {"version": 1, "tasks": [task], "tail": 40, "max_chars": 600} and request["cwd"] == str(world.work.resolve())


def test_live_task_parameter_and_bad_value(server, world):
    plain = world.tg("add", "Not started")["id"]
    world.register()
    live = server.get(f"/api/live?project=demo&task={plain}")[2]
    assert [t["id"] for t in live["tasks"]] == [plain]
    assert world.calls("provider-calls.jsonl")[0]["request"]["tasks"] == [plain]
    assert server.get("/api/live?project=demo&task=abc")[0] == 400
    assert server.get("/api/live?project=demo&task=999")[2]["tasks"] == []


def test_live_only_lists_tasks_in_progress(server, world):
    a = world.tg("add", "A")["id"]
    world.tg("add", "B")
    world.tg("start", str(a))
    world.register()
    assert [t["id"] for t in server.get("/api/live?project=demo")[2]["tasks"]] == [a]


def test_live_provider_missing(server, world):
    a = world.tg("add", "A")["id"]
    world.tg("start", str(a))
    live = server.get("/api/live?project=demo")[2]
    assert live["provider"] == "none" and live["error"] == "no session provider for demo"
    assert live["tasks"] == [{"id": a, "title": "A", "attempt": None, "sessions": []}]


def test_registration_with_a_missing_command_is_ignored(server, world):
    world.register(sessions=["/no/such/provider", "session"])
    assert server.get("/api/live?project=demo")[2]["provider"] == "none"
    (world.providers / "bad.json").write_text("{not json")
    (world.providers / "other.json").write_text(json.dumps({"version": 2, "project": "x", "sessions": [sys.executable]}))
    assert server.get("/api/live?project=demo")[2]["provider"] == "none"


@pytest.mark.parametrize("config,message", [
    ({"mode": "exit1"}, "provider failed: boom: the provider broke"),
    ({"mode": "refuse"}, "provider failed: refused: no such task"),
    ({"mode": "badjson"}, "provider failed: invalid JSON"),
    ({"sleep": 3}, "provider failed: timed out after 1.5 s"),
])
def test_live_provider_failures(server, world, config, message):
    a = world.tg("add", "A")["id"]
    world.tg("start", str(a))
    world.provider(**config)
    world.register()
    live = server.get("/api/live?project=demo")[2]
    assert live["provider"] == "failed" and live["error"] == message
    assert live["tasks"] == [{"id": a, "title": "A", "attempt": None, "sessions": []}]


def test_provider_runs_with_a_minimal_environment(server, world):
    world.register()
    server.get("/api/live?project=demo")
    names = set(world.calls("provider-calls.jsonl")[0]["env"])
    assert {"PATH", "HOME", "TASKGRAPH_DB"} <= names
    assert "TASKGRAPH_PROVIDERS" not in names and "TASKGRAPH_PROVIDER_TIMEOUT" not in names and "TASKGRAPH_TODAY" not in names


def claude_dir_script(folder: Path, reply: dict) -> tuple[list, Path]:
    """A command that records its CLAUDE_CONFIG_DIR (null when it has none) and prints `reply`."""
    marker, script = folder / "claude-dir.json", folder / "claude_dir.py"
    script.write_text(f"import os, json\nopen({str(marker)!r}, 'w').write(json.dumps(os.environ.get('CLAUDE_CONFIG_DIR')))\nprint({json.dumps(reply)!r})\n")
    return [sys.executable, str(script)], marker


def test_the_provider_and_the_handler_get_the_claude_config_dir_of_the_registration_not_of_the_app(server, world, ready):
    sessions, seen_by_provider = claude_dir_script(world.work, {"version": 1, "tasks": {}})
    (world.work / "h").mkdir()
    decide, seen_by_handler = claude_dir_script(world.work / "h", {"state": "recorded"})
    world.register(sessions=sessions, decide=decide, claude_config_dir="/home/me/.claude-b")
    assert server.get("/api/live?project=demo")[2]["provider"] == "ok"
    assert json.loads(seen_by_provider.read_text()) == "/home/me/.claude-b"
    assert server.post(ready, {"choice": "A"})[0] == 200
    assert json.loads(seen_by_handler.read_text()) == "/home/me/.claude-b"


@pytest.mark.parametrize("value", [None, "relative/dir", 7])
def test_without_a_usable_claude_config_dir_the_commands_get_none(server, world, value):
    sessions, seen = claude_dir_script(world.work, {"version": 1, "tasks": {}})
    world.register(sessions=sessions, **({} if value is None else {"claude_config_dir": value}))
    assert server.get("/api/live?project=demo")[2]["provider"] == "ok"
    assert json.loads(seen.read_text()) is None


def test_provider_reply_is_cached_for_a_moment(server, world):
    world.register()
    first = server.get("/api/live?project=demo")[2]
    second = server.get("/api/live?project=demo")[2]
    assert first == second and len(world.calls("provider-calls.jsonl")) == 1
    a = world.tg("add", "A")["id"]
    server.get(f"/api/live?project=demo&task={a}")
    assert len(world.calls("provider-calls.jsonl")) == 2


def test_provider_runs_once_at_a_time_per_project(server, world):
    a, b = world.tg("add", "A")["id"], world.tg("add", "B")["id"]
    world.provider(sleep=0.6)
    world.register()
    threads = [threading.Thread(target=server.get, args=(f"/api/live?project=demo&task={t}",)) for t in (a, b)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    first, second = sorted(world.calls("provider-calls.jsonl"), key=lambda c: c["start"])
    assert len(world.calls("provider-calls.jsonl")) == 2 and second["start"] >= first["end"] - 0.01


def test_a_waiting_poll_reuses_the_running_call(server, world):
    world.provider(sleep=0.6)
    world.register()
    results = []
    threads = [threading.Thread(target=lambda: results.append(server.get("/api/live?project=demo")[2])) for _ in range(3)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(world.calls("provider-calls.jsonl")) == 1 and all(r["provider"] == "ok" for r in results)


def test_the_graph_is_slim_and_its_details_are_their_own_reply(server, world):
    old = world.tg("add", "Old", "--notes", "Long story", "--meta", "owner=ann", "repo=x/y")["id"]
    world.tg("done", str(old))
    status, head, full = server.get("/data.json?project=demo")  # what a page from before this version asks for
    node = next(n for n in full["nodes"] if n["id"] == old)
    assert node["notes"] == "Long story" and node["meta"]["repo"] == "x/y" and "slim" not in node
    assert server.get("/data.json?project=demo&finished=full")[2]["nodes"] == full["nodes"]
    status, head, body = server.get("/data.json?project=demo&finished=details")
    assert status == 400 and body["error"] == "bad_finished"
    status, head, data = server.get("/data.json?project=demo&finished=slim")
    node = next(n for n in data["nodes"] if n["id"] == old)
    assert node["slim"] is True and node["notes"] == "" and node["meta"] == {"owner": "ann"}
    assert "Long story" not in server.get("/graph?project=demo")[2]
    status, head, details = server.get("/details.json?project=demo")
    assert status == 200 and head["content-type"].startswith("application/json") and head["cache-control"] == "no-store"
    assert details["details"] == {str(old): {"notes": "Long story", "meta": {"owner": "ann", "repo": "x/y"}}}
    assert details["token"] == data["version"] and details["store"]["project"] == "demo"
    assert server.get(f"/details.json?project=demo&task={old}")[2]["details"] == details["details"]
    assert server.get("/details.json?project=demo&task=999")[2]["details"] == {}
    assert server.get("/details.json?project=demo&task=x")[0] == 400
    assert server.get("/details.json?project=nope")[0] == 404
    assert server.request("GET", "/details.json?project=demo", headers={"Host": "evil.example"})[0] == 421


def test_details_and_slim_data_are_cached_apart_by_token(fake_server):
    server, world, fake = fake_server
    fake.update(commands={"graph-data:details": {"contract": 1, "token": "s:1", "details": {"1": {"notes": "n", "meta": {}}}}})
    for _ in range(2):
        assert server.get("/data.json?project=demo&finished=slim")[2]["nodes"] == []
        assert server.get("/details.json?project=demo")[2]["details"]["1"]["notes"] == "n"
        assert server.get("/graph?project=demo")[0] == 200
    argv = [c["argv"] for c in fake.calls() if c["command"] in ("graph", "graph-data")]
    assert [[a for a in call if a.startswith("--finished")] for call in argv] == [["--finished=slim"], ["--finished=details"], ["--finished=slim"]]


def test_details_wait_for_the_reply_of_the_current_token(fake_server):
    server, world, fake = fake_server
    reply = lambda token, note: {"contract": 1, "token": token, "details": {"1": {"notes": note, "meta": {}}}}
    fake.update(commands={"graph-data:details": reply("s:1", "old")})
    server.get("/details.json?project=demo")
    fake.update(version={"token": "s:2"}, sleep={"graph-data": 1.5}, commands={"graph-data:details": reply("s:2", "new")})
    assert server.get("/details.json?project=demo")[2]["details"]["1"]["notes"] == "new"


def test_details_of_an_older_token_are_never_served(fake_server):
    server, world, fake = fake_server
    fake.update(commands={"graph-data:details": {"contract": 1, "token": "s:1", "details": {"1": {"notes": "old", "meta": {}}}}})
    assert server.get("/details.json?project=demo")[0] == 200
    fake.update(version={"token": "s:2"}, exit={"graph-data": 1})
    status, _, body = server.get("/details.json?project=demo")
    assert status == 502 and body["error"] == "store_unavailable" and "details" not in body


def test_a_slow_provider_does_not_delay_the_graph(server, world):
    world.provider(sleep=1.2)
    world.register()
    slow = threading.Thread(target=server.get, args=("/api/live?project=demo",))
    slow.start()
    time.sleep(0.2)
    began = time.time()
    server.get("/version?project=demo")
    server.get("/data.json?project=demo")
    assert time.time() - began < 0.8
    slow.join()


# ---------------------------------------------------------------- decision cards


def test_card_fields(server, world):
    task = world.tg("add", "Fix subtitles")["id"]
    d = world.decision("发布 v2.3 前，要不要先迁移旧的字幕数据？", recommended="A", default="B", long_term="A，因为……", due_at="2026-11-01T08:40:00+08:00",
                       asked_by={"session": "manager", "task": task, "ask": 91}, context="Worker asked.", evidence=[{"label": "x.ts:88", "ref": "src/x.ts"}, {"nope": 1}])
    world.tg("dep", "add", str(task), str(d))
    world.register()
    world.gate()
    status, _, data = server.get("/api/decisions?project=demo", headers=IDENTITY)
    assert status == 200 and data["project"] == "demo" and data["needs_replan"] == [] and data["history"] == []
    card = data["open"][0]
    assert card["id"] == d and card["state"] == "open" and card["lang"] == "zh-CN"
    assert card["options"] == OPTIONS and card["recommended"] == "A" and card["default"] == "B" and card["long_term"] == "A，因为……"
    assert card["due_at"] == "2026-11-01T08:40:00+08:00" and card["urgency"] == "overdue" and card["context"] == "Worker asked."
    assert card["evidence"] == [{"label": "x.ts:88", "ref": "src/x.ts"}]
    assert card["blocks"] == [{"id": task, "title": "Fix subtitles"}] and card["blocks_open"] == 1
    assert card["asked_by"]["ask"] == 91 and "at" in card["asked_by"] and card["decider"] == "operator"
    assert data["manager"] == {"online": None, "last_drain": None}


def test_decide_by_day_ends_that_day_and_urgency_levels(server, world):
    far = world.decision("far", decide_by="2099-01-01")
    soon = world.decision("soon", due_at=stamp(timedelta(hours=5)))
    later = world.decision("later", due_at=stamp(timedelta(hours=40)))
    none = world.decision("none")
    cards = {c["id"]: c for c in server.get("/api/decisions?project=demo")[2]["open"]}
    assert cards[far]["urgency"] == "later" and cards[far]["due_at"].startswith("2099-01-01T23:59:59")
    assert cards[soon]["urgency"] == "soon" and cards[later]["urgency"] == "later"
    assert cards[none]["urgency"] == "none" and cards[none]["due_at"] is None
    assert cards[none]["lang"] == "en"


def test_cards_sort_by_deadline_then_blocks(server, world):
    base = datetime.now(timezone.utc).replace(minute=5, second=0, microsecond=0) + timedelta(hours=30)
    late1 = world.decision("overdue 3h", due_at=stamp(-timedelta(hours=3)))
    late2 = world.decision("overdue 1h", due_at=stamp(-timedelta(hours=1)), blocks=3)
    soon = world.decision("in 5h", due_at=stamp(timedelta(hours=5)), blocks=1)
    tie_few = world.decision("same hour, one blocked", due_at=base.isoformat(), blocks=1)
    tie_many = world.decision("same hour, three blocked", due_at=(base + timedelta(minutes=30)).isoformat(), blocks=3)
    dated = world.decision("a date only", decide_by="2099-01-01")
    undated_few = world.decision("undated one", blocks=1)
    undated_many = world.decision("undated three", blocks=3)
    order = [c["id"] for c in server.get("/api/decisions?project=demo")[2]["open"]]
    assert order == [late1, late2, soon, tie_many, tie_few, dated, undated_many, undated_few]


def test_blocks_open_counts_two_levels_and_skips_done(server, world):
    d = world.decision("Q", blocks=2, chain=1)
    done = world.tg("add", "Finished", "--depends", str(d))["id"]
    world.tg("done", str(done))
    card = server.get("/api/decisions?project=demo")[2]["open"][0]
    assert card["blocks_open"] == 4 and len(card["blocks"]) == 4
    assert card["blocks"][0]["title"].startswith("Waits")


def test_decisions_of_other_projects_stay_out(server, world):
    world.decision("mine")
    world.tg("add", "theirs", "--type", "decision", "--meta", 'decider="operator"', project="other")
    assert [c["title"] for c in server.get("/api/decisions?project=demo")[2]["open"]] == ["mine"]
    assert [c["title"] for c in server.get("/api/decisions?project=other")[2]["open"]] == ["theirs"]
    assert [c["title"] for c in server.get("/api/decisions")[2]["open"]] == ["mine"]


def test_pending_and_closed_decisions_are_not_open(server, world):
    world.decision("pending", approval_state="pending")
    done = world.decision("done")
    world.tg("done", str(done))
    assert server.get("/api/decisions?project=demo")[2]["open"] == []


@pytest.mark.parametrize("setup,identity,reason", [
    ("none", True, "no_handler"),
    ("handler", False, "no_identity"),
    ("handler", True, "ok"),
    ("stranger", True, "not_allowed"),
    ("wrong_proof", True, "no_identity"),
])
def test_answerable_needs_handler_identity_and_decider(server, world, setup, identity, reason):
    world.decision("Q")
    if setup != "none":
        world.register()
    world.gate(deciders=("someone@else.example",) if setup == "stranger" else (LOGIN,))
    headers = dict(IDENTITY, **{"X-Page-Gate-Proof": "forged"} if setup == "wrong_proof" else {}) if identity else {}
    data = server.get("/api/decisions?project=demo", headers=headers)[2]
    assert data["answerable"] is (reason == "ok") and data["open"][0]["answerable"] is (reason == "ok")
    assert data["read_only"] == (None if reason == "ok" else reason) and data["open"][0]["read_only"] == data["read_only"]


def test_history_and_needs_replan(server, world):
    world.register()
    world.gate()
    now = stamp(timedelta(minutes=-5))
    a = world.decision("answered")
    world.row(a, "DECIDED", f"Choice: B\nLabel: 先发布\nNote: 下周三前\nVia: page\nAt: {now}", summary="B: 先发布")
    world.tg("done", str(a))
    b = world.decision("defaulted", default="A")
    world.row(b, "DEFAULTED", f"Choice: A\nVia: default\nAt: {now}", by="run.py")
    world.tg("done", str(b))
    c = world.decision("custom", blocks=2)
    world.row(c, "DECIDED", f"Choice: custom\nVia: page\nAt: {now}\nCustom:\n    first line\n    Answer: not a field\n  \n    last")
    world.tg("edit", str(c), "--meta", "needs_replan=true")
    world.tg("start", str(c))
    d = world.decision("overridden")
    world.row(d, "DECIDED", f"Choice: A\nVia: manager\nAt: {now}")
    world.row(d, "OVERRIDE", f"Choice: B\nVia: page\nAt: {now}")
    world.tg("done", str(d))
    old = world.decision("old")
    world.row(old, "DECIDED", f"Choice: A\nVia: page\nAt: {stamp(timedelta(days=-40))}")
    world.tg("done", str(old))
    data = server.get("/api/decisions?project=demo", headers=IDENTITY)[2]
    by_id = {h["id"]: h for h in data["history"]}
    assert set(by_id) == {a, b, c, d} and data["open"] == []
    assert by_id[a]["outcome"] == "answered" and by_id[a]["choice"] == "B" and by_id[a]["label"] == "先发布" and by_id[a]["note"] == "下周三前"
    assert by_id[a]["by_you"] is True and by_id[a]["via"] == "page" and by_id[a]["at"] == now
    assert by_id[b]["outcome"] == "defaulted" and by_id[b]["via"] == "default" and by_id[b]["by_you"] is False
    assert by_id[c]["outcome"] == "custom" and by_id[c]["custom"] == "first line\nAnswer: not a field\n\nlast" and by_id[c]["needs_replan"] is True
    assert len(by_id[c]["blocks"]) == 2 and by_id[c]["label"] is None
    assert by_id[d]["outcome"] == "overridden" and by_id[d]["choice"] == "A" and by_id[d]["override"]["choice"] == "B"
    assert data["needs_replan"] == [{"id": c, "title": "custom", "custom": by_id[c]["custom"], "answered_at": now, "blocks_open": 2}]
    anonymous = {h["id"]: h for h in server.get("/api/decisions?project=demo")[2]["history"]}
    assert anonymous[a]["by_you"] is False


def test_a_record_that_run_py_filed_for_itself_is_no_history_until_the_owner_overrides_it(server, world):
    d = world.decision("values in force")
    world.row(d, "DECIDED", f"Choice: A\nVia: run.py\nAt: {stamp(timedelta(minutes=-9))}", by="run.py")
    world.tg("done", str(d))
    data = server.get("/api/decisions?project=demo")[2]
    assert data["open"] == [] and data["history"] == []
    world.row(d, "OVERRIDE", f"Choice: B\nVia: page\nAt: {stamp(timedelta(minutes=-1))}")
    (row,) = server.get("/api/decisions?project=demo")[2]["history"]
    assert (row["id"], row["outcome"], row["override"]["choice"]) == (d, "overridden", "B")


def test_replanned_custom_answer_leaves_needs_replan(server, world):
    c = world.decision("custom")
    world.row(c, "DECIDED", f"Choice: custom\nVia: page\nAt: {stamp(timedelta(minutes=-9))}\nCustom:\n    text")
    world.tg("edit", str(c), "--meta", "needs_replan=true")
    world.tg("start", str(c))
    assert len(server.get("/api/decisions?project=demo")[2]["needs_replan"]) == 1
    world.row(c, "REPLANNED", f"At: {stamp(timedelta(minutes=-1))}", by="manager")
    world.tg("done", str(c))
    data = server.get("/api/decisions?project=demo")[2]
    assert data["needs_replan"] == [] and data["history"][0]["replanned_at"] is not None


def test_decided_row_without_done_is_not_open(server, world):
    d = world.decision("repairing")
    world.row(d, "DECIDED", f"Choice: A\nVia: page\nAt: {stamp(timedelta(minutes=-1))}")
    data = server.get("/api/decisions?project=demo")[2]
    assert data["open"] == [] and [h["id"] for h in data["history"]] == [d]


def test_manager_state_comes_from_the_last_provider_reply(server, world):
    world.provider(manager={"online": True, "last_drain": "2026-12-02T09:18:00Z"})
    world.register()
    server.get("/api/live?project=demo")
    assert server.get("/api/decisions?project=demo")[2]["manager"] == {"online": True, "last_drain": "2026-12-02T09:18:00Z"}


# ---------------------------------------------------------------- answering


@pytest.fixture
def ready(server, world):
    world.register()
    world.gate()
    return world.decision("Q", recommended="A", default="B")


def test_answer_without_page_gate_names_the_command(server, world, ready):
    status, reply = server.post(ready, {"choice": "A"}, identity=False)
    assert status == 403 and reply["state"] == "refused" and reply["http_status"] == 403
    assert f"run.py decide {ready} --choice <key>" in reply["message"] and "page-gate" in reply["message"]
    assert world.calls("handler-calls.jsonl") == []


@pytest.mark.parametrize("kind", ["wrong_proof", "no_proof", "no_login", "no_gate_files"])
def test_answer_needs_a_proven_identity(server, world, ready, kind):
    headers = {"wrong_proof": {"X-Page-Gate-Proof": "forged"}, "no_proof": {"X-Page-Gate-Proof": ""}, "no_login": {"X-Page-Gate-Login": ""}, "no_gate_files": {}}[kind]
    if kind == "no_gate_files":
        (world.home / ".taskgraph" / "gate-proof").unlink()
    status, reply = server.post(ready, {"choice": "A"}, headers=headers)
    assert status == 403 and reply["code"] == "no_identity" and world.calls("handler-calls.jsonl") == []


@pytest.mark.parametrize("origin", [None, "https://evil.example", ORIGIN + "/", "http://gate.example.ts.net"])
def test_answer_checks_the_origin(server, world, ready, origin):
    status, reply = server.post(ready, {"choice": "A"}, origin=origin)
    assert status == 403 and reply["code"] == "origin" and world.calls("handler-calls.jsonl") == []


def test_answer_needs_a_configured_origin(server, world, ready):
    (world.home / ".taskgraph" / "serve.toml").write_text('[deciders]\noperator = ["owner@example.com"]\n')
    assert server.post(ready, {"choice": "A"})[1]["code"] == "origin"


@pytest.mark.parametrize("token", [False, "wrong-token", ""])
def test_answer_checks_the_csrf_token(server, world, ready, token):
    status, reply = server.post(ready, {"choice": "A"}, csrf=token)
    assert status == 403 and reply["code"] == "csrf" and "Reload" in reply["message"] and world.calls("handler-calls.jsonl") == []


def test_answer_needs_the_login_under_the_decider(server, world, ready):
    world.gate(deciders=("someone@else.example",))
    status, reply = server.post(ready, {"choice": "A"})
    assert status == 403 and reply["code"] == "not_allowed" and world.calls("handler-calls.jsonl") == []
    other = world.decision("other decider", decider="Alice")
    world.gate()
    assert server.post(other, {"choice": "A"})[1]["code"] == "not_allowed"


def test_answer_without_a_handler_is_read_only(server, world, ready):
    world.register(handler=False)
    status, reply = server.post(ready, {"choice": "A"})
    assert status == 403 and reply["code"] == "no_handler" and f"run.py decide {ready}" in reply["message"]


def test_answer_body_rules(server, world, ready):
    assert server.post(ready, "x", content_type="text/plain")[0] == 415
    assert server.post(ready, "{}", content_type="application/json; charset=utf-8")[0] == 400
    assert server.post(ready, "not json")[0] == 400
    assert server.post(ready, "[1]")[0] == 400
    big = server.post(ready, {"choice": "A", "note": "x" * (17 * 1024)})
    assert big[0] == 413 and big[1]["state"] == "refused"
    head, tail = '{"choice":"A","pad":"', '"}'
    exact = head + "y" * (16 * 1024 - len(head) - len(tail)) + tail
    assert len(exact) == 16 * 1024 and server.post(ready, exact)[0] == 200
    assert len(world.calls("handler-calls.jsonl")) == 1


@pytest.mark.parametrize("body", [
    {}, {"choice": 5}, {"choice": "Z"}, {"choice": "A b"}, {"choice": "--by"}, {"choice": "custom"}, {"choice": "custom", "custom": "  "},
    {"choice": "custom", "custom": "x" * 4001}, {"choice": "custom", "custom": 5}, {"choice": "custom", "custom": "ok", "note": "no"}, {"choice": "A", "note": 5},
])
def test_answer_refuses_bad_input_before_the_handler(server, world, ready, body):
    status, reply = server.post(ready, body)
    assert status == 400 and reply["state"] == "refused" and world.calls("handler-calls.jsonl") == []


def test_unknown_and_non_decision_targets(server, world, ready):
    status, reply = server.post(9999, {"choice": "A"})
    assert status == 410 and reply["state"] == "closed"
    plain = world.tg("add", "plain task")["id"]
    assert server.post(plain, {"choice": "A"})[0] == 400
    assert server.request("POST", "/api/decisions/abc/answer", b"{}", {"Content-Type": "application/json"})[0] == 404


def test_option_answer_reaches_the_handler_with_the_note_in_a_file(server, world, ready):
    status, reply = server.post(ready, {"choice": "B", "note": "下周三之前做完迁移"})
    assert status == 200 and reply == {"http_status": 200, "state": "recorded", "needs_replan": False, "delivery": "socket", "row": 1201, "winner": None, "override": False, "message": "Recorded"}
    call = world.calls("handler-calls.jsonl")[0]
    argv = call["argv"]
    assert argv[:3] == [str(ready), "--choice", "B"] and argv[argv.index("--by") + 1] == LOGIN
    assert argv[argv.index("--via") + 1] == "page" and "--json" in argv and "--override" not in argv and "--custom-file" not in argv
    assert not any("下周三" in a for a in argv)
    note = call["files"]["--note-file"]
    assert note["text"] == "下周三之前做完迁移" and note["mode"] == "0o600" and argv[argv.index("--note-file") + 1] == note["path"]
    assert not Path(note["path"]).exists()


def test_option_answer_without_a_note_passes_no_note_file(server, world, ready):
    assert server.post(ready, {"choice": "A", "note": "  "})[0] == 200
    assert "--note-file" not in world.calls("handler-calls.jsonl")[0]["argv"]


def test_custom_answer_goes_by_file_and_never_by_argv(server, world, ready):
    world.handler(reply={"state": "recorded", "delivery": "queued", "row": 7, "needs_replan": True})
    text = "两个都不要：先做只读导出。\nAnswer: not a field"
    status, reply = server.post(ready, {"choice": "custom", "custom": f"  {text}\n"})
    assert status == 200 and reply["needs_replan"] is True and reply["delivery"] == "queued" and reply["row"] == 7
    call = world.calls("handler-calls.jsonl")[0]
    argv = call["argv"]
    assert "--custom-file" in argv and "--choice" not in argv and "--note-file" not in argv
    assert not any("只读导出" in a for a in argv)
    assert call["files"]["--custom-file"]["text"] == text and call["files"]["--custom-file"]["mode"] == "0o600"
    assert not Path(call["files"]["--custom-file"]["path"]).exists()
    assert server.post(ready, {"choice": "custom", "custom": "x" * 4000})[0] == 200


def test_override_flag_is_passed_on(server, world, ready):
    status, reply = server.post(ready, {"choice": "B", "override": True})
    assert status == 200 and reply["override"] is True and "--override" in world.calls("handler-calls.jsonl")[0]["argv"]


@pytest.mark.parametrize("exit_code,reply,status,state", [
    (0, {"state": "recorded", "delivery": "failed", "row": 3}, 200, "recorded"),
    (3, {"state": "already_decided"}, 409, "already_decided"),
    (5, {"state": "defaulted"}, 409, "defaulted"),
    (4, {"state": "closed"}, 410, "closed"),
    (2, {"state": "refused", "message": "bad"}, 400, "refused"),
    (2, {"state": "refused", "reason": "identity", "message": "who?"}, 403, "refused"),
    (1, {}, 502, "failed"),
    (7, {"state": "recorded"}, 502, "failed"),
])
def test_handler_exit_maps_to_http_status(server, world, ready, exit_code, reply, status, state):
    world.handler(exit=exit_code, reply=reply, stderr="handler said no")
    got, body = server.post(ready, {"choice": "A"})
    assert got == status == body["http_status"] and body["state"] == state


def row_during_the_call(world, ready, status, body, after=0.4):
    """A row that appears while the handler runs, as one that the handler wrote before it died."""
    import threading
    timer = threading.Timer(after, lambda: world.row(ready, status, body))
    timer.start()
    return timer


@pytest.mark.parametrize("failure", [{"sleep": 3}, {"exit": 1, "sleep": 0.8, "stderr": "died"}])
def test_a_failed_handler_that_left_the_owners_row_is_reported_as_recorded(server, world, ready, failure):
    world.handler(**failure)
    timer = row_during_the_call(world, ready, "DECIDED", f"Choice: B\nLabel: x\nVia: page\nAt: {stamp(timedelta())}")
    status, body = server.post(ready, {"choice": "B"})
    timer.join()
    assert (status, body["state"], body["needs_replan"], body["winner"]) == (200, "recorded", False, None)
    assert isinstance(body["row"], int) and "Not recorded" not in body["message"]


def test_a_failed_handler_that_left_a_custom_row_reports_the_replan(server, world, ready):
    world.handler(exit=1, sleep=0.8)
    timer = row_during_the_call(world, ready, "DECIDED", f"Choice: custom\nVia: page\nAt: {stamp(timedelta())}\nCustom:\n    my own")
    status, body = server.post(ready, {"choice": "custom", "custom": "my own"})
    timer.join()
    assert (status, body["state"], body["needs_replan"]) == (200, "recorded", True)


def test_a_failed_handler_while_another_answer_won_reports_the_winner(server, world, ready):
    world.handler(exit=1, sleep=0.8)
    timer = row_during_the_call(world, ready, "DECIDED", f"Choice: A\nVia: manager\nAt: {stamp(timedelta())}")
    status, body = server.post(ready, {"choice": "B"})
    timer.join()
    assert (status, body["state"], body["winner"]["choice"], body["winner"]["via"]) == (409, "already_decided", "A", "manager")


def test_a_failed_handler_with_no_row_says_not_recorded(server, world, ready):
    world.handler(exit=1, sleep=0.2)
    status, body = server.post(ready, {"choice": "B"})
    assert (status, body["state"]) == (502, "failed") and "Not recorded" in body["message"]


def test_winner_comes_from_the_store(server, world, ready):
    world.row(ready, "DECIDED", f"Choice: A\nVia: manager\nAt: {stamp(timedelta(minutes=-2))}")
    world.handler(exit=3, reply={"state": "already_decided", "winner": {"choice": "Z", "via": "cli", "row": 1}})
    status, body = server.post(ready, {"choice": "B"})
    assert status == 409 and body["winner"]["choice"] == "A" and body["winner"]["label"] == "先迁移，再发布"
    assert body["winner"]["via"] == "manager" and body["winner"]["custom"] is None and isinstance(body["winner"]["row"], int)
    world.row(ready, "OVERRIDE", f"Choice: B\nVia: page\nAt: {stamp(timedelta(minutes=-1))}")
    assert server.post(ready, {"choice": "B"})[1]["winner"]["choice"] == "A"


def test_winner_falls_back_to_the_handler_and_default_row_says_default(server, world, ready):
    world.handler(exit=3, reply={"state": "already_decided", "winner": {"choice": "B", "by": "operator", "via": "page", "at": "t", "row": 11}})
    body = server.post(ready, {"choice": "A"})[1]
    assert body["winner"] == {"choice": "B", "label": "先发布", "custom": None, "via": "page", "at": "t", "row": 11}
    world.row(ready, "DEFAULTED", f"Choice: B\nVia: default\nAt: {stamp(timedelta(minutes=-1))}", by="run.py")
    world.handler(exit=5, reply={"state": "defaulted"})
    status, body = server.post(ready, {"choice": "A"})
    assert status == 409 and body["state"] == "defaulted" and body["winner"]["via"] == "default"


def test_custom_winner_reports_the_text(server, world, ready):
    world.row(ready, "DECIDED", f"Choice: custom\nVia: page\nAt: {stamp(timedelta(minutes=-1))}\nCustom:\n    my own")
    world.handler(exit=3, reply={"state": "already_decided"})
    body = server.post(ready, {"choice": "A"})[1]
    assert body["winner"]["choice"] == "custom" and body["winner"]["custom"] == "my own" and body["winner"]["label"] is None


def test_handler_timeout_and_garbage(server, world, ready):
    world.handler(sleep=3)
    status, body = server.post(ready, {"choice": "A"})
    assert status == 502 and body["state"] == "failed" and "Try again" in body["message"]
    world.handler(stdout="not json")
    status, body = server.post(ready, {"choice": "A"})
    assert status == 502 and body["state"] == "failed"
    assert all(not Path(f["path"]).exists() for c in world.calls("handler-calls.jsonl") for f in c["files"].values())


def test_handler_runs_in_the_project_folder_with_a_minimal_environment(server, world, ready):
    marker = world.work / "env.txt"
    script = world.work / "env_handler.py"
    script.write_text(f"import os, json, sys\nopen({str(marker)!r}, 'w').write(json.dumps({{'cwd': os.getcwd(), 'env': sorted(os.environ)}}))\nprint(json.dumps({{'state': 'recorded'}}))\n")
    world.register(decide=[sys.executable, str(script)])
    assert server.post(ready, {"choice": "A"})[0] == 200
    seen = json.loads(marker.read_text())
    assert seen["cwd"] == str(world.work.resolve()) and "TASKGRAPH_PROVIDERS" not in seen["env"] and "HOME" in seen["env"]


# --- the review of PR 182: Python, approvals, legacy decisions, identity headers, and the server's habits

def test_an_approval_has_the_implicit_approve_option_and_no_custom_answer(server, world, ready):
    approval = world.decision("Approve spec", options=None, approval_state="open", approval_level="human", decider="operator")
    card = next(c for c in server.get("/api/decisions?project=demo", headers=IDENTITY)[2]["open"] if c["id"] == approval)
    assert card["options"] == [{"key": "approve", "label": "Approve", "detail": ""}] and card["approval"] is True and card["answerable"] is True
    assert next(c for c in server.get("/api/decisions?project=demo", headers=IDENTITY)[2]["open"] if c["id"] == ready)["approval"] is False
    status, reply = server.post(approval, {"choice": "approve"})
    assert status == 200 and reply["state"] == "recorded"
    assert world.calls("handler-calls.jsonl")[-1]["raw"][:2] == [str(approval), "--choice=approve"]
    status, reply = server.post(approval, {"choice": "custom", "custom": "my own"})
    assert status == 400 and reply["code"] == "bad_input" and "approval" in reply["message"].lower()
    assert server.post(approval, {"choice": "reject"})[0] == 400
    assert len(world.calls("handler-calls.jsonl")) == 1


def test_a_decision_with_a_free_text_default_and_no_card_fields_is_read_only_as_legacy(server, world, ready):
    old = world.decision("Old style", options=None, default="keep the old API")
    modern = world.decision("Modern", recommended="A", default="B", due_at=stamp(timedelta(hours=3)))
    data = server.get("/api/decisions?project=demo", headers=IDENTITY)[2]
    cards = {c["id"]: c for c in data["open"]}
    assert (cards[old]["read_only"], cards[old]["answerable"]) == ("legacy", False)
    assert (cards[modern]["read_only"], cards[modern]["answerable"]) == (None, True)
    status, reply = server.post(old, {"choice": "custom", "custom": "mine"})
    assert status == 403 and reply["code"] == "legacy" and "Manager session" in reply["message"]
    assert world.calls("handler-calls.jsonl") == []
    only = world.decision("Only legacy project", options=None, default="x")
    world.tg("done", str(modern))
    world.tg("done", str(ready))
    world.tg("done", str(only))
    assert server.get("/api/decisions?project=demo", headers=IDENTITY)[2]["read_only"] == "legacy"


def test_a_decision_with_no_options_is_read_only_and_answered_in_the_manager_session(server, world, ready):
    free = world.decision("Free text?", options=None)
    card = next(c for c in server.get("/api/decisions?project=demo", headers=IDENTITY)[2]["open"] if c["id"] == free)
    assert card["read_only"] == "legacy" and card["options"] == []
    status, reply = server.post(free, {"choice": "custom", "custom": "mine"})[:2]
    assert status == 403 and reply["code"] == "legacy"


@pytest.mark.parametrize("name", ["X-Page-Gate-Login", "X-Page-Gate-Proof"])
def test_a_repeated_identity_header_gives_no_identity(server, world, ready, name):
    conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=20)
    try:
        conn.putrequest("POST", f"/api/decisions/{ready}/answer?project=demo")
        body = json.dumps({"choice": "A"}).encode()
        for key, value in {"Content-Type": "application/json", "Origin": ORIGIN, "X-Taskgraph-CSRF": server.csrf, "Content-Length": str(len(body)), **IDENTITY}.items():
            conn.putheader(key, value)
        conn.putheader(name, IDENTITY[name])  # the same header again
        conn.endheaders(body)
        res = conn.getresponse()
        reply = json.loads(res.read())
    finally:
        conn.close()
    assert res.status == 403 and reply["code"] == "identity" and "exactly one" in reply["message"]
    assert world.calls("handler-calls.jsonl") == []
    head = {name: IDENTITY[name]}
    assert server.get("/api/decisions?project=demo", headers=IDENTITY)[2]["open"][0]["answerable"] is True and head


def test_a_gate_proof_that_others_can_read_is_refused(server, world, ready):
    path = world.home / ".taskgraph" / "gate-proof"
    for mode in (0o640, 0o604, 0o644):
        path.chmod(mode)
        status, reply = server.post(ready, {"choice": "A"})
        assert status == 403 and reply["code"] == "proof_mode" and "chmod 600" in reply["message"], oct(mode)
        assert server.get("/api/decisions?project=demo", headers=IDENTITY)[2]["open"][0]["read_only"] == "no_identity"
    path.chmod(0o600)
    assert server.post(ready, {"choice": "A"})[0] == 200
    assert len(world.calls("handler-calls.jsonl")) == 1


def test_a_task_number_must_be_plain_ascii_digits(server, world):
    for bad in ("%C2%B2", "1%C2%B2", "%D9%A3", "-1", "1.5"):  # ², 1², an Arabic-Indic three
        assert server.get(f"/api/live?project=demo&task={bad}")[0] == 400, bad
    assert server.get("/api/live?project=demo&task=0")[0] == 200


def test_the_arguments_of_the_handler_are_joined_to_their_values(server, world, ready):
    assert server.post(ready, {"choice": "B", "note": "soon"})[0] == 200
    raw = world.calls("handler-calls.jsonl")[0]["raw"]
    assert raw[0] == str(ready) and f"--choice=B" in raw and f"--by={LOGIN}" in raw and "--via=page" in raw
    assert any(a.startswith("--note-file=") for a in raw)


def test_a_handler_that_cannot_start_gives_the_page_no_path_and_no_system_text(server, world, ready):
    broken = world.work / "handler"
    broken.write_text("#!/nonexistent/interpreter\n")
    broken.chmod(0o755)
    world.register(decide=[str(broken)])
    status, reply = server.post(ready, {"choice": "A"})
    assert status == 502 and reply["state"] == "failed"
    assert "/nonexistent" not in reply["message"] and str(world.work) not in reply["message"] and "No such file" not in reply["message"]
    world.provider(mode="ok")


def test_the_handler_stderr_stays_in_the_log(server, world, ready):
    world.handler(exit=1, stderr="run.py: cannot open /home/owner/secret/path", reply={})
    status, reply = server.post(ready, {"choice": "A"})
    assert status == 502 and "/home/owner" not in reply["message"] and "Try again" in reply["message"]
    world.handler(exit=2, stderr="run.py: bad file /home/owner/x", reply={"state": "refused"})
    status, reply = server.post(ready, {"choice": "A"})
    assert status == 400 and "/home/owner" not in reply["message"]


def test_assets_carry_one_cache_control_and_the_graph_has_a_content_security_policy(server):
    asset = re.search(r'/assets/([A-Za-z0-9._-]+\.js)', server.request("GET", "/")[2])[1]
    conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=20)
    try:
        conn.request("GET", f"/assets/{asset}")
        res = conn.getresponse()
        res.read()
        assert [v for k, v in res.getheaders() if k.lower() == "cache-control"] == ["public, max-age=31536000, immutable"]
        conn.request("GET", "/graph?project=demo")
        res = conn.getresponse()
        res.read()
        csp = res.getheader("Content-Security-Policy")
        assert "default-src 'none'" in csp and "frame-ancestors 'none'" in csp and "connect-src 'self'" in csp
        assert res.getheader("Referrer-Policy") == "no-referrer"
    finally:
        conn.close()


def test_the_runner_drops_cached_replies_that_can_no_longer_be_served(tmp_path):
    from taskgraph_app.providers import STALE_SECONDS, ProviderRunner, Registration
    now = [100.0]
    runner = ProviderRunner(clock=lambda: now[0])
    script = Path(__file__).parent / "fake_provider.py"
    state = tmp_path
    (state / "provider.json").write_text(json.dumps({"mode": "ok"}))
    reg = Registration("p", str(state), (sys.executable, str(script), str(state)), None)
    for ids in ([1], [2], [3]):
        runner.fetch(reg, ids, {"PATH": os.environ["PATH"]})
        now[0] += STALE_SECONDS
    assert len(runner.cache) == 1


# ---------------------------------------------------------------- the contract with tg, as the app reads it (scripted tg)

GITHUB = 'version = 1\n[projects."gh"]\nbackend = "github"\nrepo = "o/gh"\n'


def decisions_reply(*items, store=None):
    return {"contract": 1, "project": "demo", "token": "s:1", "store": store or {"backend": "sqlite", "stale": False, "error": None, "refreshed_at": None}, "decisions": list(items)}


def item(id, title="Q", status="open", meta=None, blocks=(), rows=(), seen=None, **more):
    return {"id": id, "title": title, "status": status, "created_at": "2026-12-02T07:52:00Z", "done_at": None,
            "meta": {"decider": "operator", "options": OPTIONS, **(meta or {})}, "blocks": list(blocks), "rows": list(rows), "decided_seen_at": seen, **more}


def test_the_projects_route_lists_name_backend_and_error(fake_server):
    server, world, fake = fake_server
    fake.set(commands={"projects": [{"project": "demo", "backend": "sqlite"}, {"project": "vmt", "backend": "sqlite"}]})
    status, _, rows = server.get("/api/projects")
    assert status == 200 and rows == [{"name": "demo", "backend": "sqlite", "error": None}, {"name": "vmt", "backend": "sqlite", "error": None}]


def test_an_unknown_project_is_a_404_on_every_route_and_starts_no_process(fake_server):
    server, world, fake = fake_server
    assert server.get("/api/decisions?project=demo")[0] == 200
    for path in ("/api/decisions", "/api/live", "/version", "/data.json", "/graph"):
        status, _, body = server.get(f"{path}?project=nope")
        assert status == 404 and body["error"] == "unknown_project", path
    assert server.post(1, {"choice": "A"}, project="nope")[0] == 404
    assert server.get("/api/decisions?project=--evil")[0] == 404
    assert [c for c in fake.calls() if c["project"] in ("nope", "--evil")] == []
    # with the token trusted as it is in service (4 s), the 404s start nothing at all
    proc, port = start(app_env(world.home, world.providers, TASKGRAPH_TG=str(FAKE_TG), FAKE_TG_STATE=str(fake.folder), TASKGRAPH_APP_TEST_ENV="FAKE_TG_STATE"), "--version-ttl", "60", "--projects-ttl", "60")
    try:
        quiet = Server(world, proc, port)
        quiet.get("/api/decisions?project=demo")
        spawned = len(fake.calls())
        for path in ("/api/decisions", "/api/live", "/version", "/data.json", "/graph"):
            assert quiet.get(f"{path}?project=nope")[0] == 404
        assert len(fake.calls()) == spawned
    finally:
        stop(proc)


def test_a_tg_that_is_too_old_gives_503_with_a_sentence_and_no_path(fake_server):
    server, world, fake = fake_server
    fake.update(exit={"version": 2, "projects": 2}, stderr="usage: tg: error: argument command: invalid choice: 'version'")
    for path in ("/api/decisions?project=demo", "/api/live?project=demo", "/version?project=demo", "/data.json?project=demo", "/graph?project=demo", "/api/projects"):
        status, _, body = server.get(path)
        assert status == 503 and body["error"] == "tg_too_old", path
        assert "older than 1.30.0" in body["message"] and "claude plugin update taskgraph@ronica-skills" in body["message"] and "/" not in body["message"].replace("taskgraph@ronica-skills", "")


def test_a_project_that_its_config_does_not_list_is_a_502_with_the_switcher_data(fake_server):
    server, world, fake = fake_server
    config = world.work / ".taskgraph.toml"
    config.write_text(GITHUB)
    world.register("gh")
    path = world.providers / "gh.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "taskgraph_config": str(config)}))
    fake.update(by_project={"gh": {"exit": {"version": 3, "projects": 3}, "stderr": f"error: project gh is not in {config}"}})
    status, _, body = server.get("/api/decisions?project=gh")
    assert status == 502 and body["error"] == "project_error" and body["message"] == "not in its .taskgraph.toml"
    assert {p["name"]: p["error"] for p in body["projects"]}["gh"] == "not in its .taskgraph.toml"
    assert server.get("/api/live?project=gh")[0] == 502
    assert fake.calls("decisions") == []


def test_the_cards_are_built_from_the_decisions_reply(fake_server):
    server, world, fake = fake_server
    world.register()
    world.gate()
    done = {"id": 5, "title": "Done", "status": "done", "done_at": f"{YESTERDAY}T08:11:04Z"}
    row = {"id": 1199, "at": f"{YESTERDAY}T08:11:04Z", "status": "DECIDED", "author": "operator", "summary": "B: 先发布", "body": f"Choice: B\nVia: page\nAt: {YESTERDAY}T08:11:04Z\n"}
    fake.set(version={"project": "demo"}, commands={
        "projects": [{"project": "demo", "backend": "sqlite"}],
        "decisions": decisions_reply(
            item(57, "Open one", meta={"decide_by": "2099-01-01", "recommended": "A"},
                 blocks=[{"id": 412, "title": "Editor", "status": "open"}, {"id": 413, "title": "Old", "status": "done"}]),
            item(61, "Answered", status="done", meta={"decided_seen": 1199, "decided_delivery": "socket"}, rows=[row], seen=f"{YESTERDAY}T08:15:00Z", **{k: v for k, v in done.items() if k == "done_at"}),
            item(62, "Seen an older row", status="done", meta={"decided_seen": 1198}, rows=[row], seen=f"{YESTERDAY}T08:15:00Z"),
        )})
    data = server.get("/api/decisions?project=demo", headers=IDENTITY)[2]
    (card,) = data["open"]
    assert card["id"] == 57 and card["blocks"] == [{"id": 412, "title": "Editor"}] and card["blocks_open"] == 1
    assert card["due_at"].startswith("2099-01-01T23:59:59") and card["urgency"] == "later" and card["asked_by"] is None
    by_id = {h["id"]: h for h in data["history"]}
    assert by_id[61]["picked_up_at"] == f"{YESTERDAY}T08:15:00Z" and by_id[61]["delivery"] == "socket" and by_id[61]["by_you"] is True
    assert by_id[62]["picked_up_at"] is None
    assert fake.calls("decisions")[0]["argv"][-1].startswith("--since=")
    since = datetime.fromisoformat(fake.calls("decisions")[0]["argv"][-1].split("=")[1])
    assert 30 <= (datetime.now() - since).days + 1 <= 33


def test_a_dropped_decision_is_not_open_and_a_dropped_task_does_not_wait(fake_server):
    server, world, fake = fake_server
    world.register()
    world.gate()
    fake.set(version={"project": "demo"}, commands={
        "projects": [{"project": "demo", "backend": "sqlite"}],
        "decisions": decisions_reply(
            item(57, "Open one", blocks=[{"id": 412, "title": "Editor", "status": "open"}, {"id": 413, "title": "Given up", "status": "dropped"}]),
            item(58, "Given up", status="dropped"))})
    data = server.get("/api/decisions?project=demo", headers=IDENTITY)[2]
    assert [c["id"] for c in data["open"]] == [57] and data["open"][0]["blocks_open"] == 1 and data["history"] == []
    status, reply = server.post(58, {"choice": "A"})
    assert status == 410 and reply["state"] == "closed" and world.calls("handler-calls.jsonl") == []


def test_the_store_hint_reaches_the_page_and_a_failed_refresh_says_why(fake_server):
    server, world, fake = fake_server
    stale = {"backend": "github", "stale": True, "error": "gh: rate limit exceeded", "refreshed_at": "2026-12-02T09:20:04Z"}
    fake.set(version={"project": "demo", "store": stale}, commands={"projects": [{"project": "demo", "backend": "sqlite"}], "decisions": decisions_reply(store=stale)})
    data = server.get("/api/decisions?project=demo")[2]
    assert data["store"] == stale and data["projects"] == [{"name": "demo", "backend": "sqlite", "error": None}]
    fake.update(exit={"version": 1}, stderr="gh: no login\nsecond")
    data = server.get("/api/decisions?project=demo")[2]
    assert data["store"]["stale"] is True and data["store"]["error"] == "tg failed (see the log of the app)"


def test_live_lists_the_in_progress_tasks_of_the_project_from_graph_data(fake_server):
    server, world, fake = fake_server
    nodes = [{"id": 1, "project": "demo", "title": "Running", "status": "in_progress", "type": "task"},
             {"id": 2, "project": "demo", "title": "Not yet", "status": "open", "type": "task"},
             {"id": 3, "project": "other", "title": "Elsewhere", "status": "in_progress", "type": "task"},
             {"id": 4, "project": "demo", "title": "A decision", "status": "in_progress", "type": "decision"},
             {"id": 5, "project": "demo", "title": "An issue", "status": "in_progress", "type": "issue"}]
    fake.set(version={"project": "demo"}, commands={"projects": [{"project": "demo", "backend": "sqlite"}], "graph-data": {"contract": 1, "token": "s:1", "nodes": nodes, "edges": [], "projects": ["demo", "other"], "live": True}})
    live = server.get("/api/live?project=demo")[2]
    assert [t["id"] for t in live["tasks"]] == [1, 5] and live["provider"] == "none" and live["store"]["backend"] == "sqlite"
    assert [t["id"] for t in server.get("/api/live?project=demo&task=2")[2]["tasks"]] == [2]
    assert fake.calls("graph-data")[0]["argv"][-1] == "--all-projects" and len(fake.calls("graph-data")) == 1


def test_data_json_and_version_and_graph_come_from_tg_by_token(fake_server):
    server, world, fake = fake_server
    fake.set(version={"project": "demo", "token": "s:77"}, commands={
        "projects": [{"project": "demo", "backend": "sqlite"}],
        "graph-data": {"contract": 1, "token": "s:77", "nodes": [], "edges": [], "projects": ["demo"], "live": True, "today": "2026-12-01", "generated_at": "x"},
        "graph": "<html><body>the live page</body></html>"})
    assert server.get("/version?project=demo")[2] == {"app": "taskgraph-app", "version": "s:77"}
    data = server.get("/data.json?project=demo")[2]
    assert data["version"] == "s:77" and data["live"] is True and data["store"]["project"] == "demo"
    status, head, page = server.get("/graph?project=demo")
    assert status == 200 and "the live page" in page and "default-src 'none'" in head["content-security-policy"]
    server.get("/graph?project=demo")
    assert fake.calls("graph")[0]["argv"] == ["--json", "--project=demo", "graph", "--stale-ok", "--live", "--finished=slim", "--out", "-", "--all-projects"] and len(fake.calls("graph")) == 1


def test_an_answer_drops_the_cached_replies_so_the_card_shows_the_new_row(fake_server):
    server, world, fake = fake_server
    world.register()
    world.gate()
    fake.set(version={"project": "demo"}, commands={"projects": [{"project": "demo", "backend": "sqlite"}], "decisions": decisions_reply(item(57))})
    assert len(server.get("/api/decisions?project=demo", headers=IDENTITY)[2]["open"]) == 1
    assert server.post(57, {"choice": "A"})[0] == 200
    server.get("/api/decisions?project=demo", headers=IDENTITY)
    assert len(fake.calls("decisions")) == 2  # the token did not move, and the app read again all the same


def test_an_answer_for_a_task_that_is_not_a_decision_is_refused_and_a_missing_one_is_gone(fake_server):
    server, world, fake = fake_server
    world.register()
    world.gate()
    nodes = [{"id": 8, "project": "demo", "title": "plain", "status": "open", "type": "task"}]
    fake.set(version={"project": "demo"}, commands={"projects": [{"project": "demo", "backend": "sqlite"}], "decisions": decisions_reply(),
                                                   "graph-data": {"contract": 1, "token": "s:1", "nodes": nodes, "edges": [], "projects": ["demo"], "live": True}})
    assert server.post(8, {"choice": "A"})[0] == 400
    assert server.post(9, {"choice": "A"})[0] == 410


def test_the_handler_and_provider_get_the_environment_of_their_project(tmp_path):
    world = World(tmp_path)
    fake = FakeTg(tmp_path / "fake-tg")
    world.db.write_text("")
    config = world.work / ".taskgraph.toml"
    config.write_text(GITHUB)
    fake.set(version={"project": "demo"}, commands={"projects": [{"project": "demo", "backend": "sqlite"}], "decisions": decisions_reply(item(57)),
                                                   "graph-data": {"contract": 1, "token": "s:1", "nodes": [], "edges": [], "projects": ["demo"], "live": True}})
    world.register("demo")
    world.register("gh")
    path = world.providers / "gh.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "taskgraph_config": str(config)}))
    fake.update(by_project={"gh": {"commands": {"decisions": decisions_reply(item(7)), "projects": [{"project": "gh", "backend": "github"}]}}})
    world.gate()
    env = app_env(world.home, world.providers, TASKGRAPH_TG=str(FAKE_TG), FAKE_TG_STATE=str(fake.folder), TASKGRAPH_APP_TEST_ENV="FAKE_TG_STATE",
                  GH_TOKEN="ghp_secret", GITHUB_TOKEN="gt", TASKGRAPH_TODAY="2020-01-01", SECRET="x")
    proc, port = start(env)
    try:
        server = Server(world, proc, port)
        assert server.post(57, {"choice": "A"})[0] == 200
        assert server.post(7, {"choice": "A"}, project="gh")[0] == 200
    finally:
        stop(proc)
    sqlite_call, github_call = world.calls("handler-calls.jsonl")
    assert sqlite_call["env"] == {"TASKGRAPH_CONFIG": "", "TASKGRAPH_DB": str(world.db)}
    assert "GH_TOKEN" not in sqlite_call["env_names"] and "GITHUB_TOKEN" not in sqlite_call["env_names"] and "SECRET" not in sqlite_call["env_names"]
    assert github_call["env"] == {"TASKGRAPH_CONFIG": str(config)} and {"GH_TOKEN", "GITHUB_TOKEN", "PATH", "HOME"} <= set(github_call["env_names"])
    assert "TASKGRAPH_TODAY" not in github_call["env_names"] and "TASKGRAPH_PROVIDERS" not in github_call["env_names"] and github_call["cwd"] == str(world.work.resolve())
    tg_envs = {c["project"]: c["env"] for c in fake.calls("version")}
    assert "GH_TOKEN" not in tg_envs["demo"] and tg_envs["gh"]["GH_TOKEN"] == "ghp_secret" and tg_envs["gh"]["TASKGRAPH_CONFIG"] == str(config)
    assert all("TASKGRAPH_TODAY" not in c["env"] and "SECRET" not in c["env"] for c in fake.calls())


def test_the_real_exit_3_and_exit_1_lines_of_tg_never_reach_the_page(tmp_path):
    """The real tg names the config file in its errors; the app logs the line and shows a sentence."""
    world = World(tmp_path)
    world.db.write_text("")
    config = world.work / ".taskgraph.toml"
    config.write_text(GITHUB)
    world.register("gh")
    path = world.providers / "gh.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "taskgraph_config": str(config)}))
    proc, port = start(app_env(world.home, world.providers), "--rescan", "1000")  # the files are read once: the changes below are tg's to find
    try:
        server = Server(world, proc, port)
        assert [p["name"] for p in server.get("/api/projects")[2]] == ["gh"]
        config.write_text('version = 1\n[projects."other"]\nbackend = "github"\nrepo = "o/r"\n')  # tg now exits 3: gh is not in its config
        status, _, text = server.request("GET", "/api/decisions?project=gh")
        assert status == 502 and json.loads(text)["message"] == "not in its .taskgraph.toml"
        listed = server.request("GET", "/api/projects")[2]
        assert {p["name"]: p["error"] for p in json.loads(listed)}["gh"] == "not in its .taskgraph.toml"
        config.unlink()  # tg now exits 1: TASKGRAPH_CONFIG is not a file
        status, _, text2 = server.request("GET", "/api/decisions?project=gh")
        assert status == 502 and json.loads(text2)["message"] == "tg failed (see the log of the app)"
        for body in (text, listed, text2):
            assert str(tmp_path) not in body and "/private" not in body and "Traceback" not in body
    finally:
        err = stop(proc)
    assert f"project gh is not in {config}" in err and f"{config} is not a file" in err  # the log has the real lines


def test_polling_starts_no_process_for_the_config_projects_and_one_per_token_for_the_rest(tmp_path):
    world = World(tmp_path)
    fake = FakeTg(tmp_path / "fake-tg")
    world.db.write_text("")
    config = world.work / ".taskgraph.toml"
    config.write_text(GITHUB)
    world.register("gh")
    path = world.providers / "gh.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "taskgraph_config": str(config)}))
    fake.set(commands={"projects": [{"project": "demo", "backend": "sqlite"}], "decisions": decisions_reply(item(1))})
    proc, port = start(app_env(world.home, world.providers, TASKGRAPH_TG=str(FAKE_TG), FAKE_TG_STATE=str(fake.folder), TASKGRAPH_APP_TEST_ENV="FAKE_TG_STATE"),
                       "--version-ttl", "60", "--projects-ttl", "60")
    try:
        server = Server(world, proc, port)
        for _ in range(6):
            assert [p["name"] for p in server.get("/api/projects")[2]] == ["demo", "gh"]
            assert server.get("/api/decisions?project=demo")[0] == 200
            assert server.get("/api/decisions?project=nope")[0] == 404
        assert len(fake.calls("projects")) == 1 and len(fake.calls("version")) == 1 and len(fake.calls("decisions")) == 1
        assert [c for c in fake.calls() if c["project"] == "gh"] == []
        assert server.get("/api/decisions?project=gh")[0] == 200
        for _ in range(5):
            server.get("/api/decisions?project=gh")
        assert len([c for c in fake.calls() if c["project"] == "gh"]) == 2  # one version and one decisions call, for six polls
    finally:
        stop(proc)


def test_a_serve_toml_that_others_can_write_is_ignored_and_the_log_says_so(world):
    world.gate()
    world.tg("add", "Seed")
    os.chmod(world.home / ".taskgraph" / "serve.toml", 0o666)
    proc, port = start(app_env(world.home, world.providers))
    try:
        server = Server(world, proc, port)
        assert server.get("/api/projects")[2] == []  # [app] default_db is ignored, and the default store is the empty one under HOME
        world.register()
        assert server.post(1, {"choice": "A"})[1]["code"] == "origin"  # [serve] origin is ignored too: nobody may answer
    finally:
        err = stop(proc)
    assert err.count("serve.toml: writable by group or others") == 1


# ---------------------------------------------------------------- trust_localhost

LOCAL = "owner@local.example"


def local_post(server, decision, body, *, host="127.0.0.1", origin="same", csrf=True, headers=None):
    """A POST that comes straight to the app, as the page does at http://127.0.0.1:<port>/, with no page-gate header."""
    netloc = f"{host}:{server.port}"
    head = {"Host": netloc, "Content-Type": "application/json", **({"Origin": f"http://{netloc}" if origin == "same" else origin} if origin else {}),
            **({"X-Taskgraph-CSRF": csrf if isinstance(csrf, str) else server.csrf} if csrf else {}), **(headers or {})}
    status, _, text = server.request("POST", f"/api/decisions/{decision}/answer?project=demo", json.dumps(body).encode(), head)
    return status, json.loads(text)


@pytest.fixture
def trusted(server, world):
    world.register()
    world.serve_toml(trust=True, local_login=LOCAL, deciders=(LOCAL,))
    return world.decision("Q", recommended="A", default="B")


def test_a_direct_post_is_refused_when_local_trust_is_off(server, world):
    world.register()
    world.serve_toml(trust=False, local_login=LOCAL, deciders=(LOCAL,))
    decision = world.decision("Q", recommended="A", default="B")
    status, reply = local_post(server, decision, {"choice": "A"})
    assert status == 403 and reply["code"] == "no_identity" and world.calls("handler-calls.jsonl") == []
    card = server.get("/api/decisions?project=demo", headers={"Host": f"127.0.0.1:{server.port}"})[2]
    assert card["answerable"] is False and card["local_login"] is None and card["open"][0]["read_only"] == "no_identity"


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost"])
def test_a_direct_post_with_local_trust_is_recorded_as_the_local_login(server, world, trusted, host):
    head = {"Host": f"{host}:{server.port}"}
    page = server.get("/api/decisions?project=demo", headers=head)[2]
    assert page["answerable"] is True and page["local_login"] == LOCAL and page["open"][0]["answerable"] is True and page["open"][0]["read_only"] is None
    status, reply = local_post(server, trusted, {"choice": "A"}, host=host)
    assert status == 200 and reply["state"] == "recorded"
    assert ["--by", LOCAL] == world.calls("handler-calls.jsonl")[0]["argv"][3:5]


def test_local_trust_defaults_to_the_first_operator_decider(server, world):
    world.register()
    world.serve_toml(trust=True, deciders=("first@example.com", "second@example.com"))
    decision = world.decision("Q", recommended="A", default="B")
    assert local_post(server, decision, {"choice": "A"})[0] == 200
    assert ["--by", "first@example.com"] == world.calls("handler-calls.jsonl")[0]["argv"][3:5]


def test_local_trust_without_any_login_stays_read_only(server, world):
    world.register()
    world.serve_toml(trust=True, deciders=())
    decision = world.decision("Q", recommended="A", default="B")
    page = server.get("/api/decisions?project=demo", headers={"Host": f"127.0.0.1:{server.port}"})[2]
    assert page["answerable"] is False and page["local_login"] is None and page["open"][0]["read_only"] == "no_identity"
    status, reply = local_post(server, decision, {"choice": "A"})
    assert status == 403 and reply["code"] == "no_identity" and world.calls("handler-calls.jsonl") == []


@pytest.mark.parametrize("origin", [None, "http://evil.example", "http://127.0.0.1:1", "https://127.0.0.1", "null", "http://localhost:PORT"])
def test_a_direct_post_needs_the_origin_of_its_own_host(server, world, trusted, origin):
    if origin == "http://localhost:PORT":
        origin = f"http://localhost:{server.port}"  # the other loopback name: not equal to the Host
    status, reply = local_post(server, trusted, {"choice": "A"}, origin=origin)
    assert status == 403 and reply["code"] == "origin" and world.calls("handler-calls.jsonl") == []


@pytest.mark.parametrize("token", [False, "wrong-token", ""])
def test_a_direct_post_needs_the_csrf_token(server, world, trusted, token):
    status, reply = local_post(server, trusted, {"choice": "A"}, csrf=token)
    assert status == 403 and reply["code"] == "csrf" and world.calls("handler-calls.jsonl") == []


def test_a_direct_post_with_a_local_login_outside_the_deciders_is_refused(server, world):
    world.register()
    world.serve_toml(trust=True, local_login="stranger@example.com", deciders=(LOCAL,))
    decision = world.decision("Q", recommended="A", default="B")
    page = server.get("/api/decisions?project=demo", headers={"Host": f"127.0.0.1:{server.port}"})[2]
    assert page["open"][0]["read_only"] == "not_allowed"
    status, reply = local_post(server, decision, {"choice": "A"})
    assert status == 403 and reply["code"] == "not_allowed" and world.calls("handler-calls.jsonl") == []


@pytest.mark.parametrize("gate_headers", [{"X-Page-Gate-Login": LOCAL}, {"X-Page-Gate-Proof": PROOF}, {"X-Page-Gate-Login": LOCAL, "X-Page-Gate-Proof": "forged"},
                                          {"X-Page-Gate-Login": "", "X-Page-Gate-Proof": ""}])
def test_a_gate_header_never_falls_back_to_local_trust(server, world, trusted, gate_headers):
    (world.home / ".taskgraph" / "gate-proof").write_text(PROOF + "\n")
    (world.home / ".taskgraph" / "gate-proof").chmod(0o600)
    status, reply = local_post(server, trusted, {"choice": "A"}, headers=gate_headers)
    assert status == 403 and reply["code"] in ("no_identity", "origin") and world.calls("handler-calls.jsonl") == []
    page = server.get("/api/decisions?project=demo", headers={"Host": f"127.0.0.1:{server.port}", **gate_headers})[2]
    assert page["answerable"] is False and page["local_login"] is None


def test_local_trust_does_not_change_a_request_with_a_valid_gate_identity(server, world, trusted):
    world.gate(trust=True, local_login=LOCAL, deciders=(LOGIN, LOCAL))
    assert server.post(trusted, {"choice": "A"})[0] == 200
    assert ["--by", LOGIN] == world.calls("handler-calls.jsonl")[0]["argv"][3:5]


def test_local_trust_is_on_by_default_and_an_explicit_false_turns_it_off(tmp_path):
    from taskgraph_app.api import Gate

    (tmp_path / ".taskgraph").mkdir()
    toml = tmp_path / ".taskgraph" / "serve.toml"

    def trust(text=""):
        toml.write_text(text + '\n[deciders]\noperator = ["o@example.com", "p@example.com"]\n')
        toml.chmod(0o600)
        return Gate(tmp_path).trust()

    assert trust() == {"on": True, "why": "default", "login": "o@example.com"}
    assert trust("[serve]\ntrust_localhost = true") == {"on": True, "why": "explicit", "login": "o@example.com"}
    assert trust("[serve]\ntrust_localhost = false") == {"on": False, "why": "explicit", "login": "o@example.com"}
    assert trust("[serve]\ntrust_localhost = \"no\"")["why"] == "default"
    assert trust('[serve]\nlocal_login = "me@example.com"')["login"] == "me@example.com"


def run_check(world, capsys, monkeypatch):
    from taskgraph_app.main import build, check

    monkeypatch.setenv("HOME", str(world.home))
    sources, client = build(0, 0, 0)
    check(sources, client)
    return [l for l in capsys.readouterr().out.splitlines() if "trust_localhost" in l]


def test_check_says_whether_local_trust_is_on_and_as_whom(world, monkeypatch, capsys):
    monkeypatch.setenv("TASKGRAPH_TG", str(TG_FOR_TESTS))
    world.serve_toml(trust=None, local_login=LOCAL, deciders=(LOCAL,))
    (line,) = run_check(world, capsys, monkeypatch)
    assert line.startswith("note: trust_localhost is on (the default)") and f"as {LOCAL}" in line
    world.serve_toml(trust=True, deciders=(LOCAL, "b@example.com"))
    (line,) = run_check(world, capsys, monkeypatch)
    assert "set in serve.toml" in line and f"as {LOCAL}" in line
    world.serve_toml(trust=False, deciders=(LOCAL,))
    (line,) = run_check(world, capsys, monkeypatch)
    assert line.startswith("note: trust_localhost is off (set in serve.toml)") and "read-only" in line
    world.serve_toml(trust=None, deciders=())
    assert "no login" in run_check(world, capsys, monkeypatch)[0]


# ---------------------------------------------------------------- description

def test_the_description_comes_from_the_context_else_from_the_notes_without_the_decided_block(fake_server):
    server, world, fake = fake_server
    world.register()
    world.gate()
    row = {"id": 1199, "at": f"{YESTERDAY}T08:11:04Z", "status": "DECIDED", "author": "operator", "summary": "B: x", "body": f"Choice: B\nVia: page\nAt: {YESTERDAY}T08:11:04Z\n"}
    fake.set(version={"project": "demo"}, commands={
        "projects": [{"project": "demo", "backend": "sqlite"}],
        "decisions": decisions_reply(
            item(1, "Notes only", notes="Why we ask.\n\n- one\n- two"),
            item(2, "Context wins", notes="the notes", meta={"context": "The **context**."}),
            item(3, "Nothing", notes=""),
            item(4, "Blank context falls back", notes="From notes.", meta={"context": "  "}),
            item(11, "Answered", status="done", rows=[row], notes="Decided #1199: B: Release now\nBefore Friday.\n\n---\nWhy we ask.\n\n---\nMore text."),
            item(12, "Answered, no description", status="done", rows=[row], notes="Decided #1199: B"),
            item(13, "Custom", status="done", rows=[row], notes="Why we ask.\n\n---\nCustom answer #1200:\nmy own text"),
            item(14, "Context kept", status="done", rows=[row], notes="Decided #1199: B\n\n---\nold", meta={"context": "Context text."}),
        )})
    data = server.get("/api/decisions?project=demo", headers=IDENTITY)[2]
    assert {c["id"]: c["description"] for c in data["open"]} == {1: "Why we ask.\n\n- one\n- two", 2: "The **context**.", 3: None, 4: "From notes."}
    assert {h["id"]: h["description"] for h in data["history"]} == {11: "Why we ask.\n\n---\nMore text.", 12: None, 13: "Why we ask.", 14: "Context text."}


def test_a_read_only_card_carries_its_description_too(fake_server):
    server, world, fake = fake_server
    fake.set(version={"project": "demo"}, commands={"projects": [{"project": "demo", "backend": "sqlite"}],
                                                    "decisions": decisions_reply(item(1, "Legacy", notes="Old text.", meta={"options": None, "default": "do it"}))})
    (card,) = server.get("/api/decisions?project=demo")[2]["open"]
    assert card["read_only"] == "legacy" and card["description"] == "Old text."


def test_a_picture_of_a_decision_is_read_with_gh_and_no_other_file(world, tmp_path):
    link, other = "https://github.com/o/r/blob/main/a.png", "https://github.com/o/r/blob/main/secret.png"
    asked = world.decision("Like this?", context=f"[look]({link})")
    world.decision("Another", context=other)
    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    gh.write_text(f'#!/bin/sh\necho "$@" >> {tmp_path}/gh.log\nprintf "\\211PNG\\r\\n\\032\\nabc"\n')
    gh.chmod(0o755)
    proc, port = start(app_env(world.home, world.providers, PATH=f"{gh.parent}:{os.environ['PATH']}"))
    try:
        app = Server(world, proc, port)
        assert [c["pictures"] for c in app.get("/api/decisions?project=demo")[2]["open"] if c["id"] == asked] == [[link]]
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        conn.request("GET", f"/api/picture?project=demo&task={asked}&link={link}")
        res = conn.getresponse()
        assert (res.status, res.getheader("Content-Type"), res.getheader("X-Content-Type-Options"), res.read()) == (200, "image/png", "nosniff", b"\x89PNG\r\n\x1a\nabc")
        conn.close()
        for query in (f"task={asked}&link={other}", f"link={link}", f"task={asked}"):
            status, _, body = app.get(f"/api/picture?project=demo&{query}")
            assert (status, body["error"]) == (404, "no_picture")
        assert (tmp_path / "gh.log").read_text().splitlines() == ["api -H Accept: application/vnd.github.raw repos/o/r/contents/a.png?ref=main"]
    finally:
        stop(proc)


SETTINGS = [str(RUN_PY.parent / "config"), "show", "--details"]


def test_the_settings_of_a_project_come_from_its_own_command(world, server):
    (world.work / ".agentic-team.toml").write_text('taskgraph.project = "demo"\n[sessions]\nmax_parallel = 4\n')
    world.register(settings=SETTINGS)
    status, _, body = server.get("/api/settings?project=demo")
    assert (status, body["provider"], body["file"], body["problems"]) == (200, "ok", ".agentic-team.toml", [])
    keys = {(s["name"], k["name"]): k for s in body["sections"] for k in s["keys"]}
    assert (keys["sessions", "max_parallel"]["value"], keys["sessions", "max_parallel"]["source"]) == (4, ".agentic-team.toml")
    assert keys["merge", "mode"]["source"] is None


CHANGE = [str(RUN_PY.parent / "config"), "set"]


def parallel_of(server):
    body = server.get("/api/settings?project=demo", IDENTITY)[2]
    return body["editable"], next(k for s in body["sections"] for k in s["keys"] if k["name"] == "max_parallel")


def test_the_operator_changes_a_setting_and_restores_it(world, server):
    tracked = 'taskgraph.project = "demo"\n[sessions]\nmax_parallel = 4\n'
    (world.work / ".agentic-team.toml").write_text(tracked)
    world.register(settings=SETTINGS, change_settings=CHANGE)
    world.gate()
    ask = {"section": "sessions", "key": "max_parallel", "was": 4}
    status, reply = server.post("settings", {**ask, "value": 6})
    assert (status, reply["state"]) == (200, "saved")
    editable, row = parallel_of(server)
    assert (editable, row["value"], row["source"], row["edit"]["restore"]) == (True, 6, ".agentic-team.local.toml", 4)
    status, reply = server.post("settings", {**ask, "value": 5})
    assert (status, reply["state"]) == (409, "changed")
    status, reply = server.post("settings", {**ask, "was": 6, "value": 99})
    assert (status, reply["state"]) == (400, "refused") and "from 1 to 30" in reply["message"]
    assert server.post("settings", {**ask, "was": 6, "reset": True})[0] == 200
    assert parallel_of(server)[1]["source"] == ".agentic-team.toml"
    assert (world.work / ".agentic-team.toml").read_text() == tracked


@pytest.mark.parametrize("deciders, sent, code", [
    ((LOGIN,), {"identity": False}, "no_identity"),
    ((LOGIN,), {"origin": "https://evil.example"}, "origin"),
    ((LOGIN,), {"csrf": False}, "csrf"),
    ((LOGIN,), {"content_type": "text/plain"}, "content_type"),
    (("someone@else.example",), {}, "not_allowed"),
])
def test_a_setting_changes_only_for_the_operator_on_the_page(world, server, deciders, sent, code):
    (world.work / ".agentic-team.toml").write_text('taskgraph.project = "demo"\n')
    world.register(settings=SETTINGS, change_settings=CHANGE)
    world.gate(deciders)
    status, reply = server.post("settings", {"section": "sessions", "key": "max_parallel", "was": 2, "value": 3}, **sent)
    assert (reply["state"], reply["code"]) == ("refused", code) and status in (403, 415)
    assert not (world.work / ".agentic-team.local.toml").exists()


def test_settings_are_read_only_without_a_command_that_changes_them(world, server):
    (world.work / ".agentic-team.toml").write_text('taskgraph.project = "demo"\n')
    world.register(settings=SETTINGS)
    world.gate()
    assert parallel_of(server)[0] is False
    assert server.post("settings", {"section": "sessions", "key": "max_parallel", "was": 2, "value": 3})[1]["code"] == "no_handler"
    world.register(settings=SETTINGS, change_settings=[sys.executable, "-c", "import sys; sys.exit('boom')"])
    status, reply = server.post("settings", {"section": "sessions", "key": "max_parallel", "was": 2, "value": 3})
    assert (status, reply["state"]) == (502, "failed") and "boom" not in reply["message"]


def test_a_project_without_a_settings_command_has_none(world, server):
    world.register()
    assert server.get("/api/settings?project=demo")[2]["provider"] == "none"
    world.register(settings=["/no/such/command"])
    assert server.get("/api/settings?project=demo")[2]["provider"] == "none"


@pytest.mark.parametrize("script, error", [
    ("import sys; sys.exit('boom')", "provider failed: boom"),
    ("print('no json')", "provider failed: invalid JSON"),
    ("print('{\"version\": 2, \"sections\": []}')", "provider failed: unexpected reply"),
])
def test_a_settings_command_that_fails_says_why(world, server, script, error):
    world.register(settings=[sys.executable, "-c", script])
    body = server.get("/api/settings?project=demo")[2]
    assert (body["provider"], body["error"], body["sections"]) == ("failed", error, [])
