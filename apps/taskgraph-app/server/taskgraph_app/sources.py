"""Project discovery (spec 5): the default store, the `taskgraph_config` of the provider registrations, and `[[sources]]` of serve.toml.

The app never opens a store. It reads the names in a .taskgraph.toml itself and asks `tg` for everything else. The environment of
a project (spec 5.3) is built here, for `tg`, the session provider and the decision handler alike.
"""
from __future__ import annotations

import os
import re
import sys
import threading
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path

from taskgraph_app.providers import Registration, load_registrations, owned_file, providers_dir, read_serve_toml, trusted_executable
from taskgraph_app.tgclient import Store, TgClient, TgError

TEST_ENV = "TASKGRAPH_APP_TEST_ENV"  # names of variables of the app's own environment that tg gets as well; the test harness only
NAME_RE = re.compile(r"[A-Z][A-Z0-9_]*")
FORBIDDEN_TEST_ENV = re.compile(r"TASKGRAPH_(DB|CONFIG|TODAY|PROVIDERS|APP_TEST_ENV)")
LIST_PROJECT = "taskgraph"  # `tg projects` of the default store needs a --project, and lists every project whatever it is
GITHUB_PREFIXES = ("GH_", "GITHUB_")
SERVE_TOML = "serve.toml"


def warn(text: str) -> None:
    print(f"taskgraph-app: {text}", file=sys.stderr)


@dataclass(frozen=True)
class Project:
    name: str
    backend: str  # sqlite or github
    error: str | None = None
    config: str | None = None  # the absolute .taskgraph.toml, None for the default store

    def row(self) -> dict:
        return {"name": self.name, "backend": self.backend, "error": self.error}


@dataclass(frozen=True)
class Settings:
    tg: str | None = None
    python: str | None = None
    default_db: str = ""


def folder_of(home: Path | None = None) -> Path:
    return (home or Path.home()) / ".taskgraph"


def build_env(config: str | None, default_db: str, environ=os.environ) -> dict:
    """The only environment tg, a provider and a handler get (spec 5.3): never TASKGRAPH_TODAY, TASKGRAPH_PROVIDERS or the rest."""
    env = {k: environ[k] for k in ("PATH", "HOME", "LANG") if k in environ}
    if config is None:
        env["TASKGRAPH_DB"] = default_db
        env["TASKGRAPH_CONFIG"] = ""  # turns discovery off, so tg and run.py read the same store
    else:
        env["TASKGRAPH_CONFIG"] = config
        env.update({k: v for k, v in environ.items() if k.startswith(GITHUB_PREFIXES)})
    for name in (environ.get(TEST_ENV) or "").split(","):
        name = name.strip()
        if NAME_RE.fullmatch(name) and name in environ and name not in env and not FORBIDDEN_TEST_ENV.fullmatch(name):
            env[name] = environ[name]
    return env


def config_projects(path: str) -> dict[str, str]:
    """{project: backend} of the [projects."NAME"] tables. Raises ValueError for a file that does not parse."""
    try:
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except OSError:
        raise ValueError("unreadable")
    except UnicodeDecodeError:
        raise ValueError("not UTF-8")
    except tomllib.TOMLDecodeError as e:
        raise ValueError(str(e).splitlines()[0] if str(e) else "not TOML")
    tables = data.get("projects")
    if not isinstance(tables, dict):
        return {}
    return {name: str(t["backend"]) if isinstance(t.get("backend"), str) else "github" for name, t in tables.items() if isinstance(t, dict)}


