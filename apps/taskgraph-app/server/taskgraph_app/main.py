"""The command line of the app: the server, and `--check` for install.sh."""
from __future__ import annotations

import argparse
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

from taskgraph_app.api import Api
from taskgraph_app.http import ThreadedServer, make_handler
from taskgraph_app.sources import Sources
from taskgraph_app.tgclient import TgClient, TgError, find_tg

ROOT = Path(__file__).resolve().parent.parent.parent  # <install folder>: VERSION, server/, dist/
LAUNCHD_PATH = "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"


def app_version() -> str:
    try:
        return (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "unknown"


def build(rescan: float, version_ttl: float) -> tuple[Sources, TgClient]:
    sources = Sources(rescan=rescan)
    client = TgClient(lambda: find_tg(sources.settings().tg), lambda: sources.settings().python or sys.executable, version_ttl=version_ttl)
    sources.bind(client)
    return sources, client


def check(sources: Sources, client: TgClient) -> int:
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
    try:
        projects = sources.projects()
    except TgError as e:
        say("problem", e.message)
        return 1
    say("ok", f"{len(projects)} project(s): " + (", ".join(f"{p.name} ({p.backend})" for p in projects) or "none"))
    for project in projects:
        if project.error:
            say("problem", f"{project.name}: {project.error}")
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


def main(argv=None) -> int:
    if sys.version_info < (3, 11):
        print(f"taskgraph-app needs Python 3.11 or later; this is {sys.version_info[0]}.{sys.version_info[1]}", file=sys.stderr)
        return 1
    parser = argparse.ArgumentParser(prog="taskgraph-app", description="The Taskgraph app: Plan, Live and Decisions on 127.0.0.1.")
    parser.add_argument("--port", type=int, default=7777)
    parser.add_argument("--check", action="store_true", help="resolve tg, list the projects, and print one line per problem")
    parser.add_argument("--rescan", type=float, default=5.0, help="seconds between reads of the registrations and serve.toml (tests: 0)")
    parser.add_argument("--version-ttl", type=float, default=4.0, help="seconds a tg change token is trusted (tests: 0)")
    parser.add_argument("--version", action="store_true")
    args = parser.parse_args(argv)
    if args.version:
        print(app_version())
        return 0
    sources, client = build(args.rescan, args.version_ttl)
    if args.check:
        return check(sources, client)
    web = ROOT / "dist"
    api = Api(sources, client, secrets.token_urlsafe(32))
    try:
        server = ThreadedServer(("127.0.0.1", args.port), make_handler(web, sources, client, api, app_version()))
    except OSError:
        print(f"error: port {args.port} in use", file=sys.stderr)
        return 1
    print(f"http://127.0.0.1:{server.server_address[1]}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
