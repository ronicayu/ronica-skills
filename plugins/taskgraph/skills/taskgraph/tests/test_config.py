import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from tgstore.base import StoreError  # noqa: E402
from tgstore.config import cache_path, checkout_id, find_config, load_config, project_entry  # noqa: E402

GOOD = """
version = 1

[projects."demo"]
backend = "github"
repo = "acme/plan"

[projects."demo".meta]
local = ["sessions", "session"]
deferred = ["tokens"]

[projects."demo".results]
local = ["ack", "steer", "anything-new"]

[projects."other"]
backend = "github"
repo = "acme/other"
label = "tasks"
cache_ttl = 5
full_every = 60
lock_wait = 90
cache = "~/c/other.db"
claimant = "me"
"""


def write(folder, text=GOOD):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / ".taskgraph.toml"
    path.write_text(text, encoding="utf-8")
    return path


def git(*args, cwd):
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=cwd, check=True, capture_output=True)


def test_load_config_reads_every_key(tmp_path):
    config = load_config(write(tmp_path))
    demo, other = project_entry(config, "demo"), project_entry(config, "other")
    assert (demo.backend, demo.repo, demo.label, demo.cache_ttl, demo.full_every) == ("github", "acme/plan", "taskgraph", 30, 600)
    assert (demo.lock_wait, other.lock_wait) == (30, 90)
    assert demo.local == ("sessions", "session") and demo.deferred == ("tokens",)
    assert demo.local_results == ("ack", "steer", "anything-new") and other.local_results == ()
    assert (other.label, other.cache_ttl, other.full_every, other.cache, other.claimant) == ("tasks", 5, 60, "~/c/other.db", "me")
    assert project_entry(config, "unmapped") is None