class Sources:
    def __init__(self, home: Path | None = None, rescan: float = 5.0, clock=time.monotonic, environ=os.environ):
        self.home, self.rescan, self.clock, self.environ = home, rescan, clock, environ
        self.client: TgClient | None = None
        self.lock = threading.Lock()
        self.warned: set = set()
        self.checked = None
        self.signature = None
        self.static: dict[str, Project] = {}
        self.failed: dict[str, str] = {}
        self.registered: dict[str, Registration] = {}
        self.cached_settings = Settings()

    def bind(self, client: TgClient) -> None:
        self.client = client

    @property
    def folder(self) -> Path:
        return folder_of(self.home)

    def warn_once(self, key, text) -> None:
        if key not in self.warned:
            self.warned.add(key)
            warn(text)

    # ------------------------------------------------------------ files

    def serve_toml(self) -> dict:
        return read_serve_toml(self.folder / SERVE_TOML)

    def settings(self) -> Settings:
        self.scan()
        return self.cached_settings

    def trusted_python(self, given) -> str | None:
        if not isinstance(given, str) or not given:
            return None
        path = str(Path(given).expanduser())
        reason = trusted_executable(path)
        if reason:
            self.warn_once(("python", path, reason), f"[app] python {path} is not used: {reason}")
            return None
        return path

    def watched(self) -> list[Path]:
        folder = providers_dir(self.environ)
        found = [self.folder / SERVE_TOML]
        try:
            found += sorted(p for p in folder.iterdir() if p.suffix == ".json")
        except OSError:
            pass
        return found + [Path(p.config) for p in self.static.values() if p.config]

    def stamp(self):
        out = []
        for path in self.watched():
            try:
                info = path.stat()
                out.append((str(path), info.st_mtime_ns, info.st_size))
            except OSError:
                out.append((str(path), None, None))
        return tuple(out)

    def scan(self) -> None:
        """Read the files again when one changed, at most every `rescan` seconds."""
        with self.lock:
            now = self.clock()
            if self.checked is not None and now - self.checked < self.rescan:
                return
            self.checked = now
            stamp = self.stamp()
            if stamp == self.signature:
                return
            self.read()
            self.signature = self.stamp()
        if self.client is not None:
            self.client.drop_projects()

    def read(self) -> None:
        data = self.serve_toml()
        app: dict = data["app"] if isinstance(data.get("app"), dict) else {}
        default_db: str = app["default_db"] if isinstance(app.get("default_db"), str) and app["default_db"] else str(self.folder / "tasks.db")
        self.cached_settings = Settings(
            tg=str(Path(app["tg"]).expanduser()) if isinstance(app.get("tg"), str) and app["tg"] else None,
            python=self.trusted_python(app.get("python")),
            default_db=str(Path(default_db).expanduser()),
        )
        registrations = load_registrations(providers_dir(self.environ), self.warned)
        listed: list[tuple[str, str, Registration | None]] = [(str(r.taskgraph_config), f"the registration of {r.project}", r) for r in registrations.values() if r.taskgraph_config]
        for item in data.get("sources", []) if isinstance(data.get("sources"), list) else []:
            path = item.get("config") if isinstance(item, dict) else None
            if isinstance(path, str) and path:
                listed.append((str(Path(path).expanduser()), SERVE_TOML, None))
        wanted: dict[str, Project] = {}
        origins: dict[str, str] = {}
        for path, origin, reg in listed:
            base = os.path.basename(path)
            reason = owned_file(path)
            names: dict[str, str] = {}
            if reason is None:
                try:
                    names = config_projects(path)
                except ValueError as e:
                    reason = f"cannot be read: {e}"
            if reason:
                self.warn_once(("config", path, reason), f"{origin}: config {path}: {reason}; its projects are not read")
                if reg is not None and reg.project not in wanted:
                    wanted[reg.project] = Project(reg.project, "github", f"config {reason}: {base}", path)
                    origins[reg.project] = origin
                continue
            for project, backend in names.items():
                have = wanted.get(project)
                if have is None or have.error:
                    wanted[project] = Project(project, backend, None, path)
                    origins[project] = origin
                elif have.config != path:
                    self.warn_once(("clash", project, path), f"project {project} is in {have.config} ({origins[project]}) and in {path} ({origin}); the first wins")
            if reg is not None and reg.project not in names and reg.project not in wanted:
                wanted[reg.project] = Project(reg.project, "github", f"not in {base}", path)
                origins[reg.project] = origin
        for project in registrations:
            if project not in wanted and not registrations[project].taskgraph_config:
                wanted[project] = Project(project, "sqlite")
        self.static, self.registered = wanted, registrations

    # ------------------------------------------------------------ the project list

    def default_store(self) -> Store:
        settings = self.settings()
        cwd = next((str(p) for p in (self.folder / "app", self.folder, self.home or Path.home()) if p.is_dir()), os.getcwd())
        return Store("default", tuple(sorted(build_env(None, settings.default_db, self.environ).items())), cwd, github=False, shared=True)

    def store(self, project: Project) -> Store:
        if project.config is None:
            return self.default_store()
        cwd = os.path.dirname(project.config)
        env = build_env(project.config, self.settings().default_db, self.environ)
        return Store(f"config:{project.config}:{project.name}", tuple(sorted(env.items())), cwd if os.path.isdir(cwd) else os.getcwd(),
                     github=project.backend != "sqlite")

    def env(self, project: Project) -> dict:
        return self.store(project).environ()

    def default_names(self) -> list[str]:
        """The projects of the default store. A store that does not exist has none: tg would create it."""
        assert self.client is not None
        db = self.settings().default_db
        if not os.path.exists(db):
            return []
        try:
            rows = self.client.projects(self.default_store(), LIST_PROJECT)
        except TgError as e:
            if e.kind in ("old", "contract", "missing"):
                raise
            self.warn_once(("default", e.message), f"the default store cannot be listed: {e.message}")
            return []
        return [r["project"] for r in rows if isinstance(r, dict) and isinstance(r.get("project"), str)]

    def projects(self) -> list[Project]:
        """Every project, sorted by name, and the ones that cannot be read with their error. Config sources win over the default store."""
        self.scan()
        assert self.client is not None
        found = dict(self.static)
        for name in self.default_names():
            if name in found and found[name].config:
                self.warn_once(("shadow", name), f"project {name} has tasks in the default store and is in {found[name].config}; the config wins")
            else:
                found.setdefault(name, Project(name, "sqlite"))
        with self.lock:
            failed = dict(self.failed)
        return [Project(p.name, p.backend, p.error or failed.get(p.name), p.config) if p.config else p for p in sorted(found.values(), key=lambda p: p.name)]

    def note(self, name: str, error: str | None) -> None:
        """A read of a config project failed with exit 3 (error), or worked (None): the switcher shows what the last read said. No tg call is made for it."""
        with self.lock:
            if error:
                self.failed[name] = error
            else:
                self.failed.pop(name, None)

    def get(self, name: str) -> Project | None:
        """One project by name, without a tg call for a project of a config (a failed read says what is wrong)."""
        self.scan()
        if name in self.static:
            return self.static[name]
        return next((p for p in self.projects() if p.name == name), None)

    def registration(self, project: str) -> Registration | None:
        self.scan()
        return self.registered.get(project)

    def default_project(self) -> str | None:
        rows = [p for p in self.projects() if not p.error]
        return rows[0].name if rows else None
