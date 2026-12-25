"""The only way the app reads Taskgraph: it runs `tg --json` (contract 1) and keeps the replies (spec 4 and 4.9).

Replies are cached by the change token of `version`. A request for a key that is being fetched waits for that call. At most
`PROCESSES` tg processes run at once and one per GitHub project; a queued call counts against its timeout.
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import Future, TimeoutError as FutureTimeout
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from taskgraph_app.providers import owned_file

CONTRACT = 1
MIN_VERSION = "1.30.0"  # `--finished` of graph and graph-data
PROCESSES = 4
VERSION_TTL = 4.0
PROJECTS_TTL = 60.0
UPDATING_AFTER = 1.0  # seconds a request waits for a newer reply before it serves the older one
SQLITE_TIMEOUT = 10.0
GITHUB_TIMEOUT = 45.0
STDERR_LINE = 200
TOO_OLD = f"taskgraph is older than {MIN_VERSION}. Run: claude plugin update taskgraph@ronica-skills"


class TgError(Exception):
    """kind: old (exit 2), contract (another contract number), missing (no tg), project (exit 3), failed, timeout."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind
        self.message = message


@dataclass(frozen=True)
class Store:
    """Where one project is read: the default SQLite store (many projects, one change token) or one project of a .taskgraph.toml."""

    key: str
    env: tuple
    cwd: str
    github: bool = False
    shared: bool = False  # the default store: graph-data and graph cover every project of it (owner decision O5)

    def environ(self) -> dict:
        return dict(self.env)


@dataclass
class Version:
    token: str
    store: dict
    at: float


def too_old(version) -> bool:
    """True for a version below MIN_VERSION. "unknown" (a tg outside its plugin) is not: an option it lacks is exit 2."""
    found = re.match(r"(\d+)\.(\d+)\.(\d+)", str(version))
    if found is None:
        return False
    return tuple(int(part) for part in found.groups()) < tuple(int(part) for part in MIN_VERSION.split("."))


def first_line(text: str) -> str:
    for line in (text or "").splitlines():
        if line.strip():
            return line.strip()[:STDERR_LINE]
    return ""


PATH_RE = re.compile(r"(?<![\w.:/])(?:~|/)(?:[\w.@+~-]*/)*[\w.@+~-]*")


def scrub(text):
    """A line of tg's own error for the page: absolute paths are replaced (the whole line is in the log)."""
    return PATH_RE.sub("<path>", text) if isinstance(text, str) else text


def clean_store(store: dict) -> dict:
    return dict(store, error=scrub(store["error"])) if isinstance(store.get("error"), str) else dict(store)


def registry_tg(env=os.environ) -> str | None:
    """The rule of agentic-team's tg-path.sh: the taskgraph@ronica-skills entry of Claude Code's plugin registry, user scope first."""
    folder = env.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    try:
        entries = json.loads((Path(folder) / "plugins" / "installed_plugins.json").read_text(encoding="utf-8")).get("plugins", {}).get("taskgraph@ronica-skills", [])
    except (OSError, ValueError, AttributeError):
        return None
    rank = {"user": 0, "project": 1, "local": 2}
    for entry in sorted((e for e in entries if isinstance(e, dict)), key=lambda e: rank.get(str(e.get("scope")), 9)):
        path = Path(str(entry.get("installPath", ""))) / "skills" / "taskgraph" / "scripts" / "tg.py"
        if path.is_file():
            return str(path)
    return None


def find_tg(configured: str | None = None, env=os.environ, warn=None) -> str | None:
    """First hit wins: `[app] tg` of serve.toml, $TASKGRAPH_TG, the plugin registry, the marketplace clone. A file that the user does not own, or
    that others can write (or whose folder they can write), is no hit: the app runs it with the owner's rights."""
    clone = Path.home() / ".claude" / "plugins" / "marketplaces" / "ronica-skills" / "plugins" / "taskgraph" / "skills" / "taskgraph" / "scripts" / "tg.py"
    for given in (configured, env.get("TASKGRAPH_TG"), registry_tg(env), str(clone)):
        if not given or not Path(given).expanduser().is_file():
            continue
        path = str(Path(given).expanduser())
        reason = owned_file(path)
        if reason is None:
            return path
        (warn or (lambda text: print(f"taskgraph-app: {text}", file=sys.stderr)))(f"tg at {path} is not used: {reason}")
    return None


@dataclass
class Entry:
    value: Any
    token: str
    at: float
    store: dict
    project: str | None = None


