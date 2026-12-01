"""Provider registrations, the session provider runner and the decision handler runner (spec 4.1 to 4.3 of the session view spec)."""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import threading
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path
from shutil import which

PROVIDER_TIMEOUT = float(os.environ.get("TASKGRAPH_PROVIDER_TIMEOUT") or 8)  # seconds; the variable is for tests
HANDLER_TIMEOUT = float(os.environ.get("TASKGRAPH_HANDLER_TIMEOUT") or 45)  # seconds; longer than the 30 s lock wait of the handler
CACHE_SECONDS = 3
STDERR_LINE = 200


def warn(text: str) -> None:
    print(f"taskgraph-app: {text}", file=sys.stderr)


class ProviderError(Exception):
    pass


@dataclass(frozen=True)
class Registration:
    project: str
    cwd: str
    sessions: tuple
    decide: tuple | None
    written_by: str = ""
    taskgraph_config: str | None = None
    file: str = ""


def providers_dir(env=None) -> Path:
    env = os.environ if env is None else env
    return Path(env.get("TASKGRAPH_PROVIDERS") or Path.home() / ".taskgraph" / "providers")


def command_exists(argv) -> bool:
    return bool(argv) and (os.path.isfile(argv[0]) and os.access(argv[0], os.X_OK) or which(argv[0]) is not None)


def argv_of(value):
    return tuple(value) if isinstance(value, list) and value and all(isinstance(v, str) and v for v in value) else None


def owned_file(path) -> str | None:
    """None when the file is one that the owner controls: absolute, a regular file (not a symlink), owned by this user, in a folder and
    with a mode that group and others cannot write. Otherwise the reason, for one warning in the log (spec 7)."""
    if not os.path.isabs(path):
        return "not an absolute path"
    try:
        info = os.lstat(path)
    except OSError:
        return "missing"
    if stat.S_ISLNK(info.st_mode):
        return "a symlink"
    if not stat.S_ISREG(info.st_mode):
        return "not a regular file"
    if info.st_uid != os.getuid():
        return "not owned by the user of the app"
    if info.st_mode & 0o022:
        return "writable by group or others"
    try:
        if os.stat(os.path.dirname(path)).st_mode & 0o022:
            return "in a folder that group or others can write"
    except OSError:
        return "missing"
    return None


def trusted_executable(path) -> str | None:
    """None when `path` (an interpreter, often a Homebrew symlink) resolves to a regular file that this user or root owns and that group
    and others cannot write. Its folder is not looked at: Homebrew's are group-writable."""
    if not os.path.isabs(path):
        return "not an absolute path"
    try:
        info = os.stat(os.path.realpath(path))
    except OSError:
        return "missing"
    if not stat.S_ISREG(info.st_mode) or not os.access(path, os.X_OK):
        return "not an executable file"
    if info.st_uid not in (os.getuid(), 0):
        return "not owned by the user of the app or root"
    if info.st_mode & 0o022:
        return "writable by group or others"
    return None


_warned_toml: set = set()


def read_serve_toml(path: Path) -> dict:
    """serve.toml, or {} when it is missing, does not parse, or is not the owner's own file: it names executables (`[app] tg`, sources) and
    the logins that may answer, so a file that others could have written counts for nothing."""
    try:
        reason = owned_file(str(path))
    except OSError:
        reason = "missing"
    if reason == "missing":
        return {}
    if reason:
        if (str(path), reason) not in _warned_toml:
            _warned_toml.add((str(path), reason))
            warn(f"{path.name}: {reason}; its [app], [[sources]], [serve] and [deciders] are ignored")
        return {}
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError:
        return {}
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        if (str(path), str(e)) not in _warned_toml:
            _warned_toml.add((str(path), str(e)))
            warn(f"{path.name} cannot be read: {str(e).splitlines()[0] if str(e) else 'unreadable'}")
        return {}


