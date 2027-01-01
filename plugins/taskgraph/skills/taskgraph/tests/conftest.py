import os
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "scripts"))

from fake_gh import Fake  # noqa: E402


def no_browser(reason):
    """Skip a test that needs a browser. CI sets TASKGRAPH_BROWSER_TESTS=required in the job that runs them, so there it fails."""
    if os.environ.get("TASKGRAPH_BROWSER_TESTS") == "required":
        pytest.fail(reason)
    pytest.skip(reason, allow_module_level=True)


CONFIG = """version = 1

[projects.demo]
backend = "github"
repo = "o/demo"
cache = "{cache}"

[projects.demo.meta]
local = ["sessions", "session", "cleanup_kept", "host_rebase"]
deferred = ["tokens", "model", "started_at"]

[projects.demo.results]
local = ["ack", "steer"]
"""


# The test files that run against the store of --backend. Every other file picks its own store, so it runs the same on both.
BACKEND_MODULES = ("test_tg", "test_contract", "test_snapshot_apply")


def pytest_addoption(parser):
    parser.addoption("--backend", default="sqlite", choices=("sqlite", "github-fake"),
                     help="the store that the files in BACKEND_MODULES run against; github-fake runs only those files")
    parser.addoption("--shard", default="1/1", help="I/N: run every Nth test, from the Ith; CI splits the suite over N runners")


def pytest_configure(config):
    config.addinivalue_line("markers", "sqlite_only(reason): the test needs something only the local SQLite store has; skipped on --backend=github-fake")


def keep_shard(config, items):
    index, count = (int(n) for n in config.getoption("--shard").split("/"))
    if not 1 <= index <= count:
        raise pytest.UsageError(f"--shard {index}/{count}: I must be from 1 to N")
    kept = items[index - 1::count]
    config.hook.pytest_deselected(items=[i for n, i in enumerate(items) if n % count != index - 1])
    items[:] = kept


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    if config.getoption("--backend") != "github-fake":
        keep_shard(config, items)
        return
    config.hook.pytest_deselected(items=[i for i in items if i.module.__name__ not in BACKEND_MODULES])
    items[:] = [i for i in items if i.module.__name__ in BACKEND_MODULES]
    for item in items:
        mark = item.get_closest_marker("sqlite_only")
        if mark:
            item.add_marker(pytest.mark.skip(reason=f"sqlite_only: {mark.args[0] if mark.args else ''}"))
    keep_shard(config, items)


@pytest.fixture
def fake(tmp_path, monkeypatch):
    # One fake GitHub repository o/demo; every `gh` call of this process goes to it.
    fake = Fake.create(tmp_path / "gh.json", repo="o/demo")
    monkeypatch.setenv("FAKE_GH_STATE", str(fake.path))
    monkeypatch.setenv("TASKGRAPH_GH", f"{sys.executable} -I {HERE / 'fake_gh.py'}")
    monkeypatch.setenv("TASKGRAPH_GH_PACE", "0")
    return fake


@pytest.fixture(autouse=True)
def backend(request, tmp_path, monkeypatch):
    # No test is routed by a stray .taskgraph.toml. On --backend=github-fake, the files in BACKEND_MODULES run against a fake repository: project demo is mapped to it.
    monkeypatch.setenv("TASKGRAPH_CONFIG", "")
    if request.config.getoption("--backend") != "github-fake" or request.module.__name__ not in BACKEND_MODULES:
        return
    state = Fake.create(tmp_path / "github-fake.json", repo="o/demo")
    config = tmp_path / "github-fake.toml"
    config.write_text(CONFIG.format(cache=tmp_path / "t.db"), encoding="utf-8")  # the cache is where tests/test_tg.py looks for its database
    monkeypatch.setenv("TASKGRAPH_CONFIG", str(config))
    monkeypatch.setenv("FAKE_GH_STATE", str(state.path))
    monkeypatch.setenv("TASKGRAPH_GH", f"{sys.executable} -I {HERE / 'fake_gh.py'}")
    monkeypatch.setenv("TASKGRAPH_GH_PACE", "0")


@pytest.fixture
def fake_state(request):
    # the fake GitHub repository of the current test (--backend=github-fake)
    if request.config.getoption("--backend") != "github-fake":
        pytest.skip("needs the fake GitHub")
    return Fake(os.environ["FAKE_GH_STATE"])
