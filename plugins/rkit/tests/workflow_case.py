"""What the flow tests of the workflow commands share: a temporary repository with the workflow policy on, a temporary Taskgraph
database, a fake `claude`, and the calls of run.py and tg."""

import json
import os
import sys
import tempfile
import textwrap
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
TG = os.path.join(os.path.dirname(PLUGIN), "taskgraph", "skills", "taskgraph", "scripts", "tg.py")
sys.path.insert(0, os.path.join(PLUGIN, "scripts"))

import test_run as T  # noqa: E402

SHA = "a" * 40
NOTES = "Why: users need it.\n- [ ] first behaviour\n- [ ] second behaviour"


class WorkflowCase(unittest.TestCase):
    claude = T.FAKE_NO_SESSIONS  # the text of the fake `claude`

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        self.root, self.home, self.bin = (os.path.join(self.dir, n) for n in ("repo", "home", "bin"))
        for path in (self.root, self.home, self.bin):
            os.makedirs(path)
        T.copy_repository(self.root)
        with open(os.path.join(self.bin, "claude"), "w") as fh:
            fh.write(self.claude)
        os.chmod(os.path.join(self.bin, "claude"), 0o755)
        self.config("")
        self.env = {**os.environ, "HOME": self.home, "TASKGRAPH_DB": os.path.join(self.dir, "tasks.db"),
                    "PATH": self.bin + os.pathsep + os.environ.get("PATH", ""), "CLAUDE_CONFIG_DIR": os.path.join(self.home, "claude")}
        self.env.pop("TASKGRAPH_TG", None)

    def config(self, extra, policy="", enabled=True, timezone="UTC"):
        with open(os.path.join(self.root, ".agentic-team.toml"), "w") as fh:
            fh.write(f'[taskgraph]\nproject = "demo"\n[sessions]\ntimezone = "{timezone}"\n'
                     f"[workflow_policy]\nenabled = {str(enabled).lower()}\n{policy}" + textwrap.dedent(extra))

    def project_workflow(self, name, text):
        folder = os.path.join(self.root, ".claude", "agentic-team", "workflows")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, f"{name}.md"), "w") as fh:
            fh.write(textwrap.dedent(text))

    def run_cmd(self, *args, pre=()):
        return T.run_command(["--root", self.root, "--tg", TG, *pre, *args], self.env, self.dir, os.path.join(self.dir, "logged", "transitions.jsonl"))

    def events(self, *args):
        out = self.run_cmd(*args, pre=["--json"])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        return json.loads(out.stdout)

    def refused(self, *args):
        out = self.run_cmd(*args)
        self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
        return out.stderr

    def tg(self, *args, stdin=None):
        code, stdout, stderr = T.tg_in_process(["--project", "demo", "--json", *args], self.env, stdin)
        self.assertEqual(code, 0, stderr)
        return json.loads(stdout)

    def node(self, tid):
        return self.tg("show", str(tid))

    def meta(self, tid):
        return self.node(tid)["meta"]

    def deps(self, tid):
        return sorted(d["id"] if isinstance(d, dict) else d for d in self.node(tid)["depends_on"])

    def instance(self, events):
        return next(e["task"] for e in events if e["event"] == "workflow-added")

    def record(self, inst):
        return self.meta(inst)["workflow_record"]

    def stage_entries(self, inst):
        """{stage id: its entry} of an instance, from its record."""
        return {e["id"]: e for e in self.record(inst)["stages"]}

    def stages(self, inst):
        """{stage id: task id} of an instance, from its record."""
        return {sid: e["task"] for sid, e in self.stage_entries(inst).items()}

    def approval(self, inst, stage):
        return self.stage_entries(inst)[stage]["approval_id"]

    def merge(self, tid):
        """Record a stage task as closed and merged, as `run.py merged` does."""
        self.tg("edit", str(tid), "--meta", "attempt=1", f"verdict_ref={SHA}", "verdict=test-verified", "sessions=[]")
        self.tg("done", str(tid))
        self.events("merged", str(tid), "--by", "operator")
