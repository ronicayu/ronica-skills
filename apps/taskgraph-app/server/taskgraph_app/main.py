"""The command line of the app: the server, and `--check` for install.sh."""
from __future__ import annotations

import argparse
import os
import json
import secrets
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

from taskgraph_app.api import Api, Gate
from taskgraph_app.http import ThreadedServer, make_handler
from taskgraph_app.sources import Sources, build_env
from taskgraph_app.tgclient import Store, TgClient, TgError, find_tg

ROOT = Path(__file__).resolve().parent.parent.parent  # <install folder>: VERSION, server/, dist/
LAUNCHD_PATH = os.path.expanduser("~/.local/bin") + ":/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"  # as the plist sets it


def app_version() -> str:
    try:
        return (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "unknown"


def build(rescan: float, version_ttl: float, projects_ttl: float = 60.0) -> tuple[Sources, TgClient]:
    sources = Sources(rescan=rescan)
    client = TgClient(lambda: find_tg(sources.settings().tg), lambda: sources.settings().python or sys.executable, version_ttl=version_ttl, projects_ttl=projects_ttl)
    sources.bind(client)
    return sources, client


def check(sources: Sources, client: TgClient, gate: Gate | None = None) -> int:
    """One line per finding; the exit code is 1 when a line starts with "problem"."""
    problems = 0

    def say(kind, text):
        nonlocal problems
        problems += kind == "problem"
        print(f"{kind}: {text}")

    say("ok", f"Python {sys.version_info[0]}.{sys.version_info[1]}")
    path = find_tg(sources.settings().tg)
    if not path:
        say("problem", "no tg found: install taskgraph (claude plugin install taskgraph@ronica-skills) or set [app] tg in ~/.taskgraph/serve.toml")
        return 1
    say("ok", f"tg at {path}")
    with tempfile.TemporaryDirectory() as scratch:  # a store of its own: the probe must not create the owner's database
        probe = Store("probe", tuple(sorted(build_env(None, str(Path(scratch) / "probe.db")).items())), scratch)
        try:
            reply = client.run(probe, "taskgraph", "version")
        except TgError as e:
            say("problem", e.message)
            return 1
    if not isinstance(reply, dict) or reply.get("contract") != 1:
        say("problem", "taskgraph is older than 1.26.0. Run: claude plugin update taskgraph@ronica-skills")
        return 1
    say("ok", f"tg --json version: contract 1, taskgraph {reply.get('version')}")
    try:
        projects = sources.projects()
    except TgError as e:
        say("problem", e.message)
        return 1
    say("ok", f"{len(projects)} project(s): " + (", ".join(f"{p.name} ({p.backend})" for p in projects) or "none"))
    for project in projects:
        if project.error:
            say("problem", f"{project.name}: {project.error}")
    trust = (gate or Gate()).trust()
    how = "set in serve.toml" if trust["why"] == "explicit" else "the default"
    if not trust["on"]:
        say("note", f"trust_localhost is off ({how}): a direct page at 127.0.0.1 is read-only")
    elif trust["login"]:
        say("note", f"trust_localhost is on ({how}): a direct page at 127.0.0.1 answers decisions as {trust['login']}")
    else:
        say("note", f"trust_localhost is on ({how}) but no login is set (local_login, or the first [deciders] operator): a direct page at 127.0.0.1 stays read-only")
    if any(sources.registration(p.name) for p in projects) and shutil.which("claude", path=LAUNCHD_PATH) is None:
        say("problem", f"claude is not in {LAUNCHD_PATH}: Live cannot list the sessions of a registered project")
    if any(p.backend == "github" and not p.error for p in projects):
        gh = shutil.which("gh", path=LAUNCHD_PATH)
        if gh is None:
            say("problem", f"gh is not in {LAUNCHD_PATH}: a GitHub project needs it (or put GH_TOKEN in the plist)")
        else:
            env = {"PATH": LAUNCHD_PATH, "HOME": os.environ.get("HOME", "")}
            try:
                done = subprocess.run([gh, "auth", "status"], capture_output=True, text=True, env=env, timeout=30)
            except (OSError, subprocess.SubprocessError) as e:
                say("problem", f"gh could not run under a launchd-like environment: {e}")
            else:
                if done.returncode == 0:
                    say("ok", "gh is logged in under a launchd-like environment")
                else:
                    say("problem", "gh has no login under a launchd-like environment: run `gh auth login`, or put GH_TOKEN in the plist")
    else:
        say("ok", "no GitHub project: gh is not needed")
    return 1 if problems else 0


def holder(port: int) -> str:
    """Who answers on the port, for the log: the old tg serve, another copy of the app, or something else."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/version", timeout=1) as r:
            who = json.load(r).get("app")
    except Exception:  # noqa: BLE001 - anything that is not an answer of ours
        who = None
    if who == "taskgraph":
        return "the old tg serve holds it; stop it first: launchctl bootout gui/$UID/local.taskgraph-serve"
    if who == "taskgraph-app":
        return "another copy of the Taskgraph app is already running"
    return "something else holds it"


def main(argv=None) -> int:
    if sys.version_info < (3, 11):
        print(f"taskgraph-app needs Python 3.11 or later; this is {sys.version_info[0]}.{sys.version_info[1]}", file=sys.stderr)
        return 1
    parser = argparse.ArgumentParser(prog="taskgraph-app", description="The Taskgraph app: Plan, Live and Decisions on 127.0.0.1.")
    parser.add_argument("--port", type=int, default=7777)
    parser.add_argument("--check", action="store_true", help="resolve tg, list the projects, and print one line per problem")
    parser.add_argument("--rescan", type=float, default=5.0, help="seconds between reads of the registrations and serve.toml (tests: 0)")
    parser.add_argument("--projects-ttl", type=float, default=60.0, help="seconds a project list is kept (tests: 0)")
    parser.add_argument("--version-ttl", type=float, default=4.0, help="seconds a tg change token is trusted (tests: 0)")
    parser.add_argument("--version", action="store_true")
    args = parser.parse_args(argv)
    if args.version:
        print(app_version())
        return 0
    sources, client = build(args.rescan, args.version_ttl, args.projects_ttl)
    if args.check:
        return check(sources, client, Gate())
    web = ROOT / "dist"
    api = Api(sources, client, secrets.token_urlsafe(32))
    try:
        server = ThreadedServer(("127.0.0.1", args.port), make_handler(web, sources, client, api, app_version()))
    except OSError:
        print(f"error: port {args.port} in use: {holder(args.port)}", file=sys.stderr)
        return 1
    print(f"http://127.0.0.1:{server.server_address[1]}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