class TgClient:
    def __init__(self, tg: Callable[[], str | None], python: str | Callable[[], str] = sys.executable, *, clock=time.monotonic,
                 version_ttl: float = VERSION_TTL, projects_ttl: float = PROJECTS_TTL, sqlite_timeout: float = SQLITE_TIMEOUT, github_timeout: float = GITHUB_TIMEOUT,
                 processes: int = PROCESSES, updating_after: float = UPDATING_AFTER, log=None):
        self.tg, self.python, self.clock = tg, python, clock
        self.version_ttl, self.projects_ttl, self.updating_after = version_ttl, projects_ttl, updating_after
        self.timeouts = {False: sqlite_timeout, True: github_timeout}
        self.log = log or (lambda text: print(f"taskgraph-app: {text}", file=sys.stderr))
        self.lock = threading.Lock()
        self.slots = threading.BoundedSemaphore(processes)
        self.github_locks: dict[str, threading.Lock] = {}
        self.flights: dict[tuple, Future] = {}
        self.entries: dict[tuple, Entry] = {}
        self.versions: dict[str, Version] = {}
        self.failures: dict[str, tuple[float, TgError]] = {}
        self.spawned = 0  # the number of tg processes started, for tests and the log

    # ------------------------------------------------------------ one process

    def argv(self, project: str, command: str, extra=(), stale_ok: bool = True) -> list[str]:
        path = self.tg()
        if not path:
            raise TgError("missing", "taskgraph is not installed. Run: claude plugin install taskgraph@ronica-skills")
        python = self.python() if callable(self.python) else self.python
        return [python, path, "--json", f"--project={project}", command, *(["--stale-ok"] if stale_ok else []), *extra]

    def run(self, store: Store, project: str, command: str, extra=(), stale_ok: bool = True, raw: bool = False) -> Any:
        """One tg call: the JSON document, or the text with raw. Raises TgError. The timeout covers the wait for a free process too."""
        argv = self.argv(project, command, extra, stale_ok)
        timeout = self.timeouts[store.github]
        deadline = self.clock() + timeout
        lock = None
        if store.github:
            with self.lock:
                lock = self.github_locks.setdefault(store.key, threading.Lock())
            if not lock.acquire(timeout=max(deadline - self.clock(), 0)):
                raise TgError("timeout", "tg timed out")
        try:
            if not self.slots.acquire(timeout=max(deadline - self.clock(), 0)):
                raise TgError("timeout", "tg timed out")
            try:
                return self.spawn(argv, store, deadline, raw)
            finally:
                self.slots.release()
        finally:
            if lock is not None:
                lock.release()

    def spawn(self, argv, store: Store, deadline: float, raw: bool = False) -> Any:
        try:
            proc = subprocess.Popen(argv, env=store.environ(), cwd=store.cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True, start_new_session=True)
        except OSError as e:
            self.log(f"could not start tg: {e}")  # the page gets no path and no system text
            raise TgError("failed", "tg could not be started (see the log of the app)")
        self.spawned += 1
        try:
            out, err = proc.communicate(timeout=max(deadline - self.clock(), 0.01))
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                proc.kill()
            try:
                proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                pass  # a process that does not die is left to the system; the call is over
            raise TgError("timeout", "tg timed out")
        if proc.returncode == 2:
            raise TgError("old", TOO_OLD)
        if proc.returncode == 3:
            self.log(f"tg {argv[4]} for {argv[3]}: {first_line(err)}")  # the line names the config file: the log has it, the page does not
            raise TgError("project", "not in its .taskgraph.toml")
        if proc.returncode != 0:
            self.log(f"tg {argv[4]} failed: {first_line(err)}")
            raise TgError("failed", "tg failed (see the log of the app)")
        if raw:
            if not out.strip():
                raise TgError("failed", "tg gave no page")
            return out
        try:
            return json.loads(out)
        except ValueError:
            raise TgError("failed", "tg gave no valid JSON")

    # ------------------------------------------------------------ single flight

    def flight(self, key: tuple, fn: Callable[[], Any]) -> Future:
        with self.lock:
            future = self.flights.get(key)
            if future is None:
                future = self.flights[key] = Future()
                threading.Thread(target=self.work, args=(key, future, fn), daemon=True).start()
        return future

    def work(self, key, future, fn):
        try:
            future.set_result(fn())
        except BaseException as e:  # noqa: BLE001 - handed to every waiter
            future.set_exception(e)
        finally:
            with self.lock:
                self.flights.pop(key, None)

    # ------------------------------------------------------------ version

    def version(self, store: Store, project: str) -> Version:
        """The token of the store. Cached version_ttl seconds per store. A failed call serves the last good token with store.stale."""
        now = self.clock()
        with self.lock:
            known = self.versions.get(store.key)
            failed = self.failures.get(store.key)
        if known and now - known.at < self.version_ttl:
            return known
        if failed and now - failed[0] < self.version_ttl and not known:
            raise failed[1]
        try:
            return self.flight(("version", store.key), lambda: self.fetch_version(store, project)).result()
        except TgError as e:
            if e.kind in ("old", "contract", "missing", "project"):
                raise
            with self.lock:
                self.failures[store.key] = (self.clock(), e)
                known = self.versions.get(store.key)
                if known:
                    known = self.versions[store.key] = Version(known.token, dict(known.store, stale=True, error=e.message), self.clock())
            if known:
                return known
            raise

    def fetch_version(self, store: Store, project: str) -> Version:
        reply = self.run(store, project, "version")
        if not isinstance(reply, dict) or not isinstance(reply.get("token"), str) or not isinstance(reply.get("store"), dict):
            raise TgError("old", TOO_OLD)
        if reply.get("contract") != CONTRACT:
            raise TgError("contract", TOO_OLD if isinstance(reply.get("contract"), int) and reply["contract"] < CONTRACT
                          else "this app is older than taskgraph. Run: install.sh from the newest marketplace clone")
        if too_old(reply.get("version")):
            raise TgError("old", TOO_OLD)
        version = Version(reply["token"], clean_store(reply["store"]), self.clock())
        with self.lock:
            self.versions[store.key] = version
            self.failures.pop(store.key, None)
        return version

    # ------------------------------------------------------------ replies by token

    def read(self, store: Store, project: str, command: str, extra=(), *, scope: str | None = None, latest: bool = False) -> tuple[Any, dict]:
        """(the reply of `command`, the store hint). Cached by the token of `version`: a request that finds a reply for an older
        token and a newer fetch that runs for more than updating_after seconds gets the older one with store.updating. With latest the
        older one is never served: the request waits for the newer one, and raises when that fails."""
        version = self.version(store, project)
        key = (command, store.key, scope if scope is not None else project)
        with self.lock:
            entry = self.entries.get(key)
        if entry and entry.token == version.token:
            return entry.value, self.hint(version, entry)
        future = self.flight((key, version.token), lambda: self.fetch(store, project, command, extra, key, version))
        if entry is None or latest:
            return self.shown(future.result(), version)
        try:
            return self.shown(future.result(timeout=self.updating_after), version)
        except FutureTimeout:
            return entry.value, dict(self.hint(version, entry), updating=True)
        except TgError as e:
            if e.kind in ("old", "contract", "missing", "project"):
                raise
            return entry.value, dict(self.hint(version, entry), stale=True, error=e.message)

    def fetch(self, store: Store, project: str, command: str, extra, key: tuple, version: Version) -> Entry:
        reply = self.run(store, project, command, extra, stale_ok=True, raw=command == "graph")
        hint: dict = clean_store(reply["store"]) if isinstance(reply, dict) and isinstance(reply.get("store"), dict) else {}
        entry = Entry(reply, version.token, self.clock(), hint, project)
        with self.lock:
            latest = self.versions.get(store.key)
            if latest is None or latest.token == version.token:  # a reply for a token that moved on is not kept
                self.entries[key] = entry
        return entry

    def shown(self, entry: Entry, version: Version) -> tuple[Any, dict]:
        return entry.value, self.hint(version, entry)

    @staticmethod
    def hint(version: Version, entry: Entry | None = None) -> dict:
        hint = {"backend": "sqlite", "stale": False, "error": None, "refreshed_at": None, **version.store}
        if entry and entry.store.get("stale") and not hint["stale"]:
            hint.update(stale=True, error=entry.store.get("error"))
        return hint

    # ------------------------------------------------------------ text pages and lists

    def page(self, store: Store, project: str) -> tuple[str, dict]:
        """The graph page (`graph --live --out -`) of the store, cached by token. The one reply that is not JSON."""
        version = self.version(store, project)
        key = ("graph", store.key, "page")
        with self.lock:
            entry = self.entries.get(key)
        if entry and entry.token == version.token:
            return entry.value, self.hint(version, entry)
        extra = ["--live", "--finished=slim", "--out", "-", *(["--all-projects"] if store.shared else [])]
        try:
            fetched = self.flight((key, version.token), lambda: self.fetch(store, project, "graph", extra, key, version)).result()
        except TgError as e:
            if entry is None or e.kind in ("old", "contract", "missing", "project"):
                raise
            return entry.value, dict(self.hint(version, entry), stale=True, error=e.message)
        return fetched.value, self.hint(version)

    def projects(self, store: Store, project: str) -> list[dict]:
        """`tg --json projects`, cached projects_ttl seconds per store without a `version` call (rag moves with the date, names with the store)."""
        key = ("projects", store.key, project)
        with self.lock:
            entry = self.entries.get(key)
        if entry and self.clock() - entry.at < self.projects_ttl:
            return entry.value
        try:
            return self.flight(key, lambda: self.fetch_projects(store, project, key)).result().value
        except TgError as e:
            if entry is None or e.kind in ("old", "contract", "missing", "project"):
                raise
            return entry.value

    def fetch_projects(self, store, project, key) -> Entry:
        reply = self.run(store, project, "projects")
        rows = reply.get("projects") if isinstance(reply, dict) else reply
        if not isinstance(rows, list):
            raise TgError("failed", "tg gave no project list")
        entry = Entry(rows, "", self.clock(), {}, project)
        with self.lock:
            self.entries[key] = entry
        return entry

    # ------------------------------------------------------------ invalidation

    def drop(self, store: Store, project: str) -> None:
        """Forget every reply of `project` (after an answer, so the card shows the new row) and the token of its store."""
        with self.lock:
            self.versions.pop(store.key, None)
            self.failures.pop(store.key, None)
            for key in [k for k, e in self.entries.items() if k[1] == store.key and (k[0] in ("graph-data", "graph") or e.project == project)]:
                del self.entries[key]

    def drop_projects(self) -> None:
        with self.lock:
            for key in [k for k in self.entries if k[0] == "projects"]:
                del self.entries[key]
