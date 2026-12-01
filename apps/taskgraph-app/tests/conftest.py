import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
APP = HERE.parent
REPO = APP.parent.parent
sys.path.insert(0, str(APP / "server"))

PLUGIN = REPO / "plugins" / "taskgraph" / "skills" / "taskgraph"
PLUGIN_TG = PLUGIN / "scripts" / "tg.py"
FAKE_GH = PLUGIN / "tests" / "fake_gh.py"
RUN_PY = REPO / "plugins" / "agentic-team" / "scripts" / "run.py"
FAKE_TG = HERE / "fake_tg.py"
SHIM = HERE / "tg_shim.py"


def real_tg():
    """The tg the app tests read with: the plugin's own tg.py when it already answers `version` with contract 1, else the shim."""
    given = os.environ.get("TASKGRAPH_TEST_TG")  # a tg.py to read with, for running the suite against another checkout's contract
    if given:
        return Path(given)
    done = subprocess.run([sys.executable, str(PLUGIN_TG), "--json", "--project=probe", "version"], capture_output=True, text=True,
                          env={**os.environ, "TASKGRAPH_DB": os.devnull + ".none", "TASKGRAPH_CONFIG": ""})
    try:
        if done.returncode == 0 and json.loads(done.stdout).get("contract") == 1:
            return PLUGIN_TG
    except ValueError:
        pass
    return SHIM


TG_FOR_TESTS = real_tg()


class FakeTg:
    """The folder that steers tests/fake_tg.py, and its call log."""

    def __init__(self, folder: Path):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.set()

    def set(self, version=None, commands=None, **more):
        data = {"version": {"name": "taskgraph", "version": "1.26.0", "contract": 1, "project": "p", "token": "s:1",
                            "store": {"backend": "sqlite", "stale": False, "error": None, "refreshed_at": None}, **(version or {})},
                "commands": {"decisions": {"contract": 1, "project": "p", "token": "s:1", "decisions": []},
                             "graph-data": {"contract": 1, "token": "s:1", "nodes": [], "edges": [], "projects": [], "live": True},
                             "projects": [], "graph": "<html>graph</html>", **(commands or {})}, **more}
        (self.folder / "fake.json").write_text(json.dumps(data))
        return self

    def update(self, **change):
        data = json.loads((self.folder / "fake.json").read_text())
        for key, value in change.items():
            if isinstance(value, dict) and isinstance(data.get(key), dict):
                data[key].update(value)
            else:
                data[key] = value
        (self.folder / "fake.json").write_text(json.dumps(data))

    def calls(self, command=None):
        path = self.folder / "calls.jsonl"
        rows = [json.loads(l) for l in path.read_text().splitlines()] if path.exists() else []
        starts = [r for r in rows if "argv" in r]
        ends = {r["pid"]: r["end"] for r in rows if "end" in r}
        for r in starts:
            r["end"] = ends.get(r["pid"])
        return [r for r in starts if command is None or r["command"] == command]


@pytest.fixture
def fake(tmp_path):
    return FakeTg(tmp_path / "fake-tg")