def test_cache_path_default_and_override(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    config = load_config(write(tmp_path / "x"))
    assert cache_path(config.projects["demo"]) == tmp_path / ".taskgraph" / "cache" / "github" / "acme" / "plan.db"
    assert cache_path(config.projects["other"]) == tmp_path / "c" / "other.db"


def test_find_config_walks_up_from_a_subfolder(tmp_path, monkeypatch):
    monkeypatch.delenv("TASKGRAPH_CONFIG", raising=False)
    path = write(tmp_path / "repo")
    deep = tmp_path / "repo" / ".claude" / "worktrees" / "task-12" / "src"
    deep.mkdir(parents=True)
    assert find_config(deep) == path.resolve()


def test_find_config_nearest_file_wins(tmp_path, monkeypatch):
    monkeypatch.delenv("TASKGRAPH_CONFIG", raising=False)
    write(tmp_path)
    near = write(tmp_path / "a" / "b")
    (tmp_path / "a" / "b" / "c").mkdir()
    assert find_config(tmp_path / "a" / "b" / "c") == near.resolve()


def test_find_config_uses_the_main_checkout_of_a_worktree(tmp_path, monkeypatch):
    monkeypatch.delenv("TASKGRAPH_CONFIG", raising=False)
    main = tmp_path / "main"
    main.mkdir()
    git("init", "-q", cwd=main)
    git("commit", "-q", "--allow-empty", "-m", "x", cwd=main)
    path = write(main)  # not committed
    git("worktree", "add", "-q", str(tmp_path / "wt"), cwd=main)
    sub = tmp_path / "wt" / "sub"
    sub.mkdir()
    assert find_config(sub) == path.resolve()
    assert checkout_id(sub) == checkout_id(main)


def test_a_relative_cache_is_read_from_the_config_folder_and_shared_by_worktrees(tmp_path, monkeypatch):
    monkeypatch.delenv("TASKGRAPH_CONFIG", raising=False)
    main = tmp_path / "main"
    main.mkdir()
    git("init", "-q", cwd=main)
    text = GOOD.replace('repo = "acme/plan"', 'repo = "acme/plan"\ncache = ".cache/plan.db"')
    write(main, text)
    git("add", ".taskgraph.toml", cwd=main)
    git("commit", "-q", "-m", "x", cwd=main)
    git("worktree", "add", "-q", str(main / ".claude" / "worktrees" / "task-1"), cwd=main)
    want = main.resolve() / ".cache" / "plan.db"
    (main / "sub").mkdir()
    for cwd in (main / "sub", main / ".claude" / "worktrees" / "task-1", tmp_path):
        monkeypatch.chdir(cwd)
        path = find_config(main / ".claude" / "worktrees" / "task-1" if cwd == tmp_path else cwd)
        assert cache_path(load_config(path).projects["demo"]) == want, cwd
    plain = tmp_path / "plain"
    write(plain, text)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    assert cache_path(load_config(plain / ".taskgraph.toml").projects["demo"]) == plain.resolve() / ".cache" / "plan.db"


def test_find_config_starts_no_git_in_a_main_checkout_and_asks_git_when_git_dir_is_set(tmp_path, monkeypatch):
    import tgstore.config as module
    monkeypatch.delenv("TASKGRAPH_CONFIG", raising=False)
    main, elsewhere = tmp_path / "main", tmp_path / "elsewhere"
    (main / "sub").mkdir(parents=True)
    elsewhere.mkdir()
    git("init", "-q", cwd=main)
    git("init", "-q", cwd=elsewhere)
    path = write(elsewhere)
    asked = []
    real = module.subprocess.run
    monkeypatch.setattr(module.subprocess, "run", lambda argv, **kw: asked.append(argv) or real(argv, **kw))
    assert find_config(main / "sub") is None and asked == []
    monkeypatch.setenv("GIT_DIR", str(elsewhere / ".git"))
    assert find_config(main / "sub") == path.resolve() and len(asked) == 1


def test_a_linked_worktree_starts_no_git_and_gets_the_answer_git_gives(tmp_path, monkeypatch):
    import tgstore.config as module
    monkeypatch.delenv("TASKGRAPH_CONFIG", raising=False)
    main, bare = tmp_path / "main", tmp_path / "store.git"
    main.mkdir()
    git("init", "-q", cwd=main)
    git("commit", "-q", "--allow-empty", "-m", "x", cwd=main)
    git("clone", "-q", "--bare", str(main), str(bare), cwd=tmp_path)
    git("worktree", "add", "-q", str(tmp_path / "wt"), cwd=main)
    git("worktree", "add", "-q", "-b", "side", str(tmp_path / "of-bare"), cwd=bare)
    want = {tmp_path / "wt": write(main).resolve(), tmp_path / "of-bare": write(bare).resolve()}
    for wt in want:
        (wt / "sub").mkdir()
        assert module.linked_common_dir((wt / "sub").resolve(), {}) == module.git_common_dir(wt / "sub"), wt
    asked = []
    real = module.subprocess.run
    monkeypatch.setattr(module.subprocess, "run", lambda argv, **kw: asked.append(argv) or real(argv, **kw))
    for wt, path in want.items():
        assert find_config(wt / "sub") == path
    assert asked == []


def test_links_that_do_not_plainly_name_a_worktree_are_left_to_git(tmp_path):
    from tgstore.config import linked_common_dir
    main, wt = tmp_path / "main", tmp_path / "wt"
    main.mkdir()
    git("init", "-q", cwd=main)
    git("commit", "-q", "--allow-empty", "-m", "x", cwd=main)
    git("worktree", "add", "-q", str(wt), cwd=main)
    here, own = wt.resolve(), main / ".git" / "worktrees" / "wt"
    assert linked_common_dir(here, {}) == (main / ".git").resolve()
    for name in ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE"):
        assert linked_common_dir(here, {name: "/x"}) is None, name
    assert linked_common_dir(main.resolve(), {}) is None  # a main checkout
    git("init", "-q", "--bare", "inner", cwd=wt)
    assert linked_common_dir(here / "inner", {}) is None  # another repository, nearer than the link
    (own / "HEAD").rename(own / "HEAD.off")
    assert linked_common_dir(here, {}) is None  # git calls this worktree broken
    (own / "HEAD.off").rename(own / "HEAD")
    (own / "commondir").write_text("../nowhere\n", encoding="utf-8")
    assert linked_common_dir(here, {}) is None
    (own / "commondir").unlink()
    assert linked_common_dir(here, {}) is None  # a submodule's git directory has no commondir file
    (wt / ".git").write_text("something else\n", encoding="utf-8")
    assert linked_common_dir(here, {}) is None


def test_find_config_none_without_a_file(tmp_path, monkeypatch):
    monkeypatch.delenv("TASKGRAPH_CONFIG", raising=False)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    folder = tmp_path / "plain"
    folder.mkdir()
    assert find_config(folder) is None


def test_env_path_wins_and_empty_turns_the_config_off(tmp_path, monkeypatch):
    write(tmp_path / "near")
    elsewhere = write(tmp_path / "elsewhere", GOOD.replace("acme/plan", "acme/else"))
    monkeypatch.setenv("TASKGRAPH_CONFIG", str(elsewhere))
    assert find_config(tmp_path / "near") == elsewhere
    monkeypatch.setenv("TASKGRAPH_CONFIG", "")
    assert find_config(tmp_path / "near") is None
    monkeypatch.setenv("TASKGRAPH_CONFIG", str(tmp_path / "missing.toml"))
    with pytest.raises(StoreError, match="is not a file"):
        find_config(tmp_path)


CASES = {
    "unknown backend": GOOD.replace('backend = "github"', 'backend = "gitlab"', 1),
    "repo must be owner/name": GOOD.replace('repo = "acme/plan"', 'repo = "acme"'),
    "cache_ttl must be at least 0": GOOD.replace("cache_ttl = 5", "cache_ttl = -1"),
    "full_every must be at least 60": GOOD.replace("full_every = 60", "full_every = 59"),
    "lock_wait must be at least 1": GOOD.replace("lock_wait = 90", "lock_wait = 0"),
    "tokens is in both local and deferred": GOOD.replace('local = ["sessions", "session"]', 'local = ["sessions", "tokens"]'),
    "version must be 1": GOOD.replace("version = 1", "version = 2"),
    "unknown key colour": GOOD.replace('label = "tasks"', 'colour = "red"'),
    "meta takes only local and deferred": GOOD.replace('deferred = ["tokens"]', 'shared = ["tokens"]'),
    "results takes only local": GOOD.replace('local = ["ack"', 'deferred = ["ack"'),
    r"results.local must be a list of result kinds": GOOD.replace('local = ["ack", "steer", "anything-new"]', 'local = "ack"'),
    r"results.local must be a list of result kinds ": GOOD.replace('local = ["ack", "steer", "anything-new"]', 'local = ["ack", 3]'),
    "results takes only local ": GOOD.replace('[projects."demo".results]\nlocal = ["ack", "steer", "anything-new"]', '').replace('repo = "acme/plan"', 'repo = "acme/plan"\nresults = ["ack"]'),
}


@pytest.mark.parametrize("message", CASES)
def test_validation_errors(tmp_path, message):
    with pytest.raises(StoreError, match=message.strip()):
        load_config(write(tmp_path, CASES[message]))


def test_broken_toml_and_unreadable_file(tmp_path):
    with pytest.raises(StoreError, match="taskgraph.toml"):
        load_config(write(tmp_path, "version = "))
    with pytest.raises(StoreError, match="cannot read"):
        load_config(tmp_path / "nope.toml")


def test_python_before_3_11_gets_one_clear_message(tmp_path, monkeypatch):
    path = write(tmp_path)
    monkeypatch.setitem(sys.modules, "tomllib", None)  # makes `import tomllib` raise ImportError
    with pytest.raises(StoreError) as caught:
        load_config(path)
    assert str(caught.value) == ".taskgraph.toml needs Python 3.11 or later"


def test_importing_tgstore_does_not_import_tomllib():
    code = "import sys; sys.path.insert(0, sys.argv[1]); import tgstore, tgstore.config; assert 'tomllib' not in sys.modules"
    scripts = str(Path(__file__).resolve().parents[1] / "scripts")
    assert subprocess.run([sys.executable, "-c", code, scripts]).returncode == 0
