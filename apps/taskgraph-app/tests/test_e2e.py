"""The app answers a decision for real, on two projects: agentic-team's `run session --json` and `run decide` through the provider file
that run.py writes, the app reading Taskgraph through tg --json. One project is in the default SQLite store; the other is on the fake
GitHub of the taskgraph tests, with its .taskgraph.toml recorded as `taskgraph_config`. No fakes between the app and agentic-team.

Each test builds temporary git repositories, a database, a fake GitHub repository and a HOME (with the page-gate proof and serve.toml),
starts the app on a free port with that HOME and sends the requests that page-gate would forward. A fake `claude` lists no sessions.
The app reads and the tests write through the plugin's own tg.py; run.py is agentic-team's.
"""
import http.client
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap

import pytest

from conftest import APP, FAKE_GH, PLUGIN_TG, REPO, RUN_PY, TG_FOR_TESTS

ENTRY = str(APP / "server" / "taskgraph-app")
LOGIN, PROOF, ORIGIN = "owner@example.com", "proof-0123456789", "https://gate.example.ts.net"
IDENTITY = {"X-Page-Gate-Login": LOGIN, "X-Page-Gate-Proof": PROOF}
FAKE_CLAUDE = "#!/bin/sh\nif [ \"$1\" = agents ]; then echo '[]'; fi\nexit 0\n"
TOML = """version = 1

[projects.hub]
backend = "github"
repo = "o/demo"
cache = "{cache}"
cache_ttl = 0

[projects.hub.meta]
local = ["sessions", "session", "cleanup_kept", "host_rebase"]
deferred = ["tokens", "model", "started_at"]

[projects.hub.results]
local = ["ack", "steer"]
"""
spec = importlib.util.spec_from_file_location("taskgraph_fake_gh", str(FAKE_GH))
fake_gh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fake_gh)


class Project:
    """One temporary git repository with agentic-team's config, and the environment that its commands run with."""

    def __init__(self, world, name, env):
        self.name, self.env = name, env
        self.root = os.path.join(world.dir, name)
        os.makedirs(os.path.join(self.root, ".agentic-team"))
        for args in (["init", "-q", "-b", "main"], ["config", "user.name", "t"], ["config", "user.email", "t@example.com"],
                     ["commit", "-q", "--allow-empty", "-m", "base", "--no-gpg-sign"]):
            subprocess.run(["git", "-C", self.root, *args], check=True, capture_output=True)
        with open(os.path.join(self.root, ".git", "info", "exclude"), "a") as fh:
            fh.write(".agentic-team/\n.agentic-team.toml\n.taskgraph.toml\n")
        with open(os.path.join(self.root, ".agentic-team.toml"), "w") as fh:
            fh.write(f'[taskgraph]\nproject = "{name}"\n[sessions]\ntimezone = "UTC"\n')

    def tg(self, *args, stdin=None):
        out = subprocess.run([sys.executable, str(PLUGIN_TG), "--project", self.name, "--json", *args], capture_output=True, text=True, env=self.env, cwd=self.root, input=stdin)
        assert out.returncode == 0, out.stderr
        return json.loads(out.stdout)

    def events(self, *args, env=None):
        out = subprocess.run([sys.executable, str(RUN_PY), "--root", self.root, "--json", *args], capture_output=True, text=True, cwd=self.root, env=env or self.env)
        assert out.returncode == 0, out.stdout + out.stderr
        return json.loads(out.stdout)

    def build(self):
        """A task in progress, a task that waits, and an operator decision that blocks the second."""
        self.working = self.tg("add", "Write the docs")["id"]
        self.tg("start", str(self.working))
        self.task = self.tg("add", "Build the editor", "--meta", "scope=src/", "verify=make test", "estimate=1")["id"]
        self.decision = self.events("add", "Ship or migrate first?", "--type", "decision", "--meta", "decider=operator", "--option", "A=Migrate first",
                                    "--option", "B=Ship first", "--recommend", "A", "--default", "B", "--long-term", "A, because the old format costs every feature",
                                    "--due-at", "2099-01-01T18:00", "--notes", "Why we ask.", "--blocks", str(self.task))[0]["task"]

    def ready(self):
        return [t["id"] for t in self.tg("ready")]

    def decided_lines(self):
        return [e for e in self.events("record") if e["event"] == "decided" and e["task"] == self.decision]