def load_registrations(folder: Path | None = None, warned: set | None = None) -> dict[str, Registration]:
    found: dict[str, Registration] = {}
    folder = folder or providers_dir()
    warned = warned if warned is not None else set()
    try:
        names = sorted(p for p in folder.iterdir() if p.suffix == ".json")
    except OSError:
        return found
    for path in names:
        reason = owned_file(str(path))
        if reason:
            if (str(path), reason) not in warned:
                warned.add((str(path), reason))
                warn(f"registration {path.name}: {reason}; it is skipped")
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("project"), str):
            continue
        sessions, decide = argv_of(data.get("sessions")), argv_of(data.get("decide"))
        if sessions is None or not command_exists(sessions):
            continue
        cwd = str(data["cwd"]) if isinstance(data.get("cwd"), str) and os.path.isdir(data["cwd"]) else os.getcwd()
        config = data.get("taskgraph_config")
        found.setdefault(data["project"], Registration(
            data["project"], cwd, sessions, decide if decide and command_exists(decide) else None, str(data.get("written_by") or ""),
            config if isinstance(config, str) and config else None, str(path),
        ))
    return found


def first_line(text: str) -> str:
    for line in (text or "").splitlines():
        if line.strip():
            return line.strip()[:STDERR_LINE]
    return ""


def run_json(argv, *, stdin: str, cwd: str, env: dict, timeout: float):
    try:
        done = subprocess.run(list(argv), input=stdin, capture_output=True, text=True, cwd=cwd, env=env, timeout=timeout, shell=False)
    except subprocess.TimeoutExpired:
        raise ProviderError(f"timed out after {timeout:g} s")
    except OSError as e:
        warn(f"could not start {argv[0]}: {e}")  # the page gets no path and no system text
        raise ProviderError("the command could not be started (see the log of the app)")
    return done


class ProviderRunner:
    """Runs the session provider: one call per project at a time, a reply cached for CACHE_SECONDS per project and task set."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.guard = threading.Lock()
        self.locks: dict[str, threading.Lock] = {}
        self.cache: dict[tuple, tuple[float, dict]] = {}
        self.manager: dict[str, dict] = {}

    def lock_for(self, project):
        with self.guard:
            return self.locks.setdefault(project, threading.Lock())

    def fetch(self, reg: Registration, task_ids, env: dict, tail: int = 40, max_chars: int = 600) -> dict:
        key = (reg.project, tuple(task_ids))
        with self.lock_for(reg.project):
            now = self.clock()
            for old in [k for k, (at, _) in self.cache.items() if now - at >= CACHE_SECONDS]:
                del self.cache[old]  # a reply older than the cache time can never be served again
            hit = self.cache.get(key)
            if hit and now - hit[0] < CACHE_SECONDS:
                return hit[1]
            body = json.dumps({"version": 1, "tasks": list(task_ids), "tail": tail, "max_chars": max_chars})
            try:
                done = run_json(reg.sessions, stdin=body, cwd=reg.cwd, env=env, timeout=PROVIDER_TIMEOUT)
            except ProviderError as e:
                raise ProviderError(f"provider failed: {e}")
            if done.returncode != 0:
                raise ProviderError(f"provider failed: {first_line(done.stderr) or f'exit {done.returncode}'}")
            try:
                reply = json.loads(done.stdout)
            except ValueError:
                raise ProviderError("provider failed: invalid JSON")
            if not isinstance(reply, dict) or not isinstance(reply.get("tasks", {}), dict):
                raise ProviderError("provider failed: unexpected reply")
            self.cache[key] = (self.clock(), reply)
            if isinstance(reply.get("manager"), dict):
                self.manager[reg.project] = dict(reply["manager"], seen=self.clock())
            return reply

    def manager_of(self, project) -> dict:
        info = self.manager.get(project)
        if not info:
            return {"online": None, "last_drain": None}
        return {"online": info.get("online"), "last_drain": info.get("last_drain")}


def run_handler(reg: Registration, argv_tail, env: dict):
    """Run the decision handler. Returns (exit code, the JSON object on stdout or None, the first line of stderr)."""
    argv = [*reg.decide, *argv_tail]  # type: ignore[misc]
    done = run_json(argv, stdin="", cwd=reg.cwd, env=env, timeout=HANDLER_TIMEOUT)
    try:
        parsed = json.loads(done.stdout)
    except ValueError:
        parsed = None
    return done.returncode, parsed if isinstance(parsed, dict) else None, first_line(done.stderr)
