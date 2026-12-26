from __future__ import annotations

import hashlib
import os
import re
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path

from tgstore.base import StoreError

NAME = ".taskgraph.toml"
BACKENDS = ("github",)
KEYS = {"backend", "repo", "label", "cache_ttl", "full_every", "lock_wait", "cache", "claimant", "meta", "results"}


@dataclass(frozen=True)
class Entry:
    name: str
    backend: str
    repo: str
    label: str = "taskgraph"
    cache_ttl: float = 30
    full_every: float = 600
    lock_wait: float = 30  # seconds a tg waits for another tg's refresh
    cache: str | None = None
    claimant: str | None = None
    local: tuple = ()
    deferred: tuple = ()
    local_results: tuple = ()  # result kinds kept in the cache only


@dataclass(frozen=True)
class Config:
    path: Path
    projects: dict


def git_common_dir(cwd):
    try:
        out = subprocess.run(["git", "rev-parse", "--git-common-dir"], capture_output=True, text=True, cwd=cwd, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    return (Path(cwd) / out).resolve() if out else None


def find_config(cwd=None, env=None):
    env = os.environ if env is None else env
    given = env.get("TASKGRAPH_CONFIG")
    if given is not None:
        if given == "":
            return None  # an empty value turns the config off
        path = Path(given).expanduser()
        if not path.is_file():
            raise StoreError(f"TASKGRAPH_CONFIG {given} is not a file")
        return path
    here = Path(cwd or Path.cwd()).resolve()
    for folder in (here, *here.parents):
        if (folder / NAME).is_file():
            return folder / NAME
    if not elsewhere(here, env):
        return None
    common = linked_common_dir(here, env) or git_common_dir(here)
    if common is not None:
        root = common.parent if common.name == ".git" else common
        if (root / NAME).is_file():
            return root / NAME
    return None


def git_moved(env):
    return any(name in env for name in ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE"))


def linked_common_dir(here, env):
    """The common git directory of the linked worktree that holds `here`, read from the files `git worktree add` writes: the
    .git file names the worktree's own git directory, whose commondir file names the common one. None when they do not
    say so plainly (a submodule, a repository folder on the way up, a broken link, GIT_DIR and its like): git answers then."""
    if git_moved(env):
        return None
    for folder in (here, *here.parents):
        dot = folder / ".git"
        if dot.is_symlink() or dot.is_dir() or (folder / "HEAD").is_file():
            return None
        if dot.is_file():
            break
    else:
        return None
    try:
        link = dot.read_text(encoding="utf-8").rstrip("\r\n")
        if not link.startswith("gitdir: "):
            return None
        own = folder / link.removeprefix("gitdir: ")
        common = (own / (own / "commondir").read_text(encoding="utf-8").rstrip("\r\n")).resolve()
    except (OSError, ValueError):
        return None
    whole = (own / "HEAD").is_file() and (common / "objects").is_dir() and (common / "refs").is_dir()
    return common if whole else None


def elsewhere(here, env):
    """False when the main checkout of `here` is `here` or one of its parents, which find_config has searched already: the
    nearest .git above is a folder, or there is none. A linked worktree has a .git file that names a checkout somewhere
    else, and GIT_DIR and its like do too."""
    if git_moved(env):
        return True
    for folder in (here, *here.parents):
        dot = folder / ".git"
        if dot.is_symlink() or dot.is_file():
            return True
        if dot.is_dir():
            return False
    return False


def main_folder(folder):
    """The folder in the main checkout that matches `folder` in a git worktree (the same folder outside one): each
    worktree has its own copy of a committed .taskgraph.toml, and they must share one cache."""
    common = git_common_dir(folder)
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, cwd=folder, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return folder
    if common is None or common.name != ".git" or not top:
        return folder
    return common.parent / folder.relative_to(Path(top).resolve())


def anchored(entry, folder):
    # a relative cache path is read from the .taskgraph.toml's folder, not from the current folder
    if entry.cache and not Path(entry.cache).expanduser().is_absolute():
        return replace(entry, cache=str(main_folder(folder) / entry.cache))
    return entry


def checkout_id(cwd=None):
    common = git_common_dir(Path(cwd or Path.cwd()).resolve())
    return hashlib.sha1(str(common or Path(cwd or Path.cwd()).resolve()).encode()).hexdigest()[:8]


def bad(name, message):
    raise StoreError(f"{NAME}: project {name}: {message}")


def number(name, table, key, default, minimum):
    value = table.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        bad(name, f"{key} must be a number of seconds")
    if value < minimum:
        bad(name, f"{key} must be at least {minimum}")
    return value


def words(name, table, key, section="meta", what="keys"):
    value = table.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        bad(name, f"{section}.{key} must be a list of {what}")
    return tuple(value)


def entry_from(name, table):
    if not isinstance(table, dict):
        bad(name, "must be a table")
    unknown = sorted(set(table) - KEYS)
    if unknown:
        bad(name, f"unknown key {unknown[0]}")
    backend = table.get("backend")
    if backend not in BACKENDS:
        bad(name, f"unknown backend {backend!r} (expected one of {', '.join(BACKENDS)})")
    repo = table.get("repo")
    if not isinstance(repo, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        bad(name, f"repo must be owner/name: {repo!r}")
    for key in ("label", "cache", "claimant"):
        if key in table and (not isinstance(table[key], str) or not table[key]):
            bad(name, f"{key} must be a non-empty string")
    meta = table.get("meta", {})
    if not isinstance(meta, dict) or set(meta) - {"local", "deferred"}:
        bad(name, "meta takes only local and deferred")
    local, deferred = words(name, meta, "local"), words(name, meta, "deferred")
    both = sorted(set(local) & set(deferred))
    if both:
        bad(name, f"meta key {both[0]} is in both local and deferred")
    results = table.get("results", {})
    if not isinstance(results, dict) or set(results) - {"local"}:
        bad(name, "results takes only local")
    return Entry(
        name, backend, repo, table.get("label", "taskgraph"), number(name, table, "cache_ttl", 30, 0), number(name, table, "full_every", 600, 60),
        number(name, table, "lock_wait", 30, 1),
        table.get("cache"), table.get("claimant"), local, deferred, words(name, results, "local", "results", "result kinds"),
    )


def load_config(path):
    try:
        import tomllib  # only here: tg must run without a config on Python 3.9 and 3.10
    except ImportError:
        raise StoreError(f"{NAME} needs Python 3.11 or later")
    path = Path(path)
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as e:
        raise StoreError(f"cannot read {path}: {e}")
    except tomllib.TOMLDecodeError as e:
        raise StoreError(f"{path}: {e}")
    if data.get("version") != 1:
        raise StoreError(f"{NAME}: version must be 1")
    projects = data.get("projects", {})
    if not isinstance(projects, dict):
        raise StoreError(f"{NAME}: projects must be a table")
    folder = path.resolve().parent
    return Config(path, {name: anchored(entry_from(name, table), folder) for name, table in projects.items()})


def project_entry(config, project):
    return config.projects.get(project)


def cache_path(entry):
    if entry.cache:
        return Path(entry.cache).expanduser()
    owner, repo = entry.repo.split("/")
    return Path.home() / ".taskgraph" / "cache" / entry.backend / owner / f"{repo}.db"