class World:
    def __init__(self):
        tmp = tempfile.TemporaryDirectory()
        self.tmp = tmp
        self.dir = os.path.realpath(tmp.name)
        self.home, self.bin = os.path.join(self.dir, "home"), os.path.join(self.dir, "bin")
        os.makedirs(os.path.join(self.home, ".taskgraph"))
        os.makedirs(self.bin)
        with open(os.path.join(self.bin, "claude"), "w") as fh:
            fh.write(FAKE_CLAUDE)
        os.chmod(os.path.join(self.bin, "claude"), 0o755)
        with open(os.path.join(self.home, ".taskgraph", "gate-proof"), "w") as fh:
            fh.write(PROOF + "\n")
        os.chmod(os.path.join(self.home, ".taskgraph", "gate-proof"), 0o600)  # the app refuses a proof that others can read
        self.db = os.path.join(self.dir, "tasks.db")
        with open(os.path.join(self.home, ".taskgraph", "serve.toml"), "w") as fh:
            fh.write(textwrap.dedent(f"""\
                [app]
                default_db = "{self.db}"

                [serve]
                origin = "{ORIGIN}"

                [deciders]
                operator = ["{LOGIN}"]
                """))
        self.fake = fake_gh.Fake.create(os.path.join(self.dir, "gh.json"), repo="o/demo")
        base = {k: v for k, v in os.environ.items() if not k.startswith(("TASKGRAPH_", "CLAUDE_", "GH_", "GITHUB_", "FAKE_"))}
        base.update({"HOME": self.home, "PATH": self.bin + os.pathsep + os.environ.get("PATH", "")})
        self.base = base
        self.local = Project(self, "demo", {**base, "TASKGRAPH_DB": self.db})
        self.hub = Project(self, "hub", {**base, "FAKE_GH_STATE": self.fake.path, "TASKGRAPH_GH_PACE": "0", "TASKGRAPH_GH": f"{sys.executable} -I {FAKE_GH}"})
        with open(os.path.join(self.hub.root, ".taskgraph.toml"), "w") as fh:
            fh.write(TOML.format(cache=os.path.join(self.dir, "hub-cache.db")))
        self.local.build()
        self.hub.build()
        self.start()

    def start(self):
        env = {**self.base, "TASKGRAPH_TG": str(TG_FOR_TESTS), "TASKGRAPH_APP_TEST_ENV": "FAKE_GH_STATE,TASKGRAPH_GH,TASKGRAPH_GH_PACE",
               **{k: self.hub.env[k] for k in ("FAKE_GH_STATE", "TASKGRAPH_GH", "TASKGRAPH_GH_PACE")}, "TASKGRAPH_HANDLER_TIMEOUT": "40"}
        self.proc = subprocess.Popen([sys.executable, ENTRY, "--port", "0", "--rescan", "0", "--version-ttl", "0", "--projects-ttl", "0"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
        self.port = int(re.search(r":(\d+)/", self.proc.stdout.readline())[1])
        self.csrf = re.search(r'name="tg-csrf" content="([^"]+)"', self.request("GET", "/")[1])[1]

    def stop(self):
        self.proc.terminate()
        self.proc.communicate(timeout=10)
        self.tmp.cleanup()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=90)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            res = conn.getresponse()
            return res.status, res.read().decode("utf-8")
        finally:
            conn.close()

    def get(self, path, identity=True):
        status, text = self.request("GET", path, headers=IDENTITY if identity else {})
        assert status == 200, text
        return json.loads(text)

    def answer(self, project, body, identity=True):
        head = {"Content-Type": "application/json", "Origin": ORIGIN, "X-Taskgraph-CSRF": self.csrf, **(IDENTITY if identity else {})}
        status, text = self.request("POST", f"/api/decisions/{project.decision}/answer?project={project.name}", json.dumps(body).encode(), head)
        return status, json.loads(text)

    def card(self, project):
        return self.get(f"/api/decisions?project={project.name}")


# The tests that share `world` stay in one pytest-xdist worker (--dist loadgroup), so it is built once.
shares_world = pytest.mark.xdist_group("world")


@pytest.fixture(scope="module")
def world():
    w = World()
    yield w
    w.stop()


@pytest.fixture
def fresh():
    w = World()
    yield w
    w.stop()


@shares_world
def test_the_registrations_name_the_plugin_and_the_github_one_records_its_config(world):
    for project in (world.local, world.hub):
        with open(os.path.join(world.home, ".taskgraph", "providers", f"{project.name}.json")) as fh:
            reg = json.load(fh)
        assert (reg["sessions"][1:], reg["decide"][1:], reg["cwd"]) == (["session", "--json"], ["decide"], project.root)
    assert "taskgraph_config" not in json.load(open(os.path.join(world.home, ".taskgraph", "providers", "demo.json")))
    assert json.load(open(os.path.join(world.home, ".taskgraph", "providers", "hub.json")))["taskgraph_config"] == os.path.join(world.hub.root, ".taskgraph.toml")


@shares_world
def test_the_switcher_lists_the_sqlite_project_and_the_github_project(world):
    assert world.get("/api/projects") == [{"name": "demo", "backend": "sqlite", "error": None}, {"name": "hub", "backend": "github", "error": None}]
    data = world.card(world.hub)
    assert data["store"]["backend"] == "github" and [p["name"] for p in data["projects"]] == ["demo", "hub"]


@shares_world
@pytest.mark.parametrize("which", ["local", "hub"])
def test_live_calls_the_session_provider_of_the_project_with_its_environment(world, which):
    project = getattr(world, which)
    live = world.get(f"/api/live?project={project.name}")
    assert (live["provider"], live["error"]) == ("ok", None)
    assert [(t["id"], t["sessions"]) for t in live["tasks"]] == [(project.working, [])]
    assert live["manager"] == {"online": False, "last_drain": None, "workers": 0}
    assert world.card(project)["manager"] == {"online": False, "last_drain": None}
    assert live["store"]["backend"] == ("github" if which == "hub" else "sqlite")


def test_live_passes_the_proof_of_the_worker_report_through(fresh):
    project = fresh.local
    tid = project.working
    entry = {"id": f"sess-task-{tid}-1", "kind": "task", "attempt": 1, "name": f"task-{tid}-1", "worktree": f"task-{tid}", "model": "sonnet"}
    project.tg("edit", str(tid), "--meta", "sessions=" + json.dumps([entry]), "attempt=1")
    body = ("Status: PASS\nSummary: Done.\nProof:\n- test: `tests/test_quota.py::test_over_limit_refused`: red at base, green at head\n"
            "- shot: `/abs/proof/task-1-1/banner.png`: the banner shows Quota reached\n- url: `https://example.com/runs/1`: the CI run\n")
    project.tg("result", "add", str(tid), "--kind", "task", "--attempt", "1", "--by", "worker", "--status", "PASS", "--body-file", "-", stdin=body)
    for path in (f"/api/live?project={project.name}", f"/api/live?project={project.name}&task={tid}"):
        (task,) = [t for t in fresh.get(path)["tasks"] if t["id"] == tid]
        proof = task["sessions"][0]["proof"]
        assert (proof["status"], [(i["kind"], i["ref"]) for i in proof["items"]]) == (
            "PASS", [("test", "tests/test_quota.py::test_over_limit_refused"), ("shot", "/abs/proof/task-1-1/banner.png"), ("url", "https://example.com/runs/1")])


@shares_world
def test_the_graph_page_of_each_project_is_served(world):
    for project in (world.local, world.hub):
        status, page = world.request("GET", f"/graph?project={project.name}")
        assert status == 200 and '"live": true' in page
        assert world.get(f"/data.json?project={project.name}")["live"] is True
    assert {n["title"] for n in world.get("/data.json?project=hub")["nodes"]} == {"Write the docs", "Build the editor", "Ship or migrate first?"}
    assert {n["project"] for n in world.get("/data.json?project=demo")["nodes"]} == {"demo"}


@pytest.mark.parametrize("which", ["local", "hub"])
def test_an_option_answered_on_the_page_releases_the_task_and_is_picked_up_once(fresh, which):
    project = getattr(fresh, which)
    (card,) = fresh.card(project)["open"]
    assert (card["id"], card["answerable"], [o["key"] for o in card["options"]], card["blocks_open"]) == (project.decision, True, ["A", "B"], 1)
    assert (card["asked_by"]["session"], card["urgency"], card["read_only"]) == ("manager", "later", None)
    # without gate headers the request is a local one (trust_localhost is on): it reads as the first decider, but the page-gate origin is no local origin
    assert fresh.get(f"/api/decisions?project={project.name}", identity=False)["local_login"] == LOGIN
    status, reply = fresh.answer(project, {"choice": "A", "note": "Before Friday."}, identity=False)
    assert (status, reply["code"]) == (403, "origin")
    assert project.task not in project.ready()

    status, reply = fresh.answer(project, {"choice": "A", "note": "Before Friday."})
    assert (status, reply["state"], reply["needs_replan"], reply["delivery"]) == (200, "recorded", False, "queued"), reply
    node = project.tg("show", str(project.decision))
    assert (node["status"], node["meta"]["decided_choice"], node["meta"]["decided_delivery"]) == ("done", "A", "queued")
    assert project.task in project.ready()
    if which == "hub":
        assert fresh.fake.state()["issues"][str(project.decision)]["state"] == "closed"  # the answer closed the issue on GitHub

    status, again = fresh.answer(project, {"choice": "B"})
    assert (status, again["state"], again["winner"]["choice"], again["winner"]["via"]) == (409, "already_decided", "A", "page")

    (line,) = project.decided_lines()
    assert 'A "Migrate first" (operator via page)' in line["detail"]
    assert project.decided_lines() == []
    data = fresh.card(project)
    (row,) = data["history"]
    assert (row["outcome"], row["choice"], row["label"], row["note"], row["via"], row["by_you"], row["delivery"]) == ("answered", "A", "Migrate first", "Before Friday.", "page", True, "queued")
    assert row["picked_up_at"] is not None


def test_an_answer_on_one_project_leaves_the_other_alone(fresh):
    status, _ = fresh.answer(fresh.hub, {"choice": "B"})
    assert status == 200
    assert len(fresh.card(fresh.local)["open"]) == 1 and fresh.card(fresh.hub)["open"] == []
    assert fresh.local.tg("show", str(fresh.local.decision))["status"] != "done"


@pytest.mark.parametrize("which", ["local", "hub"])
def test_a_custom_answer_keeps_the_task_blocked_until_the_manager_replans(fresh, which):
    project = getattr(fresh, which)
    status, reply = fresh.answer(project, {"choice": "custom", "custom": "Neither: export read-only first.\nAnswer: not a field"})
    assert (status, reply["state"], reply["needs_replan"]) == (200, "recorded", True), reply
    assert project.tg("show", str(project.decision))["status"] == "in_progress"
    assert project.task not in project.ready()
    page = fresh.card(project)
    assert (page["open"], [n["id"] for n in page["needs_replan"]]) == ([], [project.decision])
    assert page["history"][0]["custom"] == "Neither: export read-only first.\nAnswer: not a field"

    (line,) = project.decided_lines()
    assert "needs re-plan" in line["detail"]
    assert project.decided_lines() == []

    with open(os.path.join(project.root, ".agentic-team", "manager-session"), "w") as fh:
        fh.write("mgr-1\n")
    plan = os.path.join(fresh.dir, f"plan-{which}.md")
    with open(plan, "w") as fh:
        fh.write("Add an export task; keep the editor.\n")
    project.events("decide", str(project.decision), "--replanned", "--note-file", plan, "--via", "manager", env=dict(project.env, CLAUDE_CODE_SESSION_ID="mgr-1"))
    assert project.tg("show", str(project.decision))["status"] == "done"
    assert project.task in project.ready()
    page = fresh.card(project)
    assert page["needs_replan"] == []
    assert (page["history"][0]["outcome"], page["history"][0]["needs_replan"]) == ("custom", False)
    assert page["history"][0]["replanned_at"] is not None


@pytest.mark.parametrize("which", ["local", "hub"])
def test_a_direct_answer_at_127_0_0_1_is_recorded_as_the_first_decider_by_run_py(fresh, which):
    project = getattr(fresh, which)
    page = fresh.request("GET", f"/api/decisions?project={project.name}")
    data = json.loads(page[1])
    assert data["answerable"] is True and data["local_login"] == LOGIN and data["open"][0]["description"] == "Why we ask."
    origin = f"http://127.0.0.1:{fresh.port}"
    head = {"Content-Type": "application/json", "Origin": origin, "X-Taskgraph-CSRF": fresh.csrf}
    status, text = fresh.request("POST", f"/api/decisions/{project.decision}/answer?project={project.name}", json.dumps({"choice": "B"}).encode(), head)
    reply = json.loads(text)
    assert (status, reply["state"]) == (200, "recorded"), reply
    node = project.tg("show", str(project.decision))
    assert (node["status"], node["meta"]["decided_choice"], node["meta"]["decided_by"]) == ("done", "B", "operator")
    (line,) = project.decided_lines()
    assert 'B "Ship first" (operator via page)' in line["detail"]


def test_a_fresh_install_answers_a_decision_over_127_0_0_1_with_local_trust(tmp_path):
    """install.sh into an empty HOME writes serve.toml; the app then takes a direct answer, and run.py decide accepts that login."""
    import shutil
    import types

    home = tmp_path / "home"
    bin_dir = tmp_path / "bin"
    home.mkdir()
    bin_dir.mkdir()
    (bin_dir / "claude").write_text(FAKE_CLAUDE)
    (bin_dir / "claude").chmod(0o755)
    (home / ".gitconfig").write_text("[user]\n\temail = fresh.mac@example.com\n")
    checkout = tmp_path / "checkout"
    shutil.copytree(APP, checkout, ignore=shutil.ignore_patterns("node_modules", "__pycache__", "test-results", "playwright-report", "web"))
    base = {k: v for k, v in os.environ.items() if not k.startswith(("TASKGRAPH_", "CLAUDE_", "GH_", "GITHUB_", "FAKE_", "XDG_"))}
    base.update({"HOME": str(home), "PATH": str(bin_dir) + os.pathsep + os.environ.get("PATH", ""), "TASKGRAPH_TG": str(TG_FOR_TESTS), "TASKGRAPH_APP_PYTHON": sys.executable})
    done = subprocess.run(["bash", str(checkout / "install" / "install.sh")], capture_output=True, text=True, env=base)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "serve.toml: wrote" in done.stdout and "fresh.mac@example.com" in done.stdout
    assert (home / ".taskgraph" / "serve.toml").read_text() == '[deciders]\noperator = ["fresh.mac@example.com"]\n'

    project = Project(types.SimpleNamespace(dir=str(tmp_path)), "demo", {**base, "TASKGRAPH_DB": str(home / ".taskgraph" / "tasks.db")})
    project.build()
    project.events("record")  # registers the project: the provider file names `run.py decide`
    proc = subprocess.Popen([sys.executable, str(home / ".taskgraph" / "app" / "current" / "server" / "taskgraph-app"), "--port", "0", "--rescan", "0", "--version-ttl", "0", "--projects-ttl", "0"],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env={k: v for k, v in base.items() if k != "TASKGRAPH_DB"})
    try:
        port = int(re.search(r":(\d+)/", proc.stdout.readline())[1])

        def request(method, path, body=None, headers=None):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=90)
            try:
                conn.request(method, path, body=body, headers=headers or {})
                res = conn.getresponse()
                return res.status, res.read().decode("utf-8")
            finally:
                conn.close()

        csrf = re.search(r'name="tg-csrf" content="([^"]+)"', request("GET", "/")[1])[1]
        data = json.loads(request("GET", "/api/decisions?project=demo")[1])
        assert data["answerable"] is True and data["local_login"] == "fresh.mac@example.com"
        head = {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}", "X-Taskgraph-CSRF": csrf}
        status, text = request("POST", f"/api/decisions/{project.decision}/answer?project=demo", json.dumps({"choice": "A"}).encode(), head)
        assert (status, json.loads(text)["state"]) == (200, "recorded"), text
        node = project.tg("show", str(project.decision))
        assert (node["status"], node["meta"]["decided_choice"]) == ("done", "A")
        (row,) = [r for r in project.tg("result", "ls", str(project.decision), "--kind", "decision")]
        assert row["author"] == "operator"
    finally:
        proc.terminate()
        proc.communicate(timeout=10)
