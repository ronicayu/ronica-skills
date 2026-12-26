import json
import os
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


# The tg the app tests read with: the plugin's own tg.py, or the one that TASKGRAPH_TEST_TG names (another checkout's, for example).
TG_FOR_TESTS = Path(os.environ.get("TASKGRAPH_TEST_TG") or PLUGIN_TG)


class FakeTg:
    """The folder that steers tests/fake_tg.py, and its call log."""

    def __init__(self, folder: Path):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.set()

    def set(self, version=None, commands=None, **more):
        data = {"version": {"name": "taskgraph", "version": "1.30.0", "contract": 1, "project": "p", "token": "s:1",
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


def pytest_configure(config):
    config.addinivalue_line("markers", "xdist_group(name): pytest-xdist runs the tests of one group in one worker; without the plugin it does nothing")


@pytest.fixture
def fake(tmp_path):
    return FakeTg(tmp_path / "fake-tg")
