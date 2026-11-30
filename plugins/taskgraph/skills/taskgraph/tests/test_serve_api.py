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

pytestmark = pytest.mark.sqlite_only("starts tg serve on its own SQLite database")

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "tg.py"
LOGIN = "owner@example.com"
PROOF = "proof-0123456789"
ORIGIN = "https://gate.example.ts.net"
IDENTITY = {"X-Page-Gate-Login": LOGIN, "X-Page-Gate-Proof": PROOF}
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

    def tg(self, *args, project="demo"):
        done = subprocess.run([sys.executable, str(SCRIPT), "--db", str(self.db), "--project", project, "--json", *args], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
        return json.loads(done.stdout) if done.stdout.strip() else None

    def provider(self, **config):
        (self.state / "provider.json").write_text(json.dumps(config))

    def handler(self, **config):
        (self.state / "handler.json").write_text(json.dumps(config))

    def register(self, project="demo", handler=True, sessions=None, decide=None):
        data = {
            "version": 1, "project": project, "cwd": str(self.work),
            "sessions": sessions or [sys.executable, str(HERE / "fake_provider.py"), str(self.state)],
            "written_by": "tests",
        }
        if handler:
            data["decide"] = decide or [sys.executable, str(HERE / "fake_handler.py"), str(self.state)]
        (self.providers / f"{project}.json").write_text(json.dumps(data))

    def gate(self, deciders=(LOGIN,), origin=ORIGIN):
        folder = self.home / ".taskgraph"
        (folder / "gate-proof").write_text(PROOF + "\n")
        (folder / "serve.toml").write_text(f'[serve]\norigin = "{origin}"\n\n[deciders]\noperator = {json.dumps(list(deciders))}\n')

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

    def post(self, decision, body, *, identity=True, origin=ORIGIN, csrf=True, content_type="application/json", headers=None):
        head = {"Content-Type": content_type, **(IDENTITY if identity else {}), **({"Origin": origin} if origin else {}), **({"X-Taskgraph-CSRF": csrf if isinstance(csrf, str) else self.csrf} if csrf else {}), **(headers or {})}
        data = body if isinstance(body, (bytes, str)) else json.dumps(body, ensure_ascii=False)
        status, _, text = self.request("POST", f"/api/decisions/{decision}/answer", data.encode() if isinstance(data, str) else data, head)
        return status, json.loads(text)


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setenv("TASKGRAPH_TODAY", "2026-10-13")


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


@pytest.fixture
def server(world):
    env = dict(os.environ, HOME=str(world.home), TASKGRAPH_PROVIDERS=str(world.providers), TASKGRAPH_PROVIDER_TIMEOUT="1.5", TASKGRAPH_HANDLER_TIMEOUT="1.5")
    world.tg("add", "Seed")
    proc = subprocess.Popen([sys.executable, str(SCRIPT), "--db", str(world.db), "--project", "demo", "serve", "--no-open", "--port", "0"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
    url = proc.stdout.readline().strip()
    yield Server(world, proc, int(re.search(r":(\d+)/", url)[1]))
    proc.terminate()
    proc.communicate(timeout=5)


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
    status, head, page = server.get("/graph")
    assert status == 200 and '"live": true' in page and "content-security-policy" not in head
    assert {n["title"] for n in server.get("/data.json")[2]["nodes"]} == {"Seed"}
    assert server.get("/version")[2]["app"] == "taskgraph"


def test_every_route_checks_the_host(server):
    for method, path in [("GET", "/"), ("GET", "/graph"), ("GET", "/version"), ("GET", "/data.json"), ("GET", "/api/live"), ("GET", "/api/decisions"), ("GET", "/assets/x.js"), ("POST", "/api/decisions/1/answer")]:
        for host in ("evil.example", f"127.0.0.1:{server.port + 1}", "127.0.0.1", f"evil.example:{server.port}"):
            assert server.request(method, path, headers={"Host": host})[0] == 421, (method, path, host)
    assert server.request("GET", "/version", headers={"Host": f"localhost:{server.port}"})[0] == 200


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


def test_a_slow_provider_does_not_delay_the_graph(server, world):
    world.provider(sleep=1.2)
    world.register()
    slow = threading.Thread(target=server.get, args=("/api/live?project=demo",))
    slow.start()
    time.sleep(0.2)
    began = time.time()
    server.get("/version")
    server.get("/data.json")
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
