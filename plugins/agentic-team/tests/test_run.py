"""Tests for scripts/run.py. Run: "$PY" plugins/agentic-team/tests/run_parallel.py (in parallel, the normal gate)
or: "$PY" -m unittest discover -s plugins/agentic-team/tests (serial, the reference)

Each test builds a temporary git repository as the root with a bare origin.git
beside it, a temporary Taskgraph database, a temporary HOME, the real tg.py from
plugins/taskgraph, and fakes first on PATH: `claude`, `gh`, `glab`, and `docker`. Each fake
logs every call and answers from files the test writes. Nothing here starts a
real Claude session or reaches a real code host.
"""

import atexit
import contextlib
import datetime
import functools
import io
import json
import os
import re
import shlex
import shutil
import signal
import socket
import stat
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import types
import traceback
import unittest
import warnings
import unittest.mock
from urllib.parse import quote as urlquote

os.environ.setdefault("AGENTIC_TEAM_TEST_EFFECT_CHECK", "1")  # run.py: a plain `sh` that changes state while writes are queued raises
HERE = os.path.dirname(os.path.abspath(__file__))
PLUGINS = os.path.dirname(os.path.dirname(HERE))
RUN = os.path.join(os.path.dirname(HERE), "scripts", "launch.py")
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))

import brief_reports  # noqa: E402
import briefs  # noqa: E402
import lifecycle  # noqa: E402
import mailrows  # noqa: E402
import verify_rules  # noqa: E402

import config  # noqa: E402
import host as codehost  # noqa: E402
import launch_rules  # noqa: E402
import lifecycle  # noqa: E402
import merge_rules as mrules  # noqa: E402
TG = os.path.join(PLUGINS, "taskgraph", "skills", "taskgraph", "scripts", "tg.py")
with open(os.path.join(os.path.dirname(HERE), ".claude-plugin", "plugin.json")) as fh:
    PLUGIN_VERSION = json.load(fh)["version"]

FAKE_CLAUDE = r'''#!/usr/bin/env python3
import json, os, re, signal, subprocess, sys, time

argv = sys.argv[1:]
config_dir = os.environ.get("CLAUDE_CONFIG_DIR")  # the Manager's config folder; None for the inherited one
with open(os.environ["FAKE_CLAUDE_LOG"], "a") as fh:
    fh.write(json.dumps(argv) + "\n")
with open(os.environ["FAKE_CLAUDE_LOG"] + ".dirs", "a") as fh:  # the same calls, with the config folder of each
    fh.write(json.dumps({"argv": argv, "dir": config_dir, "cwd": os.getcwd()}) + "\n")


def read(name):
    path = os.environ.get(name)
    return open(path).read() if path and os.path.isfile(path) else None


# The session list is $FAKE_CLAUDE_AGENTS, or <dir>/agents.json under CLAUDE_CONFIG_DIR=<dir> (the test makes the
# folder). With $FAKE_CLAUDE_STRICT_IDS set, stop, logs and rm of a session that the list lacks fail like the real CLI.
agents_path = os.path.join(config_dir, "agents.json") if config_dir else os.environ.get("FAKE_CLAUDE_AGENTS")
cmd = argv[0] if argv else ""
if os.environ.get("FAKE_CLAUDE_STRICT_IDS") and cmd in ("stop", "logs", "rm"):
    known = json.load(open(agents_path)) if agents_path and os.path.isfile(agents_path) else []
    if argv[1] not in [row.get("id") for row in known]:
        sys.stderr.write("No job matching '%s'\n" % argv[1])
        sys.exit(1)
if cmd == "agents":
    counter = os.environ["FAKE_CLAUDE_LOG"] + ".agentscalls"  # after the Nth call the list is $FAKE_CLAUDE_AGENTS_NEW
    count = int(open(counter).read()) + 1 if os.path.isfile(counter) else 1
    open(counter, "w").write(str(count))
    if os.environ.get("FAKE_CLAUDE_AGENTS_AFTER") and count > int(os.environ["FAKE_CLAUDE_AGENTS_AFTER"]):
        agents_path = os.environ["FAKE_CLAUDE_AGENTS_NEW"]
    wake = agents_path + ".wake" if agents_path else ""  # a resume whose row lags: the list lacks it for one more `agents`
    if wake and os.path.isfile(wake):
        pending = json.load(open(wake))
        if pending["reads"] > 0:
            pending["reads"] -= 1
            json.dump(pending, open(wake, "w"))
        else:
            rows = json.load(open(agents_path))
            open(agents_path, "w").write(json.dumps(rows + [pending["row"]]))
            os.remove(wake)
    print((open(agents_path).read() if agents_path and os.path.isfile(agents_path) else None) or "[]")
elif cmd == "--bg" and "--resume" in argv:  # `claude --bg --resume <sessionId> [flags] "<prompt>"`, as CLI 2.1.357 does it
    at = argv.index("--resume")
    wanted, after = argv[at + 1], argv[at + 2:]
    if os.environ.get("FAKE_CLAUDE_RESUME_FAIL"):
        sys.stderr.write(os.environ["FAKE_CLAUDE_RESUME_FAIL"] + "\n")
        sys.exit(1)
    rows = json.load(open(agents_path)) if agents_path and os.path.isfile(agents_path) else []
    found = [row for row in rows if row.get("sessionId") == wanted]
    flags = [a for a in after[:-1] if a.startswith("--")] if after else []
    if not found and flags and os.environ.get("FAKE_CLAUDE_REMOVED_ID"):
        # the job was removed (`claude rm`): its transcript stays. A resume with flags keeps the old id, since no job exists
        name = after[after.index("--name") + 1] if "--name" in after else ""
        rows.append({"id": os.environ["FAKE_CLAUDE_REMOVED_ID"], "name": name, "sessionId": wanted, "cwd": os.getcwd(),
                     "status": "busy", "state": "working", "pid": 4500})
        open(agents_path, "w").write(json.dumps(rows))
        sys.stdout.write("backgrounded \u00b7 %s \u00b7 %s\n" % (os.environ["FAKE_CLAUDE_REMOVED_ID"], name))
    elif found:
        # an option after --resume starts a COPY: a new job id and a new sessionId, and only the options that are passed
        copy, taken = "sess-copy", [row.get("id") for row in rows]
        while copy in taken:  # each resume makes a new id (CLI 2.1.325)
            copy += "-2"
        name = after[after.index("--name") + 1] if "--name" in after else ""
        row = dict(found[0], id=copy, name=name, sessionId="copy-" + wanted, status="busy", state="working", pid=4400,
                   startedAt=int(time.time() * 1000))
        if os.environ.get("FAKE_CLAUDE_RESUME_ROW_FAILS"):  # the session starts and fails at once (credit balance too low)
            row.update(state="failed")
            row.pop("status"), row.pop("pid")
        if os.environ.get("FAKE_CLAUDE_RESUME_LAGS"):
            json.dump({"row": row, "reads": int(os.environ["FAKE_CLAUDE_RESUME_LAGS"])}, open(agents_path + ".wake", "w"))
        else:
            open(agents_path, "w").write(json.dumps(rows + [row]))
        if os.environ.get("FAKE_CLAUDE_WAKE_SOCKET") and "--settings" in after:  # run the SessionStart hooks of a copy
            for group in json.loads(after[after.index("--settings") + 1])["hooks"].get("SessionStart", []):
                for hook in group["hooks"] if "fork" in group.get("matcher", "fork").split("|") else []:
                    subprocess.run([hook["command"], *hook.get("args", [])], input=json.dumps(
                        {"session_id": row["sessionId"], "source": "fork"}), text=True,
                        env=dict(os.environ, CLAUDE_CODE_MESSAGING_SOCKET=os.environ["FAKE_CLAUDE_WAKE_SOCKET"]))
        sys.stderr.write("note: background session %s keeps its own saved options, so the flags you passed started a copy "
                         "as %s.\n" % (found[0]["id"], copy))
        sys.stdout.write("backgrounded \u00b7 %s \u00b7 %s\n" % (copy, name))
    else:
        sys.stdout.write("backgrounded \u00b7 %s \u00b7 \n" % wanted)
    if os.environ.get("FAKE_CLAUDE_RESUME_KILLS_CALLER"):  # the resume happened; the command that ran it dies here
        os.kill(os.getppid(), signal.SIGKILL)
elif cmd == "--bg":
    wt = os.path.join(".claude", "worktrees", argv[argv.index("--worktree") + 1])
    if os.environ.get("FAKE_CLAUDE_DIRTY"):  # the session wrote a file before it failed
        open(os.path.join(wt, "junk.txt"), "w").write("x")
    if os.environ.get("FAKE_CLAUDE_COMMIT"):  # the session moved the branch
        subprocess.run(["git", "-C", wt, "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-q", "--allow-empty",
                        "-m", "x"], check=True)
    if os.environ.get("FAKE_CLAUDE_MOVE"):  # claude no longer reuses the prepared worktree
        subprocess.run(["git", "-C", wt, "checkout", "-q", "--detach", os.environ["FAKE_CLAUDE_MOVE"]], check=True)
    if os.environ.get("FAKE_CLAUDE_UNTRUSTED"):
        sys.stderr.write("Workspace not trusted. Run claude in the repository first.\n")
        sys.exit(1)
    if os.environ.get("FAKE_CLAUDE_BG_BREAKS_AGENTS"):  # from here on the session list cannot be read
        open(agents_path, "w").write("no list")
    if os.environ.get("FAKE_CLAUDE_BG_ERROR"):
        sys.stderr.write(os.environ["FAKE_CLAUDE_BG_ERROR"] + "\n")
        sys.exit(1)
    if os.environ.get("FAKE_CLAUDE_BG_ROW"):  # the new session shows up in `claude agents`
        row = os.environ["FAKE_CLAUDE_BG_ROW"].replace('"at-spawn"', str(int(time.time() * 1000)))
        open(agents_path, "w").write("[" + row + "]")
    if os.environ.get("FAKE_CLAUDE_BG_KILLS_CALLER"):  # the session started; the command that ran `claude --bg` dies here
        os.kill(os.getppid(), signal.SIGKILL)
        sys.exit(1)
    said = os.environ.get("FAKE_CLAUDE_BG_SAID")
    if said is None:  # what claude 2.1.311 prints: the short id and the name, then help lines
        name = argv[argv.index("--name") + 1]
        said = ("backgrounded \u00b7 sess-%s \u00b7 %s\n  claude stop sess-%s      stop this session\n"
                % (name, name, name))
    sys.stdout.write(said)
elif cmd == "stop":
    if os.environ.get("FAKE_CLAUDE_STOP_KILLS_CALLER"):  # the command that runs `claude stop` dies there
        os.kill(os.getppid(), signal.SIGKILL)
        sys.exit(1)
    if os.environ.get("FAKE_CLAUDE_STOP_FAIL"):
        sys.stderr.write("boom\n")
        sys.exit(1)
    if os.environ.get("FAKE_CLAUDE_STOP_STOPS_ROW"):  # like the real CLI: the row reads state "stopped" after it
        path = agents_path
        if path and os.path.isfile(path):
            rows = json.load(open(path))
            for row in rows:
                if row.get("id") == argv[1]:
                    row.pop("status", None)
                    row["state"] = "stopped"
            open(path, "w").write(json.dumps(rows))
    if os.environ.get("FAKE_CLAUDE_STOP_CLEARS_STATUS"):  # like the real CLI: the state stays, status and pid go
        path = agents_path
        if path and os.path.isfile(path):
            rows = json.load(open(path))
            for row in rows:
                if row.get("id") == argv[1]:
                    row.pop("status", None)
                    row.pop("pid", None)
            open(path, "w").write(json.dumps(rows))
elif cmd == "logs":
    folder = os.environ.get("FAKE_CLAUDE_LOGS_DIR")
    path = os.path.join(folder, argv[1] + ".txt") if folder else ""
    if path and os.path.isfile(path):
        sys.stdout.write(open(path).read())
    elif os.environ.get("FAKE_CLAUDE_LOGS_FAIL"):
        sys.stderr.write("no such session\n  try claude agents\n")
        sys.exit(1)
elif cmd == "rm":
    table = json.loads(read("FAKE_CLAUDE_RM") or "{}")
    entry = table.get(argv[1], {})
    if entry.get("exit") and "--discard-unpushed" not in argv:
        sys.stderr.write(entry.get("stderr", "") + "\n")
        sys.exit(entry["exit"])
    if os.environ.get("FAKE_CLAUDE_AFTER_RM"):  # a session started while the rows were being removed
        open(agents_path, "w").write(open(os.environ["FAKE_CLAUDE_AFTER_RM"]).read())
    if not entry.get("row_only"):  # like the real claude rm: the worktree goes with the session that owns it
        folder = argv[1][len("sess-"):] if argv[1].startswith("sess-") else argv[1]
        if re.fullmatch(r"task-\d+-\d+", folder):  # sess-task-<id>-<attempt>: the folder is task-<id>
            folder = folder.rsplit("-", 1)[0]
        for cmd_ in (["worktree", "remove", "-f", "-f", os.path.join(".claude", "worktrees", folder)],
                     ["branch", "-D", "worktree-" + folder]):
            subprocess.run(["git"] + cmd_, capture_output=True)
'''

# One template, written under two names. It logs argv to $FAKE_<NAME>_LOG, then answers from the JSON table
# in the file $FAKE_<NAME>: the longest table key that is a prefix of the joined argv wins. A value is
# {"stdout", "stderr", "exit"} or a list of them, consumed in order, the last one repeating.
FAKE_HOST = r'''#!/usr/bin/env python3
import json, os, signal, sys

name = os.path.basename(sys.argv[0]).upper()
argv = sys.argv[1:]
log = os.environ["FAKE_%s_LOG" % name]
with open(log, "a") as fh:
    fh.write(json.dumps(argv) + "\n")
if "-" in argv:  # a body on stdin
    with open(log + ".in", "a") as fh:
        fh.write(json.dumps({"argv": argv, "stdin": sys.stdin.read()}) + "\n")
path = os.environ.get("FAKE_" + name)
table = json.load(open(path)) if path and os.path.isfile(path) else {}
line = " ".join(argv)
keys = [k for k in table if line.startswith(k)]
if not keys:
    sys.stderr.write("fake: no answer for %s\n" % json.dumps(argv))
    sys.exit(1)
key = max(keys, key=len)
value = table[key]
if isinstance(value, list):
    seen = json.load(open(path + ".pos")) if os.path.isfile(path + ".pos") else {}
    index = seen.get(key, 0)
    seen[key] = index + 1
    json.dump(seen, open(path + ".pos", "w"))
    value = value[min(index, len(value) - 1)]
sys.stdout.write(value.get("stdout", ""))
sys.stderr.write(value.get("stderr", ""))
if os.environ.get("FAKE_HOST_KILLS_CALLER_AFTER") and line.startswith(os.environ["FAKE_HOST_KILLS_CALLER_AFTER"]):
    os.kill(os.getppid(), signal.SIGKILL)  # the call went through; the command that made it dies here
    sys.exit(1)
sys.exit(value.get("exit", 0))
'''

# The fake docker logs argv to $FAKE_DOCKER_LOG and answers from the JSON object in the file $FAKE_DOCKER:
# "containers" (docker inspect objects), "ghosts" (ids that ps lists and inspect no longer finds), and "fail"
# ("ps" or "inspect": that command prints "stderr" and exits 1). No file: no containers.
FAKE_DOCKER = r'''#!/usr/bin/env python3
import json, os, sys

argv = sys.argv[1:]
log = os.environ.get("FAKE_DOCKER_LOG")
if log:
    with open(log, "a") as fh:
        fh.write(json.dumps(argv) + "\n")
path = os.environ.get("FAKE_DOCKER")
state = json.load(open(path)) if path and os.path.isfile(path) else {}
containers = state.get("containers") or []
command = argv[0] if argv else ""
if command and command == state.get("fail"):
    sys.stderr.write((state.get("stderr") or "boom") + "\n")
    sys.exit(1)
if argv == ["ps", "-a", "-q", "--no-trunc"]:
    sys.stdout.write("".join(c["Id"] + "\n" for c in containers) + "".join(g + "\n" for g in state.get("ghosts") or []))
elif command == "inspect":
    known = {c["Id"]: c for c in containers}
    sys.stdout.write(json.dumps([known[i] for i in argv[1:] if i in known]) + "\n")
    missing = [i for i in argv[1:] if i not in known]
    if missing:
        sys.stderr.write("".join("error: no such object: %s\n" % i for i in missing))
        sys.exit(1)
else:
    sys.stderr.write("fake docker: no answer for %s\n" % json.dumps(argv))
    sys.exit(1)
'''

CHECKPOINT = "2026-10-26 10:00 SGT — completed: a; next: b; blocker: none"
SHA_A = "a" * 40


def transcript(output_tokens):
    records = [
        {"type": "user", "timestamp": "2026-10-26T01:00:00Z", "message": {"content": "hi"}},
        {"type": "assistant", "timestamp": "2026-10-26T01:05:00Z",
         "message": {"id": "m1", "usage": {"output_tokens": output_tokens, "input_tokens": 3,
                                           "cache_read_input_tokens": 5, "cache_creation_input_tokens": 7}}},
    ]
    return "".join(json.dumps(r) + "\n" for r in records)


class Doorbell:
    """A fake inbox socket of a session: it records each line that run.py posts. The path is short, as the real
    ones are (a Unix socket path holds about 104 bytes); nothing here touches /tmp/cc-socks."""

    def __init__(self, pid=4242):
        self.dir = tempfile.mkdtemp(prefix="at-", dir="/tmp")
        self.path = os.path.join(self.dir, f"{pid}.sock")  # a session's socket is named for its process
        assert len(self.path) < 100, self.path
        self.lines = []
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(self.path)
        self.server.listen(5)
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                conn, _ = self.server.accept()
            except OSError:
                return
            with conn:
                data = b""
                while chunk := conn.recv(4096):
                    data += chunk
                self.lines += [json.loads(line) for line in data.decode("utf-8").splitlines() if line]

    def wait_for(self, count, seconds=5):
        end = time.time() + seconds
        while len(self.lines) < count and time.time() < end:
            time.sleep(0.02)
        return self.lines

    def stop_listening(self):
        """Close the listening socket for good. On Linux, close() alone does not stop a socket while the serve thread
        is blocked in accept(): the kernel keeps it listening and a connect still succeeds. shutdown() first wakes
        accept() with an error (on macOS it fails with ENOTCONN, which does no harm)."""
        try:
            self.server.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.server.close()

    def refuse(self):
        """Stop listening but leave the socket file: a connect now gets ECONNREFUSED."""
        self.stop_listening()

    def close(self):
        self.stop_listening()
        shutil.rmtree(self.dir, ignore_errors=True)


def both_hosts(test):
    """Run a PR-mode test once for GitHub (gh) and once for GitLab (glab), each on a fresh repository."""
    @functools.wraps(test)
    def wrapper(self):
        for index, name in enumerate(("github", "gitlab")):
            with self.subTest(host=name):
                if index:
                    self.tearDown()
                    self.setUp()
                self.host = name
                test(self)
    return wrapper


CARD = ('--option A="<label>" --option B="<label>" --recommend <key> --default <key|hold> '
        '--long-term "<key>, because <reason>" --due-at <time> --context-file <file>')  # the fields that `add` asks of an operator decision, as a hint shows them
OPERATOR_DECISION = ["--option", "A=Keep it", "--option", "B=Drop it", "--recommend", "A", "--long-term", "A, because it is simpler.",
                     "--notes", "Why we ask."]
POLL_SCALE = 0.02  # the share of each pause between polls that the tests keep


_TEMPLATE = None


def repository_template():
    """(a repository with one empty commit on main, an empty bare repository) for a test to copy. Every test starts from the same
    two, and seven git processes for each test cost more than the copy. Made once in a process, removed when it ends."""
    global _TEMPLATE
    if _TEMPLATE is None:
        folder = tempfile.mkdtemp(prefix="agentic-team-template-")
        atexit.register(shutil.rmtree, folder, ignore_errors=True)
        repo, origin = os.path.join(folder, "repo"), os.path.join(folder, "origin.git")
        for argv in (["init", "-q", "-b", "main", repo], ["-C", repo, "config", "user.name", "t"],
                     ["-C", repo, "config", "user.email", "t@example.com"], ["-C", repo, "config", "commit.gpgsign", "false"],
                     ["-C", repo, "commit", "-q", "--allow-empty", "-m", "base"], ["init", "-q", "--bare", "-b", "main", origin]):
            subprocess.run(["git", *argv], check=True, capture_output=True)
        for hooks in (os.path.join(repo, ".git", "hooks"), os.path.join(origin, "hooks")):
            for sample in os.listdir(hooks):  # git's sample hooks: no test runs one
                os.remove(os.path.join(hooks, sample))
        _TEMPLATE = (repo, origin)
    return _TEMPLATE


def main_here(call, env, cwd, stdin, argv=None):
    """(exit code, stdout, stderr) of `call()`, the main of a program, in this process: under `env`, in `cwd`, with `argv` as sys.argv.
    The caller holds _SWAP: os.environ, the working folder and the standard streams belong to every thread."""
    out, err, before, code, opened, connect = io.StringIO(), io.StringIO(), os.getcwd(), 0, [], sqlite3.connect

    def recorded(*args, **kw):
        opened.append(connect(*args, **kw))
        return opened[-1]

    with unittest.mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
            unittest.mock.patch.object(sqlite3, "connect", recorded), unittest.mock.patch.object(sys, "argv", argv or sys.argv), \
            unittest.mock.patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO((stdin or "").encode("utf-8")), encoding="utf-8")):
        os.chdir(cwd)
        try:
            with warnings.catch_warnings():  # a program of its own shows none of the warnings that the test runner turns on
                warnings.simplefilter("ignore")
                code = call() or 0
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 0 if e.code is None else 1
            if isinstance(e.code, str):
                err.write(e.code + "\n")
        except Exception:  # noqa: BLE001 - a process ends with the traceback on stderr and exit code 1
            traceback.print_exc(file=err)
            code = 1
        finally:
            os.chdir(before)
            for conn in opened:  # a process closes its database when it ends
                conn.close()
    return code, out.getvalue(), err.getvalue()


def tg_main(argv, env, cwd, stdin):
    """(exit code, stdout, stderr) of tg with `argv`, from tgcli.main in this process."""
    if os.path.dirname(TG) not in sys.path:
        sys.path.insert(0, os.path.dirname(TG))
    import tgcli
    return main_here(lambda: tgcli.main(list(argv)), env, cwd, stdin)


@functools.lru_cache(maxsize=None)
def fake_code(text):
    return compile(text, "<fake>", "exec")


def fake_of(cmd, env):
    """(path, text) of the fake that `cmd` names on the PATH of `env`, when it is one of this file's fakes unchanged; else None."""
    if cmd[0] not in ("claude", "gh", "glab", "docker"):
        return None
    path = shutil.which(cmd[0], path=env.get("PATH", ""))
    if not path:
        return None
    with open(path, errors="replace") as fh:
        text = fh.read(len(FAKE_CLAUDE) + 1)
    return (path, text) if text in (FAKE_CLAUDE, FAKE_HOST, FAKE_DOCKER) else None


class ProgramsInThisProcess:
    """The `subprocess` that run.py sees while a test runs it in this process: a call of the real tg.py goes to tgcli.main here,
    a call of one of this file's fakes runs the fake's text here, and every other call starts its process. run.py itself is
    unchanged: on its own it starts each of them as a process."""

    def __getattr__(self, name):
        return getattr(subprocess, name)

    @staticmethod
    def run(cmd, *args, **kw):
        plain = (not args and isinstance(cmd, (list, tuple)) and set(kw) <= {"cwd", "input", "capture_output", "text", "env", "stdin"}
                 and kw.get("capture_output") and kw.get("text") and kw.get("stdin") in (None, subprocess.DEVNULL))
        if not plain:
            return subprocess.run(cmd, *args, **kw)
        cmd, env, cwd = list(cmd), kw.get("env") or dict(os.environ), kw.get("cwd") or os.getcwd()
        if cmd[:2] == [sys.executable, TG]:
            return subprocess.CompletedProcess(cmd, *tg_main(cmd[2:], env, cwd, kw.get("input")))
        if fake := fake_of(cmd, env):
            path, text = fake
            scope = {"__name__": "__main__", "__file__": path}
            return subprocess.CompletedProcess(cmd, *main_here(lambda: exec(fake_code(text), scope), env, cwd, kw.get("input"), [path, *cmd[1:]]))
        return subprocess.run(cmd, **kw)


def run_in_process(argv, env, cwd, transitions):
    """What `python run.py ARGV` gives (exit code, stdout, stderr), from run.main in this process, under `env` and in `cwd`. Each
    (phase, event, phase) that next_phase looks up goes to the file `transitions`, as with the wrapper of logged_run."""
    import run
    lookup = run.next_phase

    def logged(task, event):
        step = [run.stored_phase(task), event, None]
        try:
            step[2] = lookup(task, event)
            return step[2]
        finally:
            with open(transitions, "a") as fh:
                fh.write(json.dumps(step) + "\n")

    os.makedirs(os.path.dirname(transitions), exist_ok=True)
    out, err, before, code = io.StringIO(), io.StringIO(), os.getcwd(), 0
    with _SWAP, unittest.mock.patch.dict(os.environ, env, clear=True), unittest.mock.patch.object(run, "next_phase", logged), \
            unittest.mock.patch.object(run, "ACTIVE_BOARD", None), unittest.mock.patch.object(sys, "argv", ["run.py", *argv]), \
            unittest.mock.patch.object(run, "subprocess", ProgramsInThisProcess()), \
            unittest.mock.patch.object(sys, "stdin", io.StringIO("")), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        os.chdir(cwd)
        try:
            run.main(list(argv))
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 0 if e.code is None else 1
            if isinstance(e.code, str):
                err.write(e.code + "\n")
        except Exception:  # noqa: BLE001 - a process ends with the traceback on stderr and exit code 1
            traceback.print_exc(file=err)
            code = 1
        finally:
            os.chdir(before)
    return subprocess.CompletedProcess(["run.py", *argv], code, out.getvalue(), err.getvalue())


_SWAP = threading.Lock()


def tg_in_process(argv, env, stdin=None):
    """(exit code, stdout, stderr) of tg with `argv`, run in this process under `env`, one call at a time."""
    with _SWAP:
        return tg_main(argv, env, os.getcwd(), stdin)


class Base(unittest.TestCase):
    in_a_process = os.environ.get("AGENTIC_TEAM_TEST_PROCESSES", "0") not in ("", "0")  # True: every run.py command of the class is a process

    host = "github"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = os.path.realpath(self._tmp.name)
        self.root = os.path.join(self.dir, "repo")
        self.home = os.path.join(self.dir, "home")
        self.bin = os.path.join(self.dir, "bin")
        self.logs = os.path.join(self.dir, "logs")
        for path in (self.root, self.home, self.bin, self.logs):
            os.makedirs(path)
        repo, origin = repository_template()
        self.origin = os.path.join(self.dir, "origin.git")
        shutil.copytree(os.path.join(repo, ".git"), os.path.join(self.root, ".git"))
        shutil.copytree(origin, self.origin)
        with open(os.path.join(self.root, ".git", "config"), "a") as fh:  # what `git remote add origin` writes
            fh.write(f'[remote "origin"]\n\turl = {self.origin}\n\tfetch = +refs/heads/*:refs/remotes/origin/*\n')
        with open(os.path.join(self.root, ".git", "info", "exclude"), "a") as fh:
            fh.write(".claude/worktrees/\n.agentic-team/\n.agentic-team.toml\n")
        for name, text in (("claude", FAKE_CLAUDE), ("gh", FAKE_HOST), ("glab", FAKE_HOST), ("docker", FAKE_DOCKER)):
            fake = os.path.join(self.bin, name)
            with open(fake, "w") as fh:
                fh.write(text)
            os.chmod(fake, 0o755)
        self.log = os.path.join(self.dir, "claude.log")
        self.agents_file = os.path.join(self.dir, "agents.json")
        self.rm_file = os.path.join(self.dir, "rm.json")
        self.db = os.path.join(self.dir, "tasks.db")
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("TASKGRAPH_DB", "TASKGRAPH_TG", "CLAUDE_CONFIG_DIR",
                                 "CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_MESSAGING_TOKEN")}
        self.env.update({
            "HOME": self.home, "TASKGRAPH_DB": self.db,
            "PATH": self.bin + os.pathsep + os.environ.get("PATH", ""),
            "FAKE_CLAUDE_LOG": self.log, "FAKE_CLAUDE_AGENTS": self.agents_file,
            "FAKE_CLAUDE_LOGS_DIR": self.logs, "FAKE_CLAUDE_RM": self.rm_file,
            "FAKE_DOCKER": os.path.join(self.dir, "docker.json"), "FAKE_DOCKER_LOG": os.path.join(self.dir, "docker.log"),
            "FAKE_GH": os.path.join(self.dir, "gh.json"), "FAKE_GH_LOG": os.path.join(self.dir, "gh.log"),
            "FAKE_GLAB": os.path.join(self.dir, "glab.json"), "FAKE_GLAB_LOG": os.path.join(self.dir, "glab.log"),
            "AGENTIC_TEAM_TEST_POLL_SCALE": str(POLL_SCALE),  # the pauses between polls of a stop and of a host rebase
        })
        self.project = urlquote(codehost.parse_remote(self.origin)[1], safe="")  # the GitLab project path
        self.transitions = os.path.join(self.dir, "logged", "transitions.jsonl")
        self.unlisted_pairs = []  # the pairs a test sends on purpose that TRANSITIONS lacks
        self.write_config()

    def tearDown(self):
        import run as runner
        steps = []
        if os.path.isfile(self.transitions):
            with open(self.transitions) as fh:
                steps = [tuple(json.loads(line)) for line in fh]
        self._tmp.cleanup()
        self.assertEqual([s for s in steps if lifecycle.TRANSITIONS.get((s[0], s[1])) != s[2] or s[2] is None],
                         self.unlisted_pairs)

    # --- helpers

    def open_folder(self, folder):
        with contextlib.suppress(OSError):
            os.chmod(folder, 0o755)

    def git(self, *args, cwd=None):
        out = subprocess.run(["git", "-C", cwd or self.root, *args], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.strip()

    def write_config(self, extra="", sessions=""):
        with open(os.path.join(self.root, ".agentic-team.toml"), "w") as fh:
            fh.write('[taskgraph]\nproject = "demo"\n[sessions]\ntimezone = "UTC"\n' + sessions
                     + textwrap.dedent(extra))

    def orders(self, text, approved=True):
        """Write the standing orders. With `approved` they are as the owner left them: run.py stores them afresh."""
        if approved:
            for did in self.orders_decisions():
                self.tg("rm", str(did))
        os.makedirs(os.path.join(self.root, ".agentic-team"), exist_ok=True)
        with open(os.path.join(self.root, ".agentic-team", "standing-orders.md"), "w") as fh:
            fh.write(text)

    def accept_orders(self):
        """Store the present values of the orders as the first `record` of a project does."""
        path, lines = os.path.join(self.root, ".agentic-team", "standing-orders.md"), []
        if os.path.isfile(path):
            with open(path) as fh:
                lines = [line.strip() for line in fh]
        values = {"merge": mrules.merge_level(lines), "pr_manager": False,
                  "merge_rules": mrules.rules_values(config.load(self.root)["merge_rules"])}
        did = self.tg("add", "orders", "--type", "decision", "--meta", "hold_for=orders", "opened_by=run.py", "hold_values=" + json.dumps(values))["id"]
        row = self.add_result(did, "DECIDED", "Choice: approve\n", kind="decision", by="run.py")["id"]
        self.tg("edit", str(did), "--notes", f"Decided #{row}: approve", "--meta", f"decided_seen={row}", f"decided_row={row}",
                "decided_choice=approve", "decided_by=operator", "decided_at=now")
        self.tg("done", str(did))

    def orders_decisions(self):
        """The ids of the decisions that hold the approved values of the orders."""
        if not os.path.isfile(self.db):
            return []
        found = self.tg("ls", "--type", "decision", "--status", "open", "in_progress", "done")
        return [d["id"] for d in found if (d.get("meta") or {}).get("hold_for") == "orders"]

    def tg(self, *args, stdin=None, env=None):
        """A Taskgraph command that arranges or reads the state of a test. It runs in this process: a test makes about ten of these
        calls, and a new interpreter for each one cost more than everything else in the test."""
        code, stdout, stderr = tg_in_process(["--project", "demo", "--json", *args], env or self.env, stdin)
        self.assertEqual(code, 0, stderr)
        return json.loads(stdout)

    def add_task(self, title="Sweep domains", notes="Why: reason.\n- [ ] done", scope="src/", verify="make test",
                 start=False, depends=(), env=None, **meta):
        pairs = [f"scope={scope}", f"verify={verify}", "estimate=1"] + [f"{k}={v}" for k, v in meta.items()]
        args = ["add", title, "--notes", notes, "--meta", *pairs]
        for dep in depends:
            args += ["--depends", str(dep)]
        task_id = self.tg(*args, env=env)["id"]
        if start:
            self.tg("start", str(task_id), env=env)
        return task_id

    def add_result(self, task_id, status, body="", kind="task", attempt=1, by="worker"):
        return self.tg("result", "add", str(task_id), "--kind", kind, "--attempt", str(attempt), "--by", by,
                       "--status", status, "--body-file", "-", stdin=body)

    def results(self, task_id):
        return self.tg("result", "ls", str(task_id))

    def meta(self, task_id):
        return self.tg("show", str(task_id))["meta"]

    def status_of(self, task_id):
        return self.tg("show", str(task_id))["status"]

    def worktree(self, name, base="HEAD"):
        path = os.path.join(self.root, ".claude", "worktrees", name)
        self.git("worktree", "add", "-q", path, "-b", f"worktree-{name}", base)
        return path

    def wt_path(self, name):
        return os.path.join(self.root, ".claude", "worktrees", name)

    def wt_commit(self, wt, name="out.txt", text="x\n"):
        with open(os.path.join(wt, name), "w") as fh:
            fh.write(text)
        self.git("add", "-A", cwd=wt)
        self.git("commit", "-q", "-m", f"work on {name}", cwd=wt)
        return self.git("rev-parse", "HEAD", cwd=wt)

    def row(self, wtname, attempt=1, status="busy", state="working", name=None, **extra):
        """A row of `claude agents --json`. A task folder is shared by its attempts, so the id carries the
        attempt (sess-task-1-1, the id a real launch records); a verifier folder has one session."""
        cwd = os.path.join(self.root, ".claude", "worktrees", wtname)
        sid = f"sess-{wtname}-{attempt}" if re.fullmatch(r"task-\d+", wtname) else f"sess-{wtname}"
        return {"id": sid, "name": name or wtname, "cwd": cwd, "status": status, "state": state, **extra}

    @staticmethod
    def after_spawn():
        """A `startedAt` for a session that a command of the test is yet to start: after whatever time it notes first."""
        return int((time.time() + 60) * 1000)

    def age_launching(self, task, seconds):
        mark = self.meta(task)["launching"]
        at = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.tg("edit", str(task), "--meta", "launching=" + json.dumps({**mark, "at": at}))

    def finished(self, wtname, attempt=1, **extra):
        return self.row(wtname, attempt, status="idle", state="done", **extra)

    def entry(self, task, attempt=1, kind="task", worktree=None, name=None, model=None):
        """The `sessions` meta entry run.py records for a session it started (the default model of a launch is
        sonnet, of a verify opus)."""
        if kind == "verify":
            worktree = worktree or f"verify-{task}-{attempt}"
            return {"id": f"sess-{worktree}", "kind": kind, "attempt": attempt, "name": name or worktree,
                    "worktree": worktree, "model": model or "opus", "plugin": PLUGIN_VERSION}
        return {"id": f"sess-task-{task}-{attempt}", "kind": "task", "attempt": attempt,
                "name": name or f"task-{task}-{attempt}", "worktree": f"task-{task}", "model": model or "sonnet",
                "plugin": PLUGIN_VERSION}

    def launched(self, task, attempt=1, **over):
        """The entry that `launch` records: the session entry, with the role, tier and verify kind it stores."""
        return {**self.entry(task, attempt), "role": None, "tier": "implementation", "verify_kind": "code",
                **({"cause": "first"} if attempt == 1 else {}), **over}

    def record_sessions(self, task, *entries):
        self.tg("edit", str(task), "--meta", "sessions=" + json.dumps(list(entries)))

    def github_store(self, local=config.RUNTIME_META["local"]):
        """(env, tg) for run_cmd so that run.py reads a .taskgraph.toml that maps the project to the GitHub backend with
        `local` keys, while tg (a wrapper that drops TASKGRAPH_CONFIG) keeps the test's SQLite store. A task with no
        `sessions` meta then looks like one whose local keys went with the cache."""
        path = os.path.join(self.dir, "taskgraph.toml")
        with open(path, "w") as fh:
            fh.write(f'version = 1\n[projects."demo"]\nbackend = "github"\nrepo = "o/r"\n'
                     f'[projects."demo".meta]\nlocal = {json.dumps(list(local))}\n')
        wrapper = os.path.join(self.dir, "tg-sqlite.py")
        with open(wrapper, "w") as fh:
            fh.write(f"import os, runpy, sys\nos.environ.pop('TASKGRAPH_CONFIG', None)\nsys.path.insert(0, {os.path.dirname(TG)!r})\n"
                     f"sys.argv[0] = {TG!r}\nrunpy.run_path({TG!r}, run_name='__main__')\n")
        return dict(self.env, TASKGRAPH_CONFIG=path), wrapper

    def agents(self, *rows):
        with open(self.agents_file, "w") as fh:
            json.dump(list(rows), fh)

    def docker(self, *containers, ghosts=(), fail=None, stderr="boom"):
        """What the fake docker answers: `containers` (from container()) for `ps` and `inspect`; `ghosts`, ids that
        ps lists and inspect no longer finds; `fail` = "ps" or "inspect" makes that command print `stderr` and
        exit 1."""
        with open(os.path.join(self.dir, "docker.json"), "w") as fh:
            json.dump({"containers": list(containers), "ghosts": list(ghosts), "fail": fail, "stderr": stderr}, fh)

    @staticmethod
    def container(cid, name, state="running", mounts=(), compose=None):
        """One `docker inspect` object with the fields run.py reads."""
        return {"Id": cid, "Name": "/" + name, "State": {"Status": state},
                "Mounts": [{"Type": "bind", "Source": source, "Destination": "/data"} for source in mounts],
                "Config": {"Labels": {"com.docker.compose.project.working_dir": compose} if compose else {}}}

    def docker_calls(self):
        path = os.path.join(self.dir, "docker.log")
        if not os.path.isfile(path):
            return []
        with open(path) as fh:
            return [json.loads(line) for line in fh if line.strip()]

    @staticmethod
    def touch(root, *names):
        """Write one line to each file, given as a /-separated path under root; make its folders."""
        for name in names:
            path = os.path.join(root, *name.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as fh:
                fh.write("x\n")

    def calls(self, command=None):
        if not os.path.isfile(self.log):
            return []
        with open(self.log) as fh:
            found = [json.loads(line) for line in fh if line.strip()]
        return [c for c in found if command is None or c[0] == command]

    def logged_run(self):
        """A wrapper of run.py that logs each (phase, event, phase) that next_phase looks up; tearDown checks that each
        one is a row of TRANSITIONS. A pair the table lacks is logged with no phase after it."""
        wrapper = os.path.join(self.dir, "logged", "run.py")
        if not os.path.isfile(wrapper):
            os.makedirs(os.path.dirname(wrapper), exist_ok=True)
            with open(wrapper, "w") as fh:
                fh.write(textwrap.dedent(f"""\
                    import json, sys
                    sys.path.insert(0, {os.path.dirname(RUN)!r})
                    import run
                    lookup = run.next_phase
                    def logged(task, event):
                        step = [run.stored_phase(task), event, None]
                        try:
                            step[2] = lookup(task, event)
                            return step[2]
                        finally:
                            with open({self.transitions!r}, "a") as fh:
                                fh.write(json.dumps(step) + "\\n")
                    run.next_phase = logged
                    run.main()
                    """))
        return wrapper

    def run_cmd(self, *args, pre=(), tg=TG, env=None, root=None):
        """One run.py command. It runs in this process, as tests of a module's interface do; `in_a_process` gives the
        process that a Manager starts, for the tests of what only a process shows."""
        argv = ["--root", root or self.root, *(["--tg", tg] if tg else []), *pre, *args]
        env = env or self.env
        dies = any("KILLS_CALLER" in name for name in env)  # a fake that kills the command that called it
        if self.in_a_process or dies or threading.current_thread() is not threading.main_thread():
            return subprocess.run([sys.executable, self.logged_run(), *argv], capture_output=True, text=True, cwd=self.dir, env=env)
        return run_in_process(argv, env, self.dir, self.transitions)

    def ok(self, *args, **kw):
        out = self.run_cmd(*args, **kw)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out

    def sweep_again(self):
        """Let the next `record` try the folders of merged tasks again, as after the sweep interval."""
        with contextlib.suppress(FileNotFoundError):
            os.remove(os.path.join(self.root, ".agentic-team", "last-sweep"))

    def events(self, *args, **kw):
        out = self.ok(*args, pre=["--json"], **kw)
        return json.loads(out.stdout)

    @staticmethod
    def named(events, name):
        return [e for e in events if e["event"] == name]

    def one(self, events, name):
        found = self.named(events, name)
        self.assertEqual(len(found), 1, f"{name} in {[e['event'] for e in events]}")
        return found[0]

    @staticmethod
    def section(text, name):
        match = re.search(rf"(?ms)^## {name}\n\n(.*?)(?=^## |\Z)", text)
        return match.group(1).strip() if match else None

    MAILBOX_PY = os.path.join(os.path.dirname(RUN), "mailbox.py")

    def inbox_file(self, name):
        return os.path.join(self.root, ".agentic-team", "inbox", name)

    def worker_settings(self, task, attempt, bypass=False):
        """The --settings JSON a launch passes: the check-in hook in exec form, and crossSessionInbound for bypass."""
        settings = {"hooks": {
            "SessionStart": [{"matcher": "startup|resume|fork", "hooks": [{"type": "command", "command": sys.executable, "args": [
                self.MAILBOX_PY, "--ctx", self.inbox_file(f"{task}-{attempt}.ctx.json"), "checkin"]}]}]}}
        paths = [os.path.join(self.root, ".agentic-team", "standing-orders.md"),
                 os.path.join(self.root, ".agentic-team.toml"), os.path.join(self.root, ".agentic-team.local.toml")]
        settings["permissions"] = {"deny": [f"Edit(/{p})" for p in dict.fromkeys(
            q for path in paths for q in (os.path.abspath(path), os.path.realpath(path)))]}
        if bypass:
            settings["crossSessionInbound"] = "accept"
        return json.dumps(settings, separators=(",", ":"))

    def brief(self, task_id, *extra, **kw):
        return self.ok("launch", str(task_id), "--dry-run", *extra, **kw).stdout

    def verifier_settings(self):
        """The --settings JSON of a verifier: the deny rules of a worker and nothing else."""
        permissions = json.loads(self.worker_settings(1, 1))["permissions"]
        return json.dumps({"permissions": permissions}, separators=(",", ":"))

    def task_wt(self, task_id=1):
        """The task's one worktree, created on first use."""
        path = self.wt_path(f"task-{task_id}")
        return path if os.path.isdir(path) else self.worktree(f"task-{task_id}")

    def pass_report(self, task_id=1, attempt=1, wt=None, head=None, branch=None):
        wt = wt or self.task_wt(task_id)
        head = head or self.wt_commit(wt)
        self.add_result(task_id, "PASS", f"Task: {task_id}\nStatus: PASS\nBranch: {branch or f'worktree-task-{task_id}'}\n"
                        f"Head: {head}\nWorktree: {wt}\nCheckpoint: {CHECKPOINT}\n", attempt=attempt)
        return wt, head

    def running_task(self, attempt=1, sessions=None, **meta):
        """A started task. It has the session run.py would have recorded for `attempt`, unless a test passes
        `sessions` (a list of entries; [] for an unrecorded row)."""
        task = self.add_task(start=True, attempt=attempt, **meta)
        entries = [self.entry(task, attempt)] if sessions is None else sessions
        self.record_sessions(task, *entries)
        return task

    def make_runner(self):
        return types.SimpleNamespace(root=self.root)

    def commit_file(self, name, text, cwd=None, message=None, binary=False):
        path = os.path.join(cwd or self.root, name)
        with open(path, "wb" if binary else "w") as fh:
            fh.write(text)
        self.git("add", "-A", cwd=cwd)
        self.git("commit", "-q", "-m", message or f"edit {name}", cwd=cwd)
        return self.git("rev-parse", "HEAD", cwd=cwd)

    def feature_branch(self, name="feature"):
        self.git("checkout", "-q", "-b", name)
        tip = self.commit_file(f"{name}.txt", "work\n")
        self.git("checkout", "-q", "main")
        return tip

    def merges(self):
        return self.git("log", "--merges", "--format=%s")

    def status_sections(self, *args):
        out = self.ok("status", *args)
        sections = {}
        for block in re.split(r"(?m)^## ", out.stdout)[1:]:
            sections[re.sub(r" \(\d+\)$", "", block.splitlines()[0])] = block
        return sections

    def hold_lock(self, name, seconds=1.0):
        """A process that holds a lock file of the run directory (`locks/<name>`) for a while. It prints `locked` first."""
        lock = os.path.join(self.root, ".agentic-team", "locks", name)
        holder = subprocess.Popen([sys.executable, "-c", "import fcntl,os,sys,time\n"
                                   "os.makedirs(os.path.dirname(sys.argv[1]), exist_ok=True)\n"
                                   "fh = open(sys.argv[1], 'a+'); fcntl.flock(fh, fcntl.LOCK_EX)\n"
                                   "print('locked', flush=True); time.sleep(float(sys.argv[2]))", lock, str(seconds)],
                                  stdout=subprocess.PIPE, text=True)
        self.assertEqual(holder.stdout.readline().strip(), "locked")
        return holder

    @staticmethod
    def release(holder):
        holder.wait()
        holder.stdout.close()

    def assert_awaiting(self, task):
        """Closed by run.py and not merged: in progress in Taskgraph, phase awaiting_merge."""
        self.assertEqual((self.status_of(task), self.meta(task).get("phase")), ("in_progress", "awaiting_merge"))

    # --- code host fakes (pr mode)

    def pr_config(self, extra=""):
        self.write_config(f'[merge]\nmode = "pr"\nhost = "{self.host}"\n' + extra)
        self.git("push", "-q", "origin", "main")

    def fake_host(self, **state):
        """Write the fake gh or glab answer table for one request state, in the dialect of self.host.

        number, state (OPEN MERGED CLOSED), merge_state (CLEAN BLOCKED BEHIND DIRTY DRAFT UNKNOWN), head,
        base, branch, merge_commit, squash_commit, listed (find_pr sees it), checks (buckets), runs (newest
        first: {id, attempt, state: success|failure|cancelled|pending, head}), jobs (GitLab, of the newest
        pipeline), dispatch (ok|none|error), merge (ok or an error message), then (a state change that the
        next view shows, as after a merge), comments (the conversation comments the list returns: a list of
        {"id", "body"}), comment ("ok", or an error message that makes the create and the edit fail with exit 1),
        extra (table entries added last)."""
        s = {"number": 1, "state": "OPEN", "merge_state": "CLEAN", "head": "f" * 40, "base": "main", "branch": "task-1",
             "merge_commit": None, "squash_commit": None, "listed": False, "checks": (), "runs": (), "jobs": (),
             "dispatch": "ok", "merge": "ok", "then": None, "comments": (), "comment": "ok", "extra": {}}
        s.update(state)

        def out(text="", exit=0, err=""):
            return {"stdout": text, "stderr": err, "exit": exit}

        def posted(text, gitlab=False):
            if s["comment"] == "ok":
                return out(text)
            return out(json.dumps({"message": s["comment"]}), exit=1) if gitlab else out(exit=1, err=s["comment"] + "\n")

        def at(run):
            return f"2026-10-26T10:{(run['id'] // 60) % 60:02d}:{run['id'] % 60:02d}Z"

        def views(build):
            now = build(s)
            if s["then"] == "unreadable":
                return [out(json.dumps(now)), out(exit=1, err="connection reset")]
            return [out(json.dumps(now))] + ([out(json.dumps(build({**s, **s["then"]})))] if s["then"] else [])

        n, runs = s["number"], list(s["runs"])
        if self.host == "github":
            words = {"UNKNOWN": "UNKNOWN"}

            def view(x):
                return {"number": x["number"], "url": f"https://github.com/o/r/pull/{x['number']}", "state": x["state"],
                        "headRefOid": x["head"], "headRefName": x["branch"], "baseRefName": x["base"],
                        "mergedAt": "2026-10-26T11:00:00Z" if x["state"] == "MERGED" else None,
                        "mergeCommit": {"oid": x["merge_commit"]} if x["merge_commit"] else None,
                        "mergeStateStatus": words.get(x["merge_state"], x["merge_state"])}

            shown = {"success": ("completed", "success"), "failure": ("completed", "failure"),
                     "cancelled": ("completed", "cancelled"), "pending": ("in_progress", None)}
            table = {
                "repo view": out(s["base"] + "\n"),
                "pr list": out(json.dumps([view(s)] if s["listed"] else [])),
                "pr create": out(f"https://github.com/o/r/pull/{n}\n"),
                "pr view": views(view),
                "pr checks": out(json.dumps([{"name": f"c{i}", "state": b, "bucket": b} for i, b in enumerate(s["checks"])]),
                                 exit=1 if "fail" in s["checks"] else 8 if "pending" in s["checks"] else 0),
                "pr merge": out() if s["merge"] == "ok" else out(exit=1, err=s["merge"] + "\n"),
                "run list": out(json.dumps([{"databaseId": r["id"], "attempt": r.get("attempt", 1),
                                             "status": shown[r["state"]][0], "conclusion": shown[r["state"]][1],
                                             "headSha": r.get("head") or s["head"], "url": f"https://ci.example/runs/{r['id']}",
                                             "createdAt": at(r)} for r in runs])),
                f"api repos/{{owner}}/{{repo}}/issues/{n}/comments?per_page=100&page=1": out(json.dumps(
                    [{"id": c["id"], "body": c["body"], "html_url": f"https://github.com/o/r/pull/{n}#issuecomment-{c['id']}"}
                     for c in s["comments"]])),
                f"api -X POST repos/{{owner}}/{{repo}}/issues/{n}/comments": posted(
                    json.dumps({"id": 55, "html_url": f"https://github.com/o/r/pull/{n}#issuecomment-55"})),
                "api -X PATCH repos/{owner}/{repo}/issues/comments/": posted(
                    json.dumps({"id": 55, "html_url": f"https://github.com/o/r/pull/{n}#issuecomment-55"})),
                "workflow run": {"ok": out(), "none": out(exit=1, err="HTTP 422: Workflow does not have 'workflow_dispatch' trigger\n"),
                                 "error": out(exit=1, err="HTTP 500: boom\n")}[s["dispatch"]],
            }
        else:
            words = {"CLEAN": "mergeable", "BLOCKED": "ci_must_pass", "BEHIND": "need_rebase", "DIRTY": "conflict",
                     "DRAFT": "draft_status", "UNKNOWN": "checking"}
            proj = f"projects/{self.project}"
            api = f"api {proj}"

            def view(x):
                return {"iid": x["number"], "web_url": f"https://gitlab.example.com/g/p/-/merge_requests/{x['number']}",
                        "state": {"OPEN": "opened", "MERGED": "merged", "CLOSED": "closed"}[x["state"]], "sha": x["head"],
                        "source_branch": x["branch"], "target_branch": x["base"],
                        "merged_at": "2026-10-26T11:00:00Z" if x["state"] == "MERGED" else None,
                        "merge_commit_sha": x["merge_commit"], "squash_commit_sha": x["squash_commit"],
                        "detailed_merge_status": words[x["merge_state"]], "has_conflicts": x["merge_state"] == "DIRTY"}

            word = {"success": "success", "failure": "failed", "cancelled": "canceled", "pending": "running"}
            pipes = [{"id": r["id"], "status": word[r["state"]], "web_url": f"https://ci.example/pipelines/{r['id']}",
                      "created_at": at(r), "sha": r.get("head") or s["head"]} for r in runs]
            if not pipes and s["checks"]:
                status = "failed" if "fail" in s["checks"] else "running" if "pending" in s["checks"] else "success"
                pipes = [{"id": 900, "status": status, "web_url": "https://ci.example/pipelines/900", "created_at": at({"id": 900}),
                          "sha": s["head"]}]
            merged = {**view({**s, "state": "MERGED"})}
            table = {
                api: out(json.dumps({"default_branch": s["base"]})),
                f"{api}/merge_requests/{n}/notes?": out(json.dumps(
                    [{"id": c["id"], "body": c["body"], "system": False} for c in s["comments"]])),
                f"api -X POST {proj}/merge_requests/{n}/notes": posted(json.dumps({"id": 55, "body": ""}), gitlab=True),
                f"api -X PUT {proj}/merge_requests/{n}/notes/": posted(json.dumps({"id": 55, "body": ""}), gitlab=True),
                f"{api}/merge_requests?": out(json.dumps([view(s)] if s["listed"] else [])),
                f"{api}/merge_requests/{n}": views(view),
                f"{api}/merge_requests/{n}/approvals": out(json.dumps({"approvals_left": 0})),
                f"api -X POST {proj}/merge_requests": out(json.dumps(view(s))),
                f"api -X PUT {proj}/merge_requests/{n}/merge": (out(json.dumps(merged)) if s["merge"] == "ok"
                                                              else out(json.dumps({"message": s["merge"]}), exit=1)),
                f"{api}/pipelines?": out(json.dumps(pipes)),
                f"api -X POST {proj}/pipeline": {"ok": out("{}"), "error": out(json.dumps({"message": "boom"}), exit=1),
                                                "none": out(json.dumps({"message": "Missing CI config file"}), exit=1)}[s["dispatch"]],
            }
            if pipes and s["jobs"]:
                table[f"{api}/pipelines/{pipes[0]['id']}/jobs"] = out(json.dumps(
                    [{"id": 5000 + i, "name": j["name"], "status": j["status"], "web_url": f"https://ci.example/jobs/{5000 + i}",
                      "created_at": "2026-10-26T10:00:00Z"} for i, j in enumerate(s["jobs"])]))
        table.update(s["extra"])
        path = os.path.join(self.dir, "gh.json" if self.host == "github" else "glab.json")
        for stale in (path, path + ".pos"):
            if os.path.isfile(stale):
                os.remove(stale)
        with open(path, "w") as fh:
            json.dump(table, fh)

    def host_log(self, name=None):
        """The argv lists the fake gh or glab was called with."""
        path = os.path.join(self.dir, f"{name or ('gh' if self.host == 'github' else 'glab')}.log")
        if not os.path.isfile(path):
            return []
        with open(path) as fh:
            return [json.loads(line) for line in fh if line.strip()]

    def host_calls(self, *words):
        """The logged calls whose joined argv starts with the words."""
        return [c for c in self.host_log() if " ".join(c).startswith(" ".join(words))]

    def host_stdin(self):
        path = os.path.join(self.dir, ("gh" if self.host == "github" else "glab") + ".log.in")
        if not os.path.isfile(path):
            return []
        with open(path) as fh:
            return [json.loads(line) for line in fh if line.strip()]

    def label(self, number=1):
        return f"PR #{number}" if self.host == "github" else f"MR !{number}"

    def merge_calls(self):
        return (self.host_calls("pr merge") if self.host == "github"
                else [c for c in self.host_log() if c[:3] == ["api", "-X", "PUT"] and c[3].endswith("/merge")])

    def create_calls(self):
        return (self.host_calls("pr create") if self.host == "github"
                else self.host_calls("api", "-X", "POST", f"projects/{self.project}/merge_requests", "-f"))

    def comment_posts(self):
        return (self.host_calls("api", "-X", "POST", "repos/{owner}/{repo}/issues/") if self.host == "github"
                else [c for c in self.host_log() if c[:3] == ["api", "-X", "POST"] and c[3].endswith("/notes")])

    def comment_edits(self):
        return (self.host_calls("api", "-X", "PATCH") if self.host == "github"
                else [c for c in self.host_log() if c[:3] == ["api", "-X", "PUT"] and "/notes/" in c[3]])

    def comment_bodies(self):
        """The bodies posted or edited, in order."""
        if self.host == "github":
            return [json.loads(e["stdin"])["body"] for e in self.host_stdin() if "--input" in e["argv"]]
        return [a[len("body="):] for c in self.comment_posts() + self.comment_edits() for a in c if a.startswith("body=")]

    def checkout(self):
        """What a pr-mode command must leave alone: the root's branch, HEAD, and porcelain."""
        return (self.git("branch", "--show-current"), self.git("rev-parse", "HEAD"), self.git("status", "--porcelain"))

    def fake_silent_push(self, code=0):
        """A git first on PATH whose push exits `code` and pushes nothing: 0 is a dropped connection during a long hook."""
        real = shutil.which("git")
        fake = os.path.join(self.bin, "git")
        with open(fake, "w") as fh:
            fh.write(f'#!/bin/sh\nfor a in "$@"; do [ "$a" = push ] && {{ echo "! [rejected] task-1 -> task-1 (stale info)" >&2; exit {code}; }}; done\nexec {real} "$@"\n')
        os.chmod(fake, 0o755)


    def log_push_dirs(self):
        """A pre-push hook that appends the directory it runs in to a file; push_dirs() reads it."""
        self.push_log = os.path.join(self.dir, "push-dirs")
        hook = os.path.join(self.root, ".git", "hooks", "pre-push")
        with open(hook, "w") as fh:
            fh.write(f"#!/bin/sh\npwd -P >> {self.push_log}\nexit 0\n")
        os.chmod(hook, 0o755)


    def push_dirs(self):
        with open(self.push_log) as fh:
            return fh.read().split()

    def remote_sha(self, branch="task-1"):
        out = subprocess.run(["git", "-C", self.origin, "rev-parse", "--verify", "-q", f"refs/heads/{branch}"],
                             capture_output=True, text=True)
        return out.stdout.strip() or None

    def pr_task(self, files=("out.txt", "x\n"), earlier=(), **meta):
        """A running task whose worker passed, in pr mode. `earlier` are (name, text) commits made before `files`.
        Returns (task, worktree, head)."""
        self.pr_config()
        task = self.running_task(base=json.dumps(self.git("rev-parse", "HEAD")), **meta)
        wt = self.task_wt(task)
        for item in earlier:
            self.wt_commit(wt, *item)
        wt, head = self.pass_report(task, wt=wt, head=self.wt_commit(wt, *files))
        self.agents(self.finished(f"task-{task}"))
        return task, wt, head

    def fresh(self):
        self.tearDown()
        self.setUp()

    def worktree_state(self):
        """(registered worktrees, worktree-* branches, folders under .claude/worktrees)"""
        folder = os.path.join(self.root, ".claude", "worktrees")
        return (len(re.findall(r"(?m)^worktree ", self.git("worktree", "list", "--porcelain"))),
                self.git("branch", "--list", "worktree-*"),
                sorted(os.listdir(folder)) if os.path.isdir(folder) else [])

    def swap_agents(self, *rows):
        """agents(), in one step: a `claude agents` that runs meanwhile reads the old rows or the new ones."""
        temp = self.agents_file + ".new"
        with open(temp, "w") as fh:
            json.dump(list(rows), fh)
        os.replace(temp, self.agents_file)

    def start_wait(self, *args):
        """`run.py --json wait --interval 0.2 <args>` in the background. It returns once the command has read
        `claude agents` twice: its starting state and its first poll are read, so a change made now is new. The
        command logs its claude calls to a file of its own, so the polls of another `wait` do not count."""
        handle, log = tempfile.mkstemp(dir=self.dir, prefix="wait-", suffix=".log")
        os.close(handle)
        proc = subprocess.Popen([sys.executable, RUN, "--root", self.root, "--tg", TG, "--json", "wait",
                                 "--interval", "0.2", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, cwd=self.dir, env=dict(self.env, FAKE_CLAUDE_LOG=log))
        deadline = time.time() + 30
        while True:
            with open(log) as fh:
                if sum(1 for line in fh if line.startswith('["agents"')) >= 2:
                    return proc
            if proc.poll() is not None:
                return proc
            self.assertLess(time.time(), deadline, "wait did not poll")
            time.sleep(0.05)

    def end_wait(self, proc):
        """The events of a `wait` from start_wait, once it has exited 0."""
        out, err = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 0, err)
        return json.loads(out)


class WaitPredicateTest(unittest.TestCase):
    """run.wait_needs_manager, run.wait_changes and run.pr_manager_live: which changes of the wait state end a `wait`."""

    def needs(self, key, old, new, **kw):
        import run as runner
        return runner.wait_needs_manager(key, old, new, **kw)

    def test_results(self):
        rows = ((1, "task", "PASS"),)
        quiet = [(2, "ack", "ACKED"), (2, "answer", "ANSWERED"), (2, "steer", "OPEN"), (2, "triage", "OK"),
                 (2, "note", "OK"), (2, "check", "OK")]
        loud = [(2, "task", "PASS"), (2, "verify", "PASS"), (2, "revise", "ISSUES"), (2, "ask", "OPEN"),
                (2, "check", "MISSING")]
        cases = [((), rows, True), (rows, rows, False), (rows + (quiet[0],), rows, False)]
        cases += [(rows, rows + (row,), False) for row in quiet]
        cases += [(rows, rows + (row,), True) for row in loud]
        cases += [(rows, rows + (quiet[0], (3, "ask", "OPEN")), True), (rows, rows + (quiet[0], quiet[1]), False)]
        for old, new, want in cases:
            with self.subTest(old=old, new=new):
                self.assertEqual(self.needs(("results", 1), old, new), want)

    def test_sessions_wake_on_any_change(self):
        busy, idle = ("busy", "working", None, False, False, False), ("idle", "working", None, False, False, False)
        prompt = ("waiting", "blocked", "permission prompt", False, True, False)
        ended = ("idle", "done", None, True, False, True)
        for old, new, want in [(busy, idle, True), (idle, busy, True), (busy, prompt, True), (busy, ended, True),
                               (busy, None, True), (None, busy, True), (busy, busy, False)]:
            with self.subTest(old=old, new=new):
                self.assertEqual(self.needs(("session", 1, "s"), old, new), want)

    def test_requests(self):
        def request(state="OPEN", merge_state="CLEAN", head="a" * 40, blockers=None):
            return ("PR #1", state, merge_state, head, blockers)
        open_, behind, moved = request(), request(merge_state="BEHIND"), request(head="b" * 40)
        blocked = request(merge_state="BLOCKED")
        silent = [(open_, behind), (open_, request(merge_state="DIRTY")), (blocked, request(merge_state="BLOCKED", blockers="CI")),
                  (open_, moved), (open_, "error"), ("error", open_), (request("MERGED"), request("MERGED", "UNKNOWN"))]
        wakes = [(open_, request("MERGED")), (open_, request("CLOSED")), (None, request("CLOSED")), ("error", request("MERGED"))]
        for old, new in silent:  # a live pr-manager
            with self.subTest(live=True, old=old, new=new):
                self.assertFalse(self.needs(("request", 1), old, new, pr_manager=True))
        for old, new in wakes:
            for live in (True, False):
                with self.subTest(live=live, old=old, new=new):
                    self.assertTrue(self.needs(("request", 1), old, new, pr_manager=live))
        for old, new in silent[:-1]:  # no pr-manager: any change wakes
            with self.subTest(live=False, old=old, new=new):
                self.assertTrue(self.needs(("request", 1), old, new))
        self.assertTrue(self.needs(("request", 1), open_, moved, pr_manager=True, after_rebase=True))
        self.assertFalse(self.needs(("request", 1), open_, behind, pr_manager=True, after_rebase=True))

    def test_ci_and_decisions_wake_on_any_change(self):
        for old, new, want in [((1, 1, "pending"), (1, 1, "success"), True), ((1, 1, "pending"), (1, 2, "pending"), True),
                               (None, (1, 1, "pending"), True), ("error", (1, 1, "pending"), True),
                               ((1, 1, "pending"), (1, 1, "pending"), False)]:
            with self.subTest(old=old, new=new):
                self.assertEqual(self.needs(("ci", 1), old, new, pr_manager=True), want)
        for old, new, want in [(None, "open", True), ("open", "open", False), ("open", "blocked", True), ("open", None, True)]:
            with self.subTest(old=old, new=new):
                self.assertEqual(self.needs(("decision", 5), old, new), want)

    def test_changes_lists_only_the_rows_that_wake(self):
        import run as runner
        busy = ("busy", "working", None, False, False, False)
        before = {("results", 1): ((1, "task", "PASS"),), ("session", 1, "s"): busy}
        after = {("results", 1): ((1, "task", "PASS"), (2, "ack", "ACKED"), (3, "ask", "OPEN")), ("session", 1, "s"): busy}
        self.assertEqual(runner.wait_changes(before, after), [(1, None, "new result #3: ask OPEN")])
        self.assertEqual(runner.wait_changes(before, before), [])
        self.assertEqual(runner.wait_changes(before, {**before, ("results", 1): ()}), [])

    def test_pr_manager_live(self):
        import types
        import run as runner
        bell = Doorbell(pid=4242)
        self.addCleanup(bell.close)
        run_dir = tempfile.mkdtemp(prefix="at-run-")
        self.addCleanup(shutil.rmtree, run_dir, True)
        root = "/Users/me/projects/this-repo"
        run = types.SimpleNamespace(run_dir=run_dir, root=root, rows=[])

        def session(row):
            return types.SimpleNamespace(
                name=row.get("name", ""), row=row, cwd=row.get("cwd", ""), waiting=row.get("waitingFor"),
                finished=row.get("state") == "stopped", live=row.get("state") != "stopped",
                ghost=not row.get("status") and not row.get("pid"))
        run.sessions = lambda: [session(r) for r in run.rows]
        self.assertFalse(runner.pr_manager_live(run))  # no addr file
        with open(os.path.join(run_dir, "pr-manager.addr"), "w") as fh:
            fh.write(f"uds:{bell.path}\n")
        self.assertFalse(runner.pr_manager_live(run))  # a socket, no row
        idle = {"pid": 4242, "cwd": root, "kind": "background", "name": "hr-pr-manager", "status": "idle", "state": "working"}
        for row, want in [(idle, True),  # the row of a real pr-manager between /loop rounds
                          ({**idle, "status": "busy"}, True),
                          ({**idle, "state": "blocked"}, True),  # turn over, no prompt: record's turn_over, not stuck
                          ({**idle, "cwd": "/Users/me/projects/other-repo"}, False),
                          ({**idle, "pid": 1}, False),
                          ({**idle, "pid": 1, "name": "pr-manager"}, False),  # a name alone never counts
                          ({**idle, "status": "waiting", "state": "blocked", "waitingFor": "permission prompt"}, False),
                          ({**idle, "state": "stopped", "status": None}, False)]:
            run.rows = [row]
            with self.subTest(row=row):
                self.assertEqual(runner.pr_manager_live(run), want)
        bell.close()
        run.rows = [idle]
        self.assertFalse(runner.pr_manager_live(run))  # the socket is gone

    def test_request_on_another_base_is_never_excluded(self):
        def request(merge_state, base_ok):
            return ("PR #1", "OPEN", merge_state, "a" * 40, None, base_ok)
        self.assertFalse(self.needs(("request", 1), request("CLEAN", True), request("BEHIND", True), pr_manager=True))
        self.assertTrue(self.needs(("request", 1), request("CLEAN", False), request("BEHIND", False), pr_manager=True))
        self.assertTrue(self.needs(("request", 1), request("CLEAN", True), request("BEHIND", False), pr_manager=True))


class RunTest(Base):
    # --- common

    def test_01_not_a_repository_root(self):
        plain = os.path.join(self.dir, "plain")
        os.makedirs(plain)
        out = self.run_cmd("record", root=plain)
        self.assertEqual(out.returncode, 2)
        self.assertIn(plain, out.stderr)
        self.assertIn("not a repository root", out.stderr)
        sub = os.path.join(self.root, "sub")
        os.makedirs(sub)
        out = self.run_cmd("record", root=sub)
        self.assertEqual(out.returncode, 2)
        self.assertIn(sub, out.stderr)

    def test_02_config_problem(self):
        with open(os.path.join(self.root, ".agentic-team.toml"), "w") as fh:
            fh.write('[taskgraph]\nproject = "TODO"\n')
        out = self.run_cmd("record")
        self.assertEqual(out.returncode, 2)
        self.assertIn("taskgraph.project is TODO", out.stderr)

    def test_03_tg_resolution(self):
        env = dict(self.env, TASKGRAPH_TG=TG)
        self.assertEqual(self.run_cmd("record", tg=None, env=env).returncode, 0)
        out = self.run_cmd("record", tg=os.path.join(self.dir, "missing-tg.py"), env=env)
        self.assertEqual(out.returncode, 1)
        self.assertIn("tg", out.stderr)

    # --- brief rendering, through launch --dry-run

    def test_06_unscoped_task_is_refused_with_the_fix(self):
        task = self.tg("add", "Sweep", "--notes", "Exit test: it works")["id"]
        out = self.run_cmd("launch", str(task), "--dry-run")
        self.assertEqual(out.returncode, 2)
        for word in ("not scoped", "GOAL", "SCOPE", "VERIFY", f"edit {task} --meta scope="):
            self.assertIn(word, out.stderr)
        self.assertNotIn("ACCEPTANCE", out.stderr)

    def test_06c_record_lists_an_unscoped_ready_task_under_needs_refine(self):
        scoped = self.add_task("Scoped")
        bare = self.tg("add", "Later", "--notes", "Why: later.\n- [ ] it works")["id"]  # a skeleton: no SCOPE or VERIFY
        events = self.events("record")
        self.assertEqual(self.one(events, "ready")["detail"], f"#{scoped}")
        self.assertIn("Later (needs refine)", self.ok("status").stdout)
        refine = self.one(events, "needs-refine")
        self.assertEqual(refine["task"], bare)
        self.assertIn("missing SCOPE, VERIFY", refine["detail"])
        self.assertNotIn("GOAL", refine["detail"])
        self.assertIn(f"edit {bare} --meta scope=", refine["next"])
        self.tg("edit", str(bare), "--meta", "scope=src/", "verify=make test")
        events = self.events("record")
        self.assertEqual(self.one(events, "ready")["detail"], f"#{scoped} #{bare}")
        self.assertEqual(self.named(events, "needs-refine"), [])

    def test_11_report_command_runs_in_bash(self):
        odd = os.path.join(self.dir, "we ird $dir")
        os.makedirs(odd)
        os.symlink(os.path.dirname(TG), os.path.join(odd, "bin"))
        tg = os.path.join(odd, "bin", "tg.py")
        env = dict(self.env, TASKGRAPH_DB=os.path.join(odd, "my $db.sqlite"))
        task = self.add_task(env=env)
        self.ok("launch", str(task), tg=tg, env=env)  # not a dry run: the command reads the context file that launch writes
        text = self.calls("--bg")[0][-1]
        command = re.search(r"```sh\n(.*?)\n```", self.section(text, "REPORT"), re.S).group(1)
        body = "Task: 1\nStatus: PASS\nIssues: a $HOME `date` \"quoted\" line\n"
        path = re.search(r"(?m)^`(.+)`$", self.section(text, "REPORT")).group(1)
        os.makedirs(os.path.dirname(path))
        with open(path, "w") as fh:
            fh.write(body)
        command = command.replace("<STATUS>", "PASS")
        out = subprocess.run(["bash", "-c", command], capture_output=True, text=True, env=env)
        self.assertEqual(out.returncode, 0, out.stderr)
        result = self.tg("result", "ls", str(task), env=env)[0]
        self.assertEqual((result["kind"], result["attempt"], result["author"], result["status"]),
                         ("task", 1, "task-1-1", "PASS"))
        self.assertEqual(result["body"], body)

    def verify_context(self, task, *extra):
        text = self.ok("verify", str(task), "--dry-run", *extra).stdout
        return self.section(text, "CONTEXT"), self.section(text, "VERIFY"), text

    def test_13_verify_brief_checksum_output_has_no_base(self):
        task = self.running_task()
        self.add_result(task, "PASS", "Task: 1\nStatus: PASS\nFiles: sums.txt\n")
        context, _, _ = self.verify_context(task, "--ref", "sums.txt abc")
        self.assertIn("Base commit: none; the output is outside git.", context)
        self.assertNotIn("Head commit:", context)

    def test_108_verify_skill_skeleton_checks_the_project_first(self):
        with open(os.path.join(os.path.dirname(HERE), "templates", "project-verify-skill-code.md")) as fh:
            text = fh.read()
        self.assertLess(text.index("## Checks"), text.index("## Launch"))
        checks = text[text.index("## Checks"):text.index("## Launch")]
        for kind in ("- Lint: TODO", "- Format check: TODO", "- Type check: TODO", "- Other static analysis: TODO", "- Tests: TODO"):
            self.assertIn(kind, checks)
        for want in ("When a kind is missing, stop and tell the user.", "ask the user to add it",
                     "do not add the tool yourself", "Write `none: <reason>` only when\nthe user says", "never `pre-commit install`"):
            self.assertIn(want, checks)
        self.assertIn("ask the user to add the ones it lacks", text.split("---")[1])

    def test_99_the_project_verify_skill_skeletons(self):
        templates = os.path.join(os.path.dirname(HERE), "templates")
        headings = {"project-verify-skill-code.md": ("Checks", "Launch", "Doctor", "Drive", "Features", "Evidence", "Cleanup"),
                    "project-verify-skill-document.md": ("Sources", "Recompute", "Consistency", "Render", "Review")}
        for name, wanted in headings.items():
            with self.subTest(name):
                with open(os.path.join(templates, name)) as fh:
                    text = fh.read()
                self.assertTrue(text.startswith("---\nname: verify\n"))
                front = text.split("---\n")[1]
                (description,) = [line for line in front.splitlines() if line.startswith("description:")]
                self.assertLessEqual(len(description[len("description:"):].strip()), 1024)
                found = re.findall(r"(?m)^## (.+)$", text)
                self.assertEqual(tuple(found), wanted)
                self.assertRegex(text, r"(?i)never (stop a process )?by name")
                self.assertIn("leftover container:", text)
                self.assertIn("TODO", text)
                for banned in ("python3" + ' "', '"$PY"', "$PY ", '"$TG"'):
                    self.assertNotIn(banned, text)
                self.assertNotRegex(text, r'R="')

    # --- launch

    def test_14_stop_first_line_halts_launch(self):
        task = self.add_task()
        self.orders("# Standing orders\n\nSTOP: paused\n")
        out = self.run_cmd("launch", str(task))
        self.assertEqual(out.returncode, 3)
        self.assertIn("STOP: paused", out.stderr)
        self.orders("1. STOP: paused\n")
        self.assertEqual(self.run_cmd("launch", str(task)).returncode, 3)
        self.orders("1. Keep tests green\nSTOP: paused\n")
        self.assertEqual(self.run_cmd("launch", str(task), "--dry-run").returncode, 0)
        self.orders("<!--\nSTOP: example\n-->\n\nNone yet.\n")
        self.assertEqual(self.run_cmd("launch", str(task), "--dry-run").returncode, 0)

    def test_16_model_resolution(self):
        self.write_config('[models.overrides]\n"data migration" = { model = "opus", effort = "high" }\n')
        mech = self.add_task(tier="mechanical")
        over = self.add_task(tier="data migration")
        plain = self.add_task()
        unknown = self.add_task(tier="poetry")

        def command(task, *extra):
            out = self.run_cmd("launch", str(task), "--dry-run", *extra)
            self.assertEqual(out.returncode, 0, out.stderr)
            return out.stderr

        self.assertIn("--model haiku --permission-mode", command(mech))
        self.assertIn("--model opus --effort high", command(over))
        self.assertIn("--model sonnet --effort high", command(plain))
        self.assertIn("--model opus --permission-mode", command(plain, "--tier", "judgement"))
        self.assertIn("--model x --effort low", command(plain, "--model", "x", "--effort", "low"))
        out = self.run_cmd("launch", str(unknown), "--dry-run")
        self.assertEqual(out.returncode, 2)
        self.assertIn("no tier or models.overrides entry named 'poetry'", out.stderr)

    def test_17_refusals_by_task_state(self):
        decision = self.tg("add", "Q?", "--type", "decision")["id"]
        out = self.run_cmd("launch", str(decision))
        self.assertEqual(out.returncode, 2)
        self.assertIn("is a decision", out.stderr)
        finished = self.add_task()
        self.tg("done", str(finished))
        out = self.run_cmd("launch", str(finished))
        self.assertEqual((out.returncode, "is done" in out.stderr), (2, True))
        blocked = self.add_task(depends=(self.add_task(),))
        out = self.run_cmd("launch", str(blocked))
        self.assertEqual(out.returncode, 2)
        self.assertIn("waits for #", out.stderr)

    def test_17_decision_that_blocks_a_started_task(self):
        task = self.running_task()
        self.add_result(task, "BLOCKED", "Task: 1\nStatus: BLOCKED\n")
        gate = self.tg("add", "Which way?", "--type", "decision", "--meta", "decider=operator", "--blocks", str(task))["id"]
        out = self.run_cmd("launch", str(task))
        self.assertEqual(out.returncode, 2)
        self.assertIn(f"waits for #{gate} (decision)", out.stderr)
        self.assertEqual(self.calls("--bg"), [])
        self.tg("edit", str(gate), "--notes", "go left")
        self.tg("done", str(gate))
        self.worktree("task-1")
        self.assertEqual(self.run_cmd("launch", str(task)).returncode, 0)

    def test_17a_launch_finishes_an_unfinished_pause_first(self):
        task = self.running_task()
        wt = self.worktree("task-1")
        self.add_result(task, "STOPPED", f"Session: sess-task-1-1\nWorktree: {wt}\nBranch: worktree-task-1\n"
                        "Stopped: now\nFiles: wip.txt\n", by="manager")
        with open(os.path.join(wt, "wip.txt"), "w") as fh:
            fh.write("half done\n")
        self.agents()
        dry = self.events("launch", str(task), "--dry-run")
        self.assertTrue(any("launch commits its WIP" in e["detail"] for e in self.named(dry, "warn")), dry)
        self.ok("launch", str(task))
        stopped = [r for r in self.results(task) if r["status"] == "STOPPED"]
        head = re.search(r"(?m)^Head: (\S+)", stopped[-1]["body"]).group(1)
        self.assertIn("wip.txt", self.git("show", "--name-only", "--format=", head, cwd=wt))
        with open(os.path.join(self.root, ".agentic-team", "briefs", f"task-{task}-2.md")) as fh:
            at = re.search(r"Attempt 2\. Your worktree is at `(\w+)` on branch `worktree-task-1`", fh.read()).group(1)
        self.git("merge-base", "--is-ancestor", head, at, cwd=wt)  # attempt 2 builds on the committed WIP
        self.assertIn("--worktree task-1 ", self.run_cmd("launch", str(task), "--dry-run").stderr)

    def test_21_cap_counts_live_workers_and_verifiers(self):
        self.write_config(sessions="max_parallel = 1\n")
        task = self.add_task()
        self.agents(self.row("task-9"))
        out = self.run_cmd("launch", str(task))
        self.assertEqual(out.returncode, 2)
        self.assertIn("cap full: 1/1 sessions live", out.stderr)
        self.agents(self.finished("task-9"))
        out = self.run_cmd("launch", str(task), "--dry-run")
        self.assertEqual(out.returncode, 0)
        self.assertNotIn("cap full", out.stdout)
        self.agents(self.row("verify-9-1"))
        out = self.run_cmd("launch", str(task), "--dry-run")  # a dry run starts nothing: it warns and shows the brief
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("cap full: 1/1 sessions live", out.stdout)
        self.assertIn("(dry run: shown anyway)", out.stdout)

    def test_21_a_ghost_row_does_not_fill_the_cap(self):
        self.write_config(sessions="max_parallel = 1\n")
        task = self.add_task()
        self.agents(self.row("task-9", status=None, state="working"))
        out = self.run_cmd("launch", str(task), "--dry-run")
        self.assertEqual(out.returncode, 0)
        self.assertNotIn("cap full", out.stdout)
        self.agents(self.row("task-9", status="busy", state="working", pid=1234))
        out = self.run_cmd("launch", str(task), "--dry-run")
        self.assertEqual(out.returncode, 0)
        self.assertIn("cap full: 1/1", out.stdout)

    def test_22_untrusted_workspace(self):
        task = self.add_task()
        env = dict(self.env, FAKE_CLAUDE_UNTRUSTED="1")
        out = self.run_cmd("launch", str(task), env=env)
        self.assertEqual(out.returncode, 1)
        self.assertIn("not trusted", out.stderr)
        self.assertIn("accept the trust prompt", out.stderr)
        self.assertEqual(self.status_of(task), "open")
        self.assertNotIn("session", self.meta(task))

    def clash(self, case):
        """Leave a branch, folder or registration at task-1 for `case`."""
        if case == "branch at base":
            self.git("branch", "worktree-task-1")
        elif case == "branch ahead":
            self.git("checkout", "-q", "-b", "worktree-task-1")
            self.commit_file("a.txt", "a\n")
            self.commit_file("b.txt", "b\n")
            self.git("checkout", "-q", "main")
        elif case == "plain folder":
            os.makedirs(self.wt_path("task-1"))
            with open(os.path.join(self.wt_path("task-1"), "keep.txt"), "w") as fh:
                fh.write("mine\n")
        elif case == "registered worktree":
            self.worktree("task-1")
        else:  # a stale registration: the folder is gone
            shutil.rmtree(self.worktree("task-1"))

    def clear_clash(self):
        shutil.rmtree(self.wt_path("task-1"), ignore_errors=True)
        self.git("worktree", "prune")
        if self.git("branch", "--list", "worktree-task-1"):
            self.git("branch", "-D", "worktree-task-1")

    def test_23_launch_refuses_an_existing_branch_or_folder_and_creates_nothing(self):
        task = self.add_task()
        short = self.git("rev-parse", "--short=7", "HEAD")
        cases = {
            "branch at base": ([f"branch worktree-task-1 is at {short}; nothing is on it", "`git branch -D worktree-task-1`"],
                               ["git worktree"]),
            "branch ahead": ([f"holds 2 commits beyond {short}; remove it only if you do not need them"], ["git worktree"]),
            "plain folder": (["folder .claude/worktrees/task-1 is a plain folder, not a git worktree",
                              "move or delete .claude/worktrees/task-1 yourself"], ["git worktree remove", "--force"]),
            "registered worktree": (["is a git worktree", "`git worktree remove .claude/worktrees/task-1`",
                                     "`git branch -D worktree-task-1`"], ["--force"]),
            "stale registration": (["stale worktree registration", "`git worktree prune`"], ["git branch -D", "--force"]),
        }
        for case, (present, absent) in cases.items():
            with self.subTest(case):
                self.clash(case.replace("stale registration", "stale"))
                before = self.worktree_state()
                out = self.run_cmd("launch", str(task))
                self.assertEqual(out.returncode, 2, out.stderr)
                for text in present:
                    self.assertIn(text, out.stderr)
                for text in absent:
                    self.assertNotIn(text, out.stderr)
                self.assertIn("Nothing was created. To reuse this name: ", out.stderr)
                self.assertNotIn("--attempt", out.stderr)
                self.assertEqual(self.calls("--bg"), [])
                self.assertEqual(self.worktree_state(), before)
                self.assertEqual(self.status_of(task), "open")
                self.assertFalse(os.path.exists(os.path.join(self.root, ".agentic-team", "briefs", "task-1-1.md")))
                if case == "plain folder":
                    with open(os.path.join(self.wt_path("task-1"), "keep.txt")) as fh:
                        self.assertEqual(fh.read(), "mine\n")
                self.clear_clash()
        self.ok("launch", str(task))
        self.assertTrue(os.path.isdir(self.wt_path("task-1")))

    def test_23_a_sandbox_error_gets_the_sandbox_hint(self):
        task = self.add_task()
        for message in ("mkdir: Operation not permitted", "EPERM: open ~/.claude/x", "Read-only file system"):
            with self.subTest(message):
                out = self.run_cmd("launch", str(task), env=dict(self.env, FAKE_CLAUDE_BG_ERROR=message))
                self.assertEqual(out.returncode, 1)
                self.assertIn(message, out.stderr)
                self.assertIn("claude --bg writes session data under ~/.claude", out.stderr)
                self.assertIn("outside the Bash sandbox", out.stderr)
                self.assertIn("operator's agreement", out.stderr)
        plain = self.run_cmd("launch", str(task), env=dict(self.env, FAKE_CLAUDE_BG_ERROR="quota exceeded"))
        self.assertNotIn("~/.claude", plain.stderr)

    def test_23_a_live_session_repair_creates_no_worktree(self):
        task = self.add_task()
        self.agents(self.row("task-1"))
        self.assertEqual(self.one(self.events("launch", str(task)), "repaired")["task"], task)
        self.assertEqual(self.worktree_state()[1:], ("", []))

    def retry_ready(self, status="ISSUES"):
        """A task whose attempt 1 ran in task-1, committed once, and filed `status`. Returns (task, wt, head)."""
        task = self.add_task()
        self.ok("launch", str(task))
        wt = self.wt_path("task-1")
        head = self.wt_commit(wt)
        self.agents(self.finished("task-1"))
        self.add_result(task, status, f"Task: 1\nStatus: {status}\nBranch: worktree-task-1\nHead: {head}\n")
        return task, wt, head

    def test_23_a_worktree_on_another_branch_or_a_plain_folder_is_refused(self):
        task, wt, head = self.retry_ready()
        self.git("switch", "-q", "-c", "elsewhere", cwd=wt)
        out = self.run_cmd("launch", str(task))
        self.assertEqual(out.returncode, 2)
        self.assertIn(".claude/worktrees/task-1 is on elsewhere, not worktree-task-1; "
                      "run git -C .claude/worktrees/task-1 switch worktree-task-1", out.stderr)
        self.git("checkout", "-q", "--detach", cwd=wt)
        out = self.run_cmd("launch", str(task))
        self.assertIn("is on a detached HEAD at", out.stderr)
        self.assertIn("worktree-task-1 (this keeps the commits)", out.stderr)
        self.assertEqual(len(self.calls("--bg")), 1)
        self.git("worktree", "remove", "-f", wt)
        os.makedirs(wt)
        out = self.run_cmd("launch", str(task))
        self.assertEqual(out.returncode, 2)
        self.assertIn("folder .claude/worktrees/task-1 is a plain folder, not a git worktree; "
                      "move or delete it yourself", out.stderr)
        self.assertEqual(len(self.calls("--bg")), 1)
        self.assertEqual(os.listdir(wt), [])

    def test_23_a_failed_start_of_a_retry_removes_nothing(self):
        task, wt, head = self.retry_ready()
        with open(os.path.join(wt, "left.txt"), "w") as fh:
            fh.write("half\n")
        before = self.worktree_state()
        out = self.run_cmd("launch", str(task), env=dict(self.env, FAKE_CLAUDE_BG_ERROR="unexpected failure"))
        self.assertEqual(out.returncode, 1)
        self.assertIn("unexpected failure", out.stderr)
        self.assertNotIn("kept .claude", out.stderr)
        self.assertEqual(self.worktree_state(), before)
        self.assertTrue(os.path.isdir(wt))
        self.assertEqual(self.git("status", "--porcelain", cwd=wt), "")  # the WIP commit stays
        self.assertEqual(self.meta(task)["attempt"], 1)
        self.assertEqual(len(self.meta(task)["sessions"]), 1)
        self.git("worktree", "remove", "-f", wt)
        self.age_launching(task, 120)
        out = self.run_cmd("launch", str(task), env=dict(self.env, FAKE_CLAUDE_BG_ERROR="unexpected failure"))
        self.assertEqual(out.returncode, 1)
        self.assertTrue(os.path.isdir(wt))  # reattached from the branch, then kept

    def test_23_a_session_that_started_keeps_its_worktree(self):
        task = self.add_task()
        base = self.git("rev-parse", "HEAD")
        cases = {
            "uncommitted changes": (dict(FAKE_CLAUDE_DIRTY="1"), (), "it has uncommitted changes"),
            "a moved branch": (dict(FAKE_CLAUDE_COMMIT="1"), (), f"branch worktree-task-1 is no longer at {base[:7]}"),
            "a session row": ({}, (self.finished("task-1"),), "a session row uses it"),
        }
        for case, (extra_env, rows, why) in cases.items():
            with self.subTest(case):
                self.agents(*rows)
                env = dict(self.env, FAKE_CLAUDE_BG_ERROR="exited after it detached", **extra_env)
                if "launching" in self.meta(task):
                    self.age_launching(task, 120)
                out = self.run_cmd("launch", str(task), env=env)
                self.assertEqual(out.returncode, 1)
                self.assertIn("exited after it detached", out.stderr)
                self.assertIn(f"kept .claude/worktrees/task-1: {why}", out.stderr)
                self.assertTrue(os.path.isdir(self.wt_path("task-1")))
                self.assertTrue(self.git("branch", "--list", "worktree-task-1"))
                self.assertEqual(self.status_of(task), "open")
                shutil.rmtree(self.wt_path("task-1"))
                self.git("worktree", "prune")
                self.git("branch", "-D", "worktree-task-1")

    def test_23_a_worktree_that_claude_did_not_reuse_is_a_warning_not_a_failure(self):
        earlier = self.git("rev-parse", "HEAD")
        base = self.commit_file("later.txt", "x\n")
        warning = f"the session's worktree is not at {base[:7]}; claude may no longer reuse a prepared worktree"
        self.assertNotIn("no longer reuse", self.one(self.events("launch", str(self.add_task())), "launched")["detail"])
        for case, move in (("another commit", earlier), ("detached at the base", base)):
            with self.subTest(case):
                other = self.add_task()
                events = self.events("launch", str(other), env=dict(self.env, FAKE_CLAUDE_MOVE=move))
                self.assertIn(warning, self.one(events, "launched")["detail"])
                self.assertEqual(self.meta(other)["session"], f"task-{other}-1")
                self.assertEqual(self.status_of(other), "in_progress")

    # --- verify

    def test_24_verify_refusals(self):
        task = self.running_task()
        out = self.run_cmd("verify", str(task))
        self.assertEqual(out.returncode, 2)
        self.assertIn("no worker result for attempt 1", out.stderr)
        self.add_result(task, "ISSUES", "Task: 1\n")
        out = self.run_cmd("verify", str(task))
        self.assertEqual(out.returncode, 2)
        self.assertIn("reported ISSUES, not PASS", out.stderr)
        self.add_result(task, "PASS", "Task: 1\nStatus: PASS\nFiles: sums.txt\n")
        out = self.run_cmd("verify", str(task))
        self.assertEqual(out.returncode, 2)
        self.assertIn("has no Head: line; pass --ref", out.stderr)
        accepted = self.run_cmd("verify", str(task), "--ref", "sums.txt abc", "--dry-run")
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        self.assertIn("Output under review: sums.txt abc", accepted.stdout)
        idle = self.add_task()
        self.assertEqual(self.run_cmd("verify", str(idle)).returncode, 2)

    def verify_ready(self):
        task = self.running_task()
        wt, head = self.pass_report(task)
        return task, wt, head

    def test_27_verify_cleans_up_after_a_failed_start(self):
        task, wt, head = self.verify_ready()
        before = self.worktree_state()
        out = self.run_cmd("verify", str(task), env=dict(self.env, FAKE_CLAUDE_UNTRUSTED="1"))
        self.assertEqual(out.returncode, 1)
        self.assertIn("accept the trust prompt", out.stderr)
        self.assertEqual(self.worktree_state(), before)
        self.age_launching(task, 120)  # no worktree was created here, so the mark stays for a minute
        out = self.run_cmd("verify", str(task), "--ref", "f" * 40)
        self.assertEqual(out.returncode, 1)
        self.assertIn("git worktree add failed", out.stderr)
        self.assertEqual(self.worktree_state(), before)

    def test_27_a_verifier_that_claude_moved_gets_a_warning_but_a_detached_head_at_the_ref_does_not(self):
        task, wt, head = self.verify_ready()
        other = self.commit_file("later.txt", "x\n")
        events = self.events("verify", str(task), env=dict(self.env, FAKE_CLAUDE_MOVE=other))
        self.assertIn(f"the session's worktree is not at {head[:7]}; claude may no longer reuse a prepared worktree",
                      self.one(events, "verifying")["detail"])
        self.agents(self.finished("verify-1-1"))
        events = self.events("verify", str(task), "--again", env=dict(self.env, FAKE_CLAUDE_MOVE=head))
        self.assertNotIn("no longer reuse", self.one(events, "verifying")["detail"])

    # --- record

    def test_28_record_settles_a_milestone_and_warns_of_a_task_that_feeds_nothing(self):
        manual = {**self.env, "TASKGRAPH_SETTLE": "manual"}
        dep = self.tg("add", "Dep")["id"]
        orphan = self.tg("add", "Stray task")["id"]
        goal = self.tg("add", "Goal", "--type", "milestone", "--depends", str(dep))["id"]
        self.tg("done", str(dep), env=manual)
        self.assertNotEqual(self.tg("show", str(goal))["status"], "done")
        events = self.events("record")
        done = self.one(events, "milestone-done")
        self.assertEqual(done["task"], goal)
        self.assertIn('milestone "Goal"', done["detail"])
        warn = [e for e in self.named(events, "warn") if e["task"] == goal]
        self.assertEqual([e["detail"] for e in warn], [f"#{goal} closed while open tasks feed no milestone: #{orphan}"])
        self.assertEqual(self.tg("show", str(goal))["status"], "done")
        self.assertEqual(self.named(self.events("record"), "milestone-done"), [])
        self.tg("add", "Late dep", "--blocks", str(goal), env=manual)
        self.assertEqual([e["task"] for e in self.named(self.events("record"), "milestone-reopened")], [goal])

    def test_28_record_reports_only_its_own_projects_settled_milestones(self):
        manual = {**self.env, "TASKGRAPH_SETTLE": "manual"}

        def other(*args):
            out = subprocess.run([sys.executable, TG, "--project", "other", "--json", *args], capture_output=True, text=True, env=manual)
            self.assertEqual(out.returncode, 0, out.stderr)
            return json.loads(out.stdout)

        dep = other("add", "Other dep")["id"]
        other("add", "Other goal", "--type", "milestone", "--depends", str(dep))
        other("done", str(dep))
        self.assertEqual(self.named(self.events("record"), "milestone-done"), [])
        self.assertEqual(self.tg("settle"), [])  # record's tg settle already settled the other project

    def unlabelled_failure(self, attempt=1, labelled=False):
        task = self.running_task(attempt=attempt)
        self.pass_report(task, attempt=attempt)
        issue = "blocking: a check fails" if labelled else "a check fails"
        self.add_result(task, "ISSUES", f"Status: ISSUES\nVerdict: verify-failed\nIssues:\n- {issue}\n",
                        kind="verify", attempt=attempt, by=f"verify-{task}-{attempt}")
        return task

    def test_31_unclosed_next_step_by_verdict(self):
        wanted = {"verify-blocked": "retry the check", "verify-failed": "fix round: run.py launch",
                  "check-only": "run.py verify", "test-verified": "run run.py close",
                  "artifact-verified": "run run.py close"}
        for verdict, text in wanted.items():
            task = self.running_task(verdict=verdict)
            self.add_result(task, "PASS", "Task: 1\n")
        found = {e["task"]: e for e in self.named(self.events("record"), "unclosed")}
        self.assertEqual(len(found), 5)
        for index, (verdict, text) in enumerate(wanted.items(), start=1):
            self.assertIn(f"verdict {verdict}", found[index]["detail"])
            self.assertIn(text, found[index]["next"])
        self.assertIn("--again", found[3]["next"])

    def test_36_an_older_stopped_row_with_no_head_after_a_verdict_lets_launch_go_on(self):
        task = self.running_task()
        wt = self.worktree("task-1")
        base = self.git("rev-parse", "HEAD", cwd=wt)
        self.add_result(task, "PASS", f"Task: {task}\nStatus: PASS\nHead: {base}\n")
        self.add_result(task, "ISSUES", "Status: ISSUES\nVerdict: verify-failed\nIssues:\n- blocking: x\n", kind="verify",
                        by="verify-1-1")
        self.tg("edit", str(task), "--meta", "verdict=verify-failed", f"verdict_ref={base}")
        self.add_result(task, "STOPPED", f"Session: s\nWorktree: {wt}\nBranch: worktree-task-1\nStopped: now\nReason: close\n"
                        "Files: None\n", by="manager")  # as 0.22.3's close wrote it after a failed verdict: no Head line
        self.agents()
        self.ok("launch", str(task), "--attempt", "2")
        self.assertIn(f"Head: {base}", [r for r in self.results(task) if r["status"] == "STOPPED"][-1]["body"])
        self.assertEqual(self.meta(task)["attempt"], 2)

    def test_36_a_pause_after_a_verdict_files_its_head(self):
        task = self.running_task()
        wt = self.worktree("task-1")
        base = self.git("rev-parse", "HEAD", cwd=wt)
        self.add_result(task, "PASS", f"Task: {task}\nStatus: PASS\nHead: {base}\n")
        self.add_result(task, "ISSUES", "Verdict: verify-failed\n", kind="verify", by="verify-1-1")
        self.tg("edit", str(task), "--meta", "verdict=verify-failed", f"verdict_ref={base}")
        self.add_result(task, "STOPPED", f"Session: s\nWorktree: {wt}\nBranch: b\nStopped: now\nFiles: None\n",
                        by="manager")
        self.agents()
        events = self.events("record")
        self.assertEqual(len(self.named(events, "stopped")), 1)
        self.assertEqual(self.named(events, "unclosed"), [])
        self.assertIn(f"Head: {base}", self.results(task)[-1]["body"])
        self.assertEqual(len(self.named(self.events("record"), "unclosed")), 1)
        self.assertEqual(self.run_cmd("launch", str(task), "--dry-run").returncode, 0)

    def test_20_launch_stops_an_idle_verifier_after_its_verdict(self):
        task = self.running_task()
        wt = self.worktree("task-1")
        base = self.git("rev-parse", "HEAD", cwd=wt)
        self.add_result(task, "PASS", f"Task: {task}\nStatus: PASS\nHead: {base}\n")
        self.add_result(task, "ISSUES", "Verdict: verify-failed\n", kind="verify", by="verify-1-1")
        self.agents(self.row("verify-1-1", status="idle", state="blocked"))
        events = self.events("launch", str(task), env=dict(self.env, FAKE_CLAUDE_STOP_STOPS_ROW="1"))
        self.assertEqual(self.one(events, "stopped-idle")["session"], "sess-verify-1-1")

    def stopped_row(self, name, sid="e6ebab39"):
        # What the real CLI lists in --all after `claude stop`: no status, state "stopped",
        # and a working directory that is not the worktree.
        return {"id": sid, "cwd": os.path.join(self.dir, "elsewhere"), "kind": "background",
                "startedAt": 1761000000000, "sessionId": "0d7c-stopped", "name": name, "state": "stopped"}

    def test_105_an_old_ghost_verifier_counts_as_ended(self):
        old = int((time.time() - 31 * 60) * 1000)
        self.verifying_task(self.row("verify-1-1", status=None, state="working", startedAt=old))
        events = self.events("record")
        self.assertEqual(self.named(events, "verifying"), [])
        self.one(events, "no-verdict")

    def test_106_an_unstopped_ghost_stays_unknown(self):
        task = self.running_task()
        self.worktree("task-1")
        new = int(time.time() * 1000)
        self.agents(self.row("task-1", status=None, state="working", startedAt=new))
        self.assertFalse(os.path.isfile(os.path.join(self.root, ".agentic-team", "stopped-sessions")))
        events = self.events("record")
        self.assertEqual(self.one(events, "unknown")["task"], task)
        refused = self.run_cmd("launch", str(task), "--dry-run")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("has a live session", refused.stderr)

    def test_106_stop_session_notes_only_a_successful_stop(self):
        task = self.running_task()
        wt = self.worktree("task-1")
        with open(os.path.join(wt, "wip.txt"), "w") as fh:
            fh.write("half\n")
        self.agents(self.row("task-1"))
        out = self.run_cmd("stop", str(task), env=dict(self.env, FAKE_CLAUDE_STOP_FAIL="1"))
        self.assertNotEqual(out.returncode, 0)
        path = os.path.join(self.root, ".agentic-team", "stopped-sessions")
        noted = ""
        if os.path.isfile(path):
            with open(path) as fh:
                noted = fh.read()
        self.assertNotIn("sess-task-1-1", noted)

    def test_36_stopped_session_is_not_live_and_not_counted(self):
        self.write_config(sessions="max_parallel = 1\n")
        task = self.add_task()
        running = self.running_task(attempt=1, sessions=[{**self.entry(2), "id": "e6ebab39"}])
        self.add_result(running, "STOPPED", "Session: e6ebab39\nWorktree: x/task-2-1\nFiles: None\n", by="manager")
        self.agents(self.stopped_row("task-2-1-smoke"), self.stopped_row("task-9-1-smoke", sid="f00d"))
        self.assertEqual(self.one(self.events("record"), "slots")["detail"], "0/1 live")
        self.assertEqual(self.run_cmd("launch", str(task), "--dry-run").returncode, 0)

    def test_36_foreign_live_rows_are_ignored(self):
        self.write_config(sessions="max_parallel = 1\n")
        task = self.add_task()
        running = self.running_task(attempt=1)
        foreign_cwd = os.path.join(self.dir, "other-repo", ".claude", "worktrees", f"task-{running}-1")
        foreign = {"id": "foreign-1", "name": f"task-{running}-1", "cwd": foreign_cwd, "status": "busy", "state": "working"}
        stuck = dict(foreign, id="foreign-2", name=f"task-{task}-1", status="waiting", state="blocked",
                     waitingFor="permission")
        self.agents(foreign, stuck)
        events = self.events("record")
        self.assertEqual(self.one(events, "slots")["detail"], "0/1 live")
        self.assertEqual(self.named(events, "running"), [])
        self.assertEqual(self.one(events, "died")["task"], running)
        self.assertEqual(self.calls("stop"), [])
        self.assertEqual(self.run_cmd("launch", str(task), "--dry-run").returncode, 0)
        verify = self.running_task(attempt=1)
        self.add_result(verify, "PASS", f"Task: {verify}\nStatus: PASS\nHead: {SHA_A}\n")
        self.agents(dict(foreign, name=f"verify-{verify}-1", cwd=foreign_cwd.replace("task-", "verify-")))
        self.assertEqual(self.run_cmd("verify", str(verify), "--dry-run").returncode, 0)

    def test_38_gated_by_an_open_decision(self):
        task = self.running_task()
        self.add_result(task, "BLOCKED", "Task: 1\nStatus: BLOCKED\nIssues: which API?\n")
        gate = self.tg("add", "Which API?", "--type", "decision", "--meta", "decider=operator", "--blocks", str(task))["id"]
        events = self.events("record")
        gated = self.one(events, "gated")
        self.assertIn(f'waits for decision #{gate} "Which API?"', gated["detail"])
        self.assertEqual(self.named(events, "arrived"), [])

    def test_39_merged_branch_is_recorded_and_unmerged_is_listed(self):
        task = self.add_task(attempt=1)
        wt = self.worktree("task-1")
        head = self.wt_commit(wt)
        later = self.add_task("Use base", depends=(task,))
        self.tg("edit", str(task), "--meta", f"verdict_ref={head}", "verdict=test-verified")
        self.tg("done", str(task))
        unmerged = self.one(self.events("record"), "unmerged")
        self.assertIn("worktree-task-1", unmerged["detail"])
        self.assertIn(f"blocks #{later}", unmerged["detail"])
        self.assertNotIn("merged_at", self.meta(task))
        self.git("merge", "--no-ff", "-q", "-m", "merge", "worktree-task-1")
        merged = self.one(self.events("record"), "merged")
        self.assertIn("recorded merged_by=operator", merged["detail"])
        meta = self.meta(task)
        self.assertEqual(meta["merged_by"], "operator")
        self.assertRegex(meta["merged_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

    def test_41_decisions_and_ready_lists(self):
        base = self.add_task("Base", attempt=1, verdict_ref=SHA_A)
        self.tg("done", str(base))
        behind = self.add_task("Behind", depends=(base,))
        free = self.add_task("Free")
        held = self.add_task("Held")
        gate = self.tg("add", "Pick a name", "--type", "decision", "--meta", "decider=operator",
                       "--due", "2026-11-01", "--blocks", str(held))["id"]
        undated = self.tg("add", "Pick a colour", "--type", "decision")["id"]
        events = self.events("record")
        decisions = {e["task"]: e["detail"] for e in self.named(events, "decision")}
        self.assertEqual(decisions[gate], '"Pick a name" decider operator by 2026-11-01 blocks #' + str(held))
        self.assertEqual(decisions[undated], '"Pick a colour" decider none by no date blocks none')
        self.assertEqual(self.one(events, "ready")["detail"], f"#{free}")
        self.assertEqual(self.one(events, "waits")["task"], behind)
        self.assertIn(f"dependency #{base} not merged", self.one(events, "waits")["detail"])
        text = self.ok("record").stdout
        self.assertIn(f"decision #{gate}: ", text)
        self.assertIn(f"ready: #{free}", text)

    def test_41_ready_tasks_are_listed_in_tg_ready_order(self):
        first, second, third, fourth = (self.add_task(f"Job {i}") for i in range(4))
        self.assertEqual(self.one(self.events("record"), "ready")["detail"], f"#{first} #{second} #{third} #{fourth}")
        self.tg("edit", str(third), "--priority", "P1")
        self.tg("edit", str(fourth), "--priority", "P0")
        self.assertEqual(self.one(self.events("record"), "ready")["detail"], f"#{fourth} #{third} #{first} #{second}")
        self.assertIn(f"ready: #{fourth} #{third} #{first} #{second}", self.ok("record").stdout)

    def test_43_abandoned_tasks_are_skipped(self):
        task = self.running_task(attempt=3, abandoned="died")
        done = self.add_task(attempt=1, verdict_ref=SHA_A, merged_at="x", abandoned="died")
        self.tg("done", str(done))
        self.agents(self.finished("task-1", 3), self.finished("task-2"))
        events = self.events("record")
        self.assertEqual([e for e in events if e["task"] in (task, done)], [])
        self.assertEqual(self.calls("rm"), [])
        self.assertEqual(self.calls("stop"), [])

    # --- close

    def test_45_manager_verdict_is_filed(self):
        task = self.running_task()
        self.pass_report(task)
        out = self.run_cmd("close", str(task))
        self.assertEqual(out.returncode, 2)
        self.assertIn("has no verifier verdict", out.stderr)
        self.ok("close", str(task), "--verdict", "test-verified", "--ran", "pytest ok")
        filed = [r for r in self.results(task) if r["kind"] == "verify"][-1]
        self.assertEqual((filed["status"], filed["author"]), ("PASS", "manager"))
        self.assertIn("Verdict: test-verified", filed["body"])
        self.assertIn("Ran: pytest ok", filed["body"])
        self.assert_awaiting(task)

    def test_45_failed_and_blocked_verdicts_map_to_statuses(self):
        task = self.running_task()
        self.pass_report(task)
        self.ok("close", str(task), "--verdict", "verify-failed")
        self.ok("close", str(task), "--verdict", "verify-blocked", "--ran", "no network")
        filed = [r for r in self.results(task) if r["kind"] == "verify"]
        self.assertEqual([r["status"] for r in filed], ["ISSUES", "BLOCKED"])
        self.assertIn("Ran: not stated", filed[0]["body"])

    def test_47_output_must_not_change_after_the_verdict(self):
        task = self.running_task()
        wt, head = self.pass_report(task)
        self.wt_commit(wt, "more.txt")
        out = self.run_cmd("close", str(task), "--verdict", "test-verified")
        self.assertEqual(out.returncode, 2)
        self.assertIn("the change differs (different diff)", out.stderr)
        self.assertEqual(self.status_of(task), "in_progress")
        self.assertNotIn("verdict", self.meta(task))
        self.assertEqual([r for r in self.results(task) if r["kind"] == "verify"], [])

    def test_47_missing_branch_and_checksum_output(self):
        task = self.running_task()
        self.add_result(task, "PASS", f"Task: 1\nStatus: PASS\nBranch: worktree-gone\nHead: {SHA_A}\n")
        out = self.run_cmd("close", str(task), "--verdict", "test-verified")
        self.assertEqual(out.returncode, 2)
        self.assertIn("branch worktree-gone not found", out.stderr)
        self.ok("close", str(task), "--verdict", "artifact-verified", "--ref", "abc123  out.txt")
        self.assertEqual(self.meta(task)["verdict_ref"], "abc123  out.txt")
        self.assertEqual(self.status_of(task), "done")
        self.assertEqual(self.calls("--bg"), [])

    def test_90_an_unknown_verify_kind_is_refused_everywhere(self):
        for bad in ("Code", "doc", "design_doc"):
            with self.subTest(bad):
                self.fresh()
                message = f'#1 verify_kind must be "code", "schema" or "design-doc", not {bad}'
                task = self.add_task(verify_kind=bad)
                out = self.run_cmd("launch", str(task))
                self.assertEqual(out.returncode, 2)
                self.assertIn(message, out.stderr)
                self.fresh()
                task = self.running_task(verify_kind=bad)
                self.pass_report(task)
                before = self.worktree_state()
                out = self.run_cmd("verify", str(task))
                self.assertEqual(out.returncode, 2)
                self.assertIn(message, out.stderr)
                self.assertEqual(self.worktree_state(), before)
                out = self.run_cmd("close", str(task), "--verdict", "test-verified", "--ran", "x")
                self.assertEqual(out.returncode, 2)
                self.assertIn(message, out.stderr)
                self.assertEqual(self.status_of(task), "in_progress")
                self.assertEqual([r for r in self.results(task) if r["kind"] == "verify"], [])
                self.fresh()
                task = self.add_task(verify_kind=bad)
                tip = self.wt_commit(self.worktree(f"task-{task}"))
                out = self.run_cmd("adopt", str(task), "--branch", f"worktree-task-{task}", "--head", tip)
                self.assertEqual(out.returncode, 2)
                self.assertIn(message, out.stderr)

    def transcript_for(self, wt, name, tokens=11, folder=None):
        folder = os.path.join(self.home, ".claude", "projects", re.sub(r"[^A-Za-z0-9]", "-", folder or wt))
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, name), "w") as fh:
            fh.write(transcript(tokens))

    def test_49_missing_foreign_and_ambiguous_transcripts(self):
        for case in ("missing", "foreign", "ambiguous"):
            with self.subTest(case):
                task = self.running_task(attempt=1)
                wt, _ = self.pass_report(task, attempt=1, wt=self.worktree(f"task-{task}"))
                self.agents(self.finished(f"task-{task}", sessionId="abc123"))
                if case == "foreign":
                    self.transcript_for(wt, "abc123.jsonl", folder="/work/other-project")
                if case == "ambiguous":
                    self.transcript_for(wt, "abc123-a.jsonl")
                    self.transcript_for(wt, "abc123-b.jsonl")
                events = self.events("close", str(task), "--verdict", "test-verified")
                self.assertIn("none recorded", self.one(events, "tokens")["detail"])
                self.assertNotIn("tokens", self.meta(task))

    def close_tokens(self, session_row, transcripts, sessions=None):
        """Close a fresh task whose session row is `session_row(name)`; transcripts is [(name, kwargs)] for transcript_for."""
        task = self.running_task(attempt=1, sessions=sessions)
        wt, _ = self.pass_report(task, attempt=1, wt=self.worktree(f"task-{task}"))
        self.agents(session_row(f"task-{task}"))
        for name, kwargs in transcripts:
            self.transcript_for(wt, name, **kwargs)
        events = self.events("close", str(task), "--verdict", "test-verified")
        folder = os.path.join(self.home, ".claude", "projects", re.sub(r"[^A-Za-z0-9]", "-", wt))
        return self.one(events, "tokens")["detail"], self.meta(task).get("tokens"), folder

    def test_49_a_missing_token_count_names_the_reason(self):
        row = lambda wt: {**self.finished(wt), "id": ""}  # noqa: E731
        detail, tokens, _ = self.close_tokens(row, [], sessions=[])  # nothing recorded, and the row has no id
        self.assertEqual((detail, tokens), ("no session id recorded; none recorded", None))
        detail, tokens, folder = self.close_tokens(lambda wt: self.finished(wt, sessionId="abc123"), [])
        self.assertEqual((detail, tokens), (f"transcript folder {folder} not found; none recorded", None))
        detail, tokens, folder = self.close_tokens(lambda wt: self.finished(wt, sessionId="abc123"),
                                                   [("other.jsonl", {})])
        self.assertEqual((detail, tokens), (f"no transcript abc123*.jsonl in {folder}; none recorded", None))

    def test_49_a_full_session_id_is_found_under_another_folder_once(self):
        uuid = "0a1b2c3d-1111-4222-8333-444455556666"
        row = lambda wt: self.finished(wt, sessionId=uuid)  # noqa: E731
        detail, tokens, _ = self.close_tokens(row, [(f"{uuid}.jsonl", {"folder": "/work/elsewhere", "tokens": 6})])
        self.assertEqual(tokens, "6/3")
        self.assertIn("out 6 in 3", detail)
        detail, tokens, _ = self.close_tokens(row, [(f"{uuid}.jsonl", {"folder": "/work/one"}),
                                                    (f"{uuid}.jsonl", {"folder": "/work/two"})])
        self.assertIsNone(tokens)
        self.assertIn(f"session id {uuid} matches several transcripts", detail)
        # A short id is never searched across folders.
        detail, tokens, folder = self.close_tokens(lambda wt: self.finished(wt, sessionId="abc123"),
                                                   [("abc123.jsonl", {"folder": "/work/elsewhere"})])
        self.assertEqual((detail, tokens), (f"transcript folder {folder} not found; none recorded", None))

    def test_50_close_stops_the_session_and_waits_for_the_merge(self):
        task = self.running_task()
        self.pass_report(task)
        self.agents(self.row("task-1"))
        later = self.add_task("Next", depends=(task,))
        events = self.events("close", str(task), "--verdict", "test-verified", "--ran", "make test")
        closed = self.one(events, "closed")
        self.assertEqual(self.named(events, "waits"), [])
        self.assertNotIn(later, [t["id"] for t in self.tg("ready")])
        self.assertIn("test-verified at", closed["detail"])
        self.assertIn("branch worktree-task-1", closed["detail"])
        self.assert_awaiting(task)
        self.assertIn(["stop", "sess-task-1-1"], self.calls("stop"))
        stopped = [r for r in self.results(task) if r["status"] == "STOPPED"]
        self.assertEqual(len(stopped), 1)
        self.assertIn("Session: sess-task-1-1", stopped[0]["body"])
        self.assertIn("Reason: close", stopped[0]["body"])
        self.assertEqual(self.one(events, "ready")["detail"], "none")

    def test_51_conflict_is_aborted(self):
        with open(os.path.join(self.root, "f.txt"), "w") as fh:
            fh.write("one\n")
        self.git("add", "f.txt")
        self.git("commit", "-q", "-m", "add f")
        task = self.running_task()
        wt = self.worktree("task-1")
        head = self.wt_commit(wt, "f.txt", "theirs\n")
        self.pass_report(task, wt=wt, head=head)
        with open(os.path.join(self.root, "f.txt"), "w") as fh:
            fh.write("ours\n")
        self.git("commit", "-q", "-am", "ours")
        later = self.add_task("Next", depends=(task,))
        self.orders("MERGE: verified branches into main\n")
        out = self.ok("close", str(task), "--verdict", "test-verified", pre=["--json"])
        events = json.loads(out.stdout)
        conflict = self.one(events, "conflict")
        self.assertIn("merge aborted", conflict["detail"])
        self.assertIn("--type decision", conflict["next"])
        self.assertIn(f"--blocks {later}", conflict["next"])
        self.assertFalse(os.path.exists(os.path.join(self.root, ".git", "MERGE_HEAD")))
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertNotIn("merged_at", self.meta(task))

    # --- merged and cleanup

    def closed_task(self, merged=False):
        task = self.add_task(attempt=1, verdict_ref=SHA_A, verdict="test-verified", sessions="[]")
        if merged:
            self.tg("edit", str(task), "--meta", 'merged_at="2026-10-26 10:00 UTC"', "merged_by=operator")
        self.tg("done", str(task))
        return task

    def test_53_discard_unpushed_only_for_commits_in_head(self):
        task = self.closed_task()
        head = self.git("rev-parse", "HEAD")
        self.agents(self.finished("task-1"))
        with open(self.rm_file, "w") as fh:
            json.dump({"sess-task-1-1": {"exit": 1, "stderr": f"unpushed commits; pass --discard-unpushed {head[:12]}@wt-1"}}, fh)
        events = self.events("merged", str(task))
        self.assertIn("discarded", self.one(events, "removed")["detail"])
        self.assertEqual(self.calls("rm")[-1], ["rm", "sess-task-1-1", "--discard-unpushed", f"{head[:12]}@wt-1"])
        self.assertTrue(all("--force-remove-worktree" not in c for c in self.calls()))

    def test_53_other_failure_and_directory_without_a_session(self):
        task = self.closed_task()
        wt = self.worktree("task-1")
        self.agents(self.finished("verify-1-1"))
        with open(self.rm_file, "w") as fh:
            json.dump({"sess-verify-1-1": {"exit": 1, "stderr": "detached at an unmerged commit\nmore"}}, fh)
        events = self.events("merged", str(task))
        self.assertEqual([e["detail"] for e in self.named(events, "kept")],
                         ["verify-1-1: claude rm said: detached at an unmerged commit"])
        self.assertEqual([e["detail"] for e in self.named(events, "removed")],
                         [f"worktree task-1 (merged at {self.git('rev-parse', '--short=7', 'HEAD')})"])  # clean and merged: git removes it
        self.assertFalse(os.path.exists(wt))

    def test_53_abandoned_task_is_never_cleaned_up(self):
        task = self.closed_task(merged=True)
        self.tg("edit", str(task), "--meta", "abandoned=died")
        self.agents(self.finished("task-1"))
        self.events("merged", str(task))
        self.assertEqual(self.calls("rm"), [])

    # --- stop and abandon

    def test_55_abandon(self):
        task = self.running_task(attempt=3, sessions=[self.entry(1, 1), self.entry(1, 3)])
        self.worktree("task-1")
        self.agents(self.row("task-1", 3), self.finished("task-1"))
        events = self.events("abandon", str(task), "died", "--why", "tested")
        self.assertEqual(self.meta(task)["abandoned"], "died")
        self.assertIn(["stop", "sess-task-1-3"], self.calls("stop"))
        detail = self.one(events, "abandoned")["detail"]
        self.assertIn("worktrees kept: task-1;", detail)
        filed = [r for r in self.results(task) if r["status"] == "ABANDONED"]
        self.assertEqual(len(filed), 1)
        self.assertIn("Session: sess-task-1-3", filed[0]["body"])
        self.assertIn("Worktree:", filed[0]["body"])
        self.assertEqual(self.meta(task)["abandoned_why"], "tested")
        self.assertIn("Abandoned: died\nWhy: tested", filed[0]["body"])
        self.assertIn("(died: tested)", detail)
        out = self.run_cmd("abandon", str(task), "gave-up", "--why", "tested")
        self.assertEqual(out.returncode, 2)
        self.assertIn("invalid choice", out.stderr)
        out = self.run_cmd("abandon", str(task), "unknown", "--why", "tested")  # no longer a reason code
        self.assertEqual(out.returncode, 2)
        self.assertIn("invalid choice", out.stderr)
        out = self.run_cmd("abandon", str(task), "died")
        self.assertEqual(out.returncode, 2)
        self.assertIn("abandon needs --why", out.stderr)
        idle = self.add_task()
        self.assertEqual(self.run_cmd("abandon", str(idle), "died", "--why", "tested").returncode, 2)

    # --- review fixes

    def test_57_close_survives_a_failing_stop_and_can_be_resumed(self):
        task = self.running_task()
        self.pass_report(task)
        self.agents(self.row("task-1"))
        self.orders("MERGE: verified branches into main\n")
        with open(os.path.join(self.root, "dirty.txt"), "w") as fh:
            fh.write("x\n")
        env = dict(self.env, FAKE_CLAUDE_STOP_FAIL="1")
        events = self.events("close", str(task), "--verdict", "test-verified", env=env)
        self.assertIn("still live; claude stop said: boom", self.one(events, "kept")["detail"])
        self.assert_awaiting(task)
        self.assertIn("main checkout is not clean", self.one(events, "ready-to-merge")["detail"])
        self.assertEqual([r for r in self.results(task) if r["status"] == "STOPPED"], [])
        os.remove(os.path.join(self.root, "dirty.txt"))
        again = self.events("close", str(task))
        self.assertEqual(self.one(again, "resumed")["task"], task)
        self.assertEqual(self.one(again, "merged")["task"], task)
        self.assertEqual(self.merges(), "Merge worktree-task-1 (task #1)")
        self.assertEqual(self.meta(task)["merged_by"], "manager")
        self.assertEqual((self.status_of(task), self.meta(task)["phase"]), ("done", "merged"))
        self.assertIn(["stop", "sess-task-1-1"], self.calls("stop"))
        self.assertEqual(self.run_cmd("close", str(task)).returncode, 2)

    def test_58_a_done_decisions_notes_reach_the_next_brief(self):
        task = self.running_task()
        self.add_result(task, "BLOCKED", "Task: 1\nStatus: BLOCKED\nIssues: which API?\n")
        gate = self.tg("add", "Which API?", "--type", "decision", "--meta", "decider=operator",
                       "--notes", "Options: REST or RPC.", "--blocks", str(task))["id"]
        self.tg("edit", str(gate), "--notes", "Options: REST or RPC. Answer: use the REST API.")
        self.tg("done", str(gate))
        self.worktree("task-1")
        arrived = self.one(self.events("record"), "arrived")
        self.assertEqual(arrived["next"], f"decision #{gate} answered; run.py launch {task}")
        context = self.section(self.brief(task), "CONTEXT")
        self.assertIn(f"### Decision #{gate}: Which API? (done)", context)
        self.assertIn("Answer: use the REST API.", context)
        self.assertNotIn("No report on file.", context)

    def test_59_launch_repairs_an_open_task_with_a_live_session(self):
        task = self.add_task()
        self.agents(self.row("task-1", name="task-1-1-smoke"))
        events = self.events("launch", str(task))
        repaired = self.one(events, "repaired")
        self.assertEqual((repaired["task"], repaired["attempt"], repaired["session"]), (1, 1, "sess-task-1-1"))
        self.assertEqual(self.calls("--bg"), [])
        self.assertEqual(self.status_of(task), "in_progress")
        meta = self.meta(task)
        self.assertEqual((meta["attempt"], meta["session"]), (1, "task-1-1-smoke"))
        self.assertIn("started_at", meta)
        self.assertEqual(meta["sessions"], [{"id": "sess-task-1-1", "kind": "task", "attempt": 1, "name": "task-1-1-smoke",
                                             "worktree": "task-1", "plugin": PLUGIN_VERSION}])
        again = self.run_cmd("launch", str(task))
        self.assertEqual(again.returncode, 2)
        self.assertIn("has a live session", again.stderr)

    # --- status


    def test_56_earlier_died_result_with_live_attempt_is_in_flight(self):
        task = self.running_task(attempt=2, session="task-1-2", model="sonnet", started_at='"2026-10-26 09:00 UTC"')
        self.add_result(task, "DIED", "no session", attempt=1, by="manager")
        sections = self.status_sections()
        self.assertEqual(sections["In flight"].splitlines()[0], "In flight (1)")
        self.assertIn("#1", sections["In flight"])
        self.assertIn("DIED", sections["In flight"])
        self.assertIn("2026-10-26 09:00 UTC", sections["In flight"])
        self.assertIn("None.", sections["Failed or abandoned"])
        self.assertIn("None.", sections["Waiting for verification or triage"])

    def test_56_abandoned_marker_lists_task_as_abandoned(self):
        task = self.running_task(attempt=3, abandoned="died")
        self.add_result(task, "DIED", "no session", attempt=3, by="manager")
        sections = self.status_sections()
        self.assertIn("#1", sections["Failed or abandoned"])
        self.assertIn("died", sections["Failed or abandoned"])
        self.assertIn("None.", sections["In flight"])

    def test_56_verdict_without_close_is_listed_apart(self):
        task = self.running_task(verdict="verify-blocked")
        self.add_result(task, "PASS", "Task: 1\n")
        sections = self.status_sections()
        self.assertIn("None.", sections["Waiting for verification or triage"])
        self.assertIn("None.", sections["In flight"])
        self.assertEqual(sections["Verdict recorded, not closed"].splitlines()[0], "Verdict recorded, not closed (1)")
        self.assertIn("verify-blocked", sections["Verdict recorded, not closed"])

    def test_56_decisions_ready_done_columns_and_mark(self):
        done = self.add_task("Shipped", attempt=1, tokens='"11/3"', verdict="test-verified",
                             started_at='"2026-10-26 08:00 UTC"')
        self.add_result(done, "PASS", "Task: 1\nStatus: PASS\n")
        self.add_result(done, "PASS", "Verdict: test-verified\n", kind="verify", by="verify-1-1")
        self.tg("done", str(done))
        free = self.add_task("Free work")
        held = self.add_task("Held work")
        self.tg("add", "Pick a name", "--type", "decision", "--meta", "decider=operator", "--due", "2026-11-01",
                "--blocks", str(held))
        self.tg("add", "Open question", "--type", "decision", "--meta", "decider=operator")
        sections = self.status_sections("--mark")
        row = next(line for line in sections["Done since last report"].splitlines() if "Shipped" in line)
        for word in ("11 / 3", "test-verified", "verify-1-1", "2026-10-26 08:00 UTC"):
            self.assertIn(word, row)
        header = sections["Done since last report"].splitlines()[2]
        self.assertIn("Verified by", header)
        self.assertIn("Started", header)
        self.assertNotIn("Ended", header)
        decisions = sections["Open decisions"]
        self.assertEqual(decisions.splitlines()[0], "Open decisions (2)")
        self.assertIn("Pick a name", decisions)
        self.assertIn("2026-11-01", decisions)
        self.assertIn(f"#{held}", decisions)
        ready = sections["Ready"]
        self.assertEqual(ready.splitlines()[0], "Ready (1)")
        self.assertNotIn("Pick a name", ready)
        self.assertTrue(os.path.isfile(os.path.join(self.root, ".agentic-team", "last-report")))
        self.assertNotIn("Open gates", self.ok("status").stdout)

    def test_56_empty_project(self):
        out = self.run_cmd("status")
        self.assertEqual(out.returncode, 2)
        self.assertIn("has no tasks", out.stderr)

    # --- local mode never calls the host

    def test_66_local_mode_never_calls_the_host(self):
        bare = os.path.join(self.dir, "claude-only")
        os.makedirs(bare)
        os.symlink(os.path.join(self.bin, "claude"), os.path.join(bare, "claude"))
        os.symlink(os.path.join(self.bin, "docker"), os.path.join(bare, "docker"))
        os.symlink(shutil.which("git"), os.path.join(bare, "git"))
        os.symlink(sys.executable, os.path.join(bare, "python3"))
        env = dict(self.env, PATH=bare)  # no system folder: a gh or glab that the machine has must not be found
        self.assertIsNone(shutil.which("gh", path=env["PATH"]))
        self.assertIsNone(shutil.which("glab", path=env["PATH"]))
        self.orders("MERGE: verified branches into main\n")
        fresh = self.add_task(verdict="test-verified", verdict_ref="abc1234")
        self.assertEqual(len(self.named(self.events("launch", str(fresh), env=env), "launched")), 1)
        task = self.running_task()
        self.pass_report(task, wt=self.worktree(f"task-{task}"))
        self.agents(self.row(f"task-{task}"))
        events = self.events("close", str(task), "--verdict", "test-verified", "--ran", "make test", env=env)
        self.assertEqual(self.one(events, "merged")["task"], task)
        self.assertEqual(self.merges(), f"Merge worktree-task-{task} (task #{task})")
        closed = self.add_task(attempt=1, verdict_ref=SHA_A, verdict="test-verified")
        self.tg("done", str(closed))
        self.assertEqual(self.one(self.events("merged", str(closed), env=env), "merged")["detail"], "recorded merged_by=operator")
        self.events("record", env=env)
        self.events("status", env=env)
        self.assertEqual((self.host_log("gh"), self.host_log("glab")), ([], []))

    # --- the change id

    def test_69_change_id_survives_a_rebase_and_nothing_else(self):
        import run as runner
        run = self.make_runner()
        lines = "".join(f"line {i}\n" for i in range(1, 11))
        base = self.commit_file("f.txt", lines)
        self.git("checkout", "-q", "-b", "task")
        task = self.commit_file("f.txt", lines.replace("line 6\n", "LINE 6\n"))
        self.git("checkout", "-q", "main")
        target = self.commit_file("f.txt", "new first line\n" + lines.replace("line 2\n", "target 2\n"))
        self.git("checkout", "-q", "task")
        self.git("rebase", "-q", "main")
        rebased = self.git("rev-parse", "HEAD")
        self.assertNotEqual(rebased, task)
        original = runner.change_id(run, base, task)
        self.assertEqual(runner.change_id(run, target, rebased), original)  # context moved, line numbers shifted
        # squash, split and reorder: one diff over the whole range
        self.git("checkout", "-q", "-b", "split", base)
        self.commit_file("f.txt", lines.replace("line 6\n", "LINE 6\n"), message="part one")
        self.commit_file("g.txt", "extra\n", message="part two")
        self.git("reset", "--soft", base)
        self.git("commit", "-q", "-m", "squashed")
        squashed = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "-b", "twin", base)
        self.commit_file("f.txt", lines.replace("line 6\n", "LINE 6\n"), message="a")
        self.commit_file("g.txt", "extra\n", message="b")
        self.assertEqual(runner.change_id(run, base, squashed), runner.change_id(run, base, self.git("rev-parse", "HEAD")))
        self.assertNotEqual(runner.change_id(run, base, squashed), original)
        # whitespace edit of a changed line, an appended commit, and a changed + line differ
        self.git("checkout", "-q", "-b", "space", base)
        spaced = self.commit_file("f.txt", lines.replace("line 6\n", "LINE 6 \n"))
        self.assertNotEqual(runner.change_id(run, base, spaced), original)
        appended = self.commit_file("h.txt", "more\n")
        self.assertNotEqual(runner.change_id(run, base, appended), original)
        self.git("checkout", "-q", "-b", "other", base)
        self.assertNotEqual(runner.change_id(run, base, self.commit_file("f.txt", lines.replace("line 6\n", "LINE SIX\n"))), original)
        # a binary file changed in the task and also on the target: the index line stays, so it differs
        self.git("checkout", "-q", "main")
        start = self.commit_file("b.dat", b"\x00\x01\x02", binary=True)
        self.git("checkout", "-q", "-b", "bin-task", start)
        first = self.commit_file("b.dat", b"\x00\x01\x09", binary=True)
        self.git("checkout", "-q", "-b", "bin-target", start)
        self.commit_file("b.dat", b"\x00\x01\x07", binary=True)
        second = self.commit_file("b.dat", b"\x00\x01\x09", binary=True)
        target_side = self.git("rev-parse", "HEAD~1")
        self.assertNotEqual(runner.change_id(run, start, first), runner.change_id(run, target_side, second))

    def test_70_a_pruned_verified_commit_is_refused(self):
        task = self.running_task(base=json.dumps(self.git("rev-parse", "HEAD")))
        wt, head = self.pass_report(task)
        self.commit_file("main.txt", "moved on\n")
        self.git("rebase", "-q", "main", cwd=wt)
        for cwd in (wt, self.root):
            self.git("reflog", "expire", "--expire=now", "--all", cwd=cwd)
        self.git("gc", "-q", "--prune=now")
        out = self.run_cmd("close", str(task), "--verdict", "test-verified")
        self.assertEqual(out.returncode, 2)
        self.assertIn(f"the verified commit {head} is gone", out.stderr)

    # --- launch --base, adopt, unmanaged

    def adopt_setup(self, name="feat"):
        tip = self.feature_branch(name)
        return tip, self.add_task()

    def test_74_adopt_brings_a_branch_under_run_py(self):
        tip, task = self.adopt_setup()
        base = self.git("rev-parse", "HEAD")
        events = self.events("adopt", str(task), "--branch", "feat", "--head", tip[:10])
        adopted = self.one(events, "adopted")
        self.assertEqual((adopted["task"], adopted["attempt"]), (task, 1))
        self.assertIn(f"branch feat at {tip[:7]}", adopted["detail"])
        self.assertIn(f"run.py verify {task}", adopted["next"])
        self.assertEqual(self.status_of(task), "in_progress")
        meta = self.meta(task)
        self.assertEqual((meta["attempt"], meta["session"], meta["base"]), (1, "adopted", base))
        self.assertNotIn("model", meta)
        row = self.results(task)[0]
        self.assertEqual((row["kind"], row["status"], row["author"], row["attempt"]), ("task", "PASS", "manager", 1))
        for line in ("Branch: feat", f"Head: {tip}", "Worktree: None", "Ran: not stated (adopted)"):
            self.assertIn(line, row["body"])
        arrived = self.one(self.events("record"), "arrived")
        self.assertIn("PASS by manager", arrived["detail"])
        self.assertTrue(arrived["detail"].endswith("; adopted"))
        closed = self.events("close", str(task), "--verdict", "test-verified", "--ran", "x")
        self.assertEqual(self.one(closed, "tokens")["detail"], "no session recorded; none recorded")
        self.assertEqual(self.meta(task)["sessions"], [{"kind": "task", "attempt": 1, "name": "adopted", "role": None,
                                                        "tier": "implementation", "verify_kind": "code",
                                                        "plugin": PLUGIN_VERSION}])
        self.assert_awaiting(task)
        self.assertEqual(self.meta(task)["verdict_ref"], tip)

    def test_74_adopt_refusals(self):
        tip, task = self.adopt_setup()
        out = self.run_cmd("adopt", str(task), "--branch", "feat", "--head", "b" * 12)
        self.assertEqual(out.returncode, 2)
        self.assertIn(f"branch feat is at {tip}, not {'b' * 12}; adopt takes the branch tip", out.stderr)
        out = self.run_cmd("adopt", str(task), "--branch", "nope", "--head", tip[:7])
        self.assertIn("branch nope not found; fetch it: git fetch origin nope:nope", out.stderr)
        out = self.run_cmd("adopt", str(task), "--branch", "feat", "--head", "zzz")
        self.assertEqual(out.returncode, 2)
        out = self.run_cmd("adopt", str(task), "--branch", "feat", "--head", tip[:7], "--pr", "7")
        self.assertEqual(out.returncode, 2)
        self.assertIn('--pr needs merge.mode = "pr"', out.stderr)
        self.agents(self.row("task-1"))
        out = self.run_cmd("adopt", str(task), "--branch", "feat", "--head", tip[:7])
        self.assertIn("has a live session sess-task-1-1", out.stderr)
        self.assertIn("run run.py record first", out.stderr)
        self.agents()
        done = self.add_task()
        self.tg("done", str(done))
        self.assertIn(f"#{done} is done", self.run_cmd("adopt", str(done), "--branch", "feat", "--head", tip[:7]).stderr)
        gone = self.running_task(attempt=3, abandoned="died")
        out = self.run_cmd("adopt", str(gone), "--branch", "feat", "--head", tip[:7])
        self.assertIn(f"is abandoned (died); run.py launch {gone} --attempt 4 to try again", out.stderr)
        self.assertEqual(self.status_of(task), "open")
        self.assertEqual(self.results(task), [])

    def test_75_tasks_without_an_attempt_are_one_unmanaged_line(self):
        for _ in range(3):
            self.add_task(start=True)
        events = self.events("record")
        unmanaged = self.one(events, "unmanaged")
        self.assertEqual(unmanaged["detail"], "#1 #2 #3")
        self.assertIn("run.py adopt <id> --branch <b> --head <sha> [--pr <n>]", unmanaged["next"])
        self.assertEqual(self.named(events, "unknown"), [])
        self.assertIn("unmanaged: #1 #2 #3 | next: run.py adopt", self.ok("record").stdout)
        for task in (1, 2, 3):
            self.assertEqual(self.results(task), [])
        self.assertEqual(self.calls("--bg"), [])
        self.assertEqual(self.status_sections()["In flight"].count("not managed"), 3)

    # --- verifier override


    # --- the permission-prompt hint, --root

    def stuck_worker(self, model="sonnet", **row):
        """A task whose recorded session ran on `model`, now waiting on a permission prompt."""
        task = self.running_task(sessions=[self.entry(1, model=model)])
        self.agents(self.row("task-1", status="waiting", state="working", waitingFor="Bash(rm -rf build) permission", **row))
        return task

    def stuck_row(self, task):
        return next(r for r in self.results(task) if r["status"] == "BLOCKED")

    def test_80_the_blocked_row_keeps_the_last_output_before_the_stop(self):
        lines = [f"line {n:02d}" for n in range(1, 21)]
        lines[17] = "\x1b[31mred\x1b[0m line 18 \x1b]0;title\x07done"
        lines.insert(10, "")
        with open(os.path.join(self.logs, "sess-task-1-1.txt"), "w") as fh:
            fh.write("\n".join(lines) + "\n")
        task = self.stuck_worker()
        stuck = self.one(self.events("record"), "stuck")
        self.assertIn("(waiting on Bash(rm -rf build) permission)", stuck["detail"])
        body = self.stuck_row(task)["body"]
        head, _, tail = body.partition("Last output:\n")
        self.assertEqual(head.splitlines()[:3], [
            "Session: sess-task-1-1", f"Worktree: {self.wt_path('task-1')}",
            "Session sess-task-1-1 stopped: waiting on Bash(rm -rf build) permission"])
        self.assertIn('Waiting for: "Bash(rm -rf build) permission"', head)
        self.assertIn("Model: sonnet", head)
        kept = tail.splitlines()
        self.assertEqual(len(kept), 15)
        self.assertTrue(all(line.startswith("    ") for line in kept))
        self.assertEqual(kept[0], "    line 06")
        self.assertEqual(kept[-1], "    line 20")
        self.assertIn("    red line 18 done", kept)
        self.assertNotIn("\x1b", body)
        order = [c[0] for c in self.calls() if c[0] in ("logs", "stop")]
        self.assertEqual(order, ["logs", "stop"])

    def test_81_the_last_output_is_cut_from_the_front_at_2000_characters(self):
        with open(os.path.join(self.logs, "sess-task-1-1.txt"), "w") as fh:
            fh.write("\n".join(f"{n:02d} " + "x" * 197 for n in range(15)) + "\n")
        task = self.stuck_worker()
        self.events("record")
        shown = self.stuck_row(task)["body"].partition("Last output:\n")[2]
        text = "\n".join(line[4:] for line in shown.splitlines())
        self.assertEqual(len(text), 2000)
        self.assertTrue(text.endswith("14 " + "x" * 197))

    def test_83_a_failed_claude_logs_is_named_and_the_session_is_still_stopped(self):
        self.env["FAKE_CLAUDE_LOGS_FAIL"] = "1"
        task = self.stuck_worker()
        stuck = self.one(self.events("record"), "stuck")
        self.assertIn(["stop", "sess-task-1-1"], self.calls("stop"))
        self.assertIn("claude logs sess-task-1-1", stuck["next"])
        body = self.stuck_row(task)["body"]
        self.assertTrue(body.endswith("Last output:\n    claude logs failed: no such session"), body)
        self.assertEqual(self.meta(task)["phase"], "stopped")  # the BLOCKED row ends the run in this record
        self.assertNotIn("try claude agents", body)

    def test_89_pinned_model(self):
        import run as runner
        self.assertTrue(lifecycle.pinned_model("claude-haiku-4-5-20251001"))
        for model in ("opus", "sonnet", "haiku", "fable", "opus[1m]", "sonnet[1m]", None, ""):
            self.assertFalse(lifecycle.pinned_model(model), model)

    def test_79_a_root_without_the_toml_is_refused_before_the_config_is_read(self):
        other = os.path.join(self.dir, "other")
        os.makedirs(other)
        subprocess.run(["git", "-C", other, "init", "-q"], check=True)
        out = self.run_cmd("record", root=other)
        self.assertEqual(out.returncode, 2)
        self.assertIn(f"no .agentic-team.toml in {os.path.realpath(other)}; run from the repository root or pass --root <dir>", out.stderr)
        self.assertNotIn("taskgraph.project is empty", out.stderr)

    # --- one worktree, many sessions

    def test_23_the_recorded_session_id_comes_from_what_claude_printed(self):
        sessions = lambda task: self.meta(task).get("sessions")  # noqa: E731
        no_rows = self.add_task()
        detail = self.one(self.events("launch", str(no_rows)), "launched")["detail"]
        self.assertEqual([e["id"] for e in sessions(no_rows)], ["sess-task-1-1"])
        self.assertIn("claude agents does not list sess-task-1-1 yet", detail)
        listed = self.add_task()
        self.agents(self.finished(f"task-{listed}"))
        detail = self.one(self.events("launch", str(listed)), "launched")["detail"]
        self.assertEqual([e["id"] for e in sessions(listed)], [f"sess-task-{listed}-1"])
        for note in ("does not list", "recorded the row", "no session id printed"):
            self.assertNotIn(note, detail)
        wrong = self.add_task()
        self.agents()
        row = json.dumps(self.row(f"task-{wrong}"))  # the session appears in `claude agents` when it starts
        env = dict(self.env, FAKE_CLAUDE_BG_SAID="backgrounded \u00b7 garbage \u00b7 task-3-1", FAKE_CLAUDE_BG_ROW=row)
        detail = self.one(self.events("launch", str(wrong), env=env), "launched")["detail"]
        self.assertEqual(sessions(wrong), [self.launched(wrong, 1)])
        self.assertIn(f"claude printed garbage; recorded the row sess-task-{wrong}-1 found in the worktree", detail)
        silent = self.add_task()
        self.agents()
        detail = self.one(self.events("launch", str(silent), env=dict(self.env, FAKE_CLAUDE_BG_SAID="")), "launched")["detail"]
        self.assertEqual(sessions(silent), [{"kind": "task", "attempt": 1, "name": f"task-{silent}-1", "worktree": f"task-{silent}", "model": "sonnet",
                                             "role": None, "tier": "implementation", "verify_kind": "code", "plugin": PLUGIN_VERSION,
                                             "cause": "first"}])  # no id, but the stored values
        self.assertIn("no session id printed; the row is matched by its folder", detail)
        self.assertNotIn("claude said", detail)
        text_only = self.add_task()  # no `backgrounded` line: a finished row in the folder is not the new session
        self.agents(self.finished(f"task-{text_only}"))
        detail = self.one(self.events("launch", str(text_only), env=dict(self.env, FAKE_CLAUDE_BG_SAID="garbage")),
                          "launched")["detail"]
        self.assertEqual([e.get("id") for e in sessions(text_only)], [None])  # an entry with no id: it holds the stored values
        self.assertIn("no session id printed", detail)
        live_only = self.add_task()  # no `backgrounded` line, but exactly one live unrecorded row in the folder
        self.agents()
        env = dict(self.env, FAKE_CLAUDE_BG_SAID="garbage", FAKE_CLAUDE_BG_ROW=json.dumps(self.row(f"task-{live_only}")))
        detail = self.one(self.events("launch", str(live_only), env=env), "launched")["detail"]
        self.assertEqual(sessions(live_only), [self.launched(live_only, 1)])
        self.assertIn(f"no session id printed; recorded the row sess-task-{live_only}-1 found in the worktree", detail)
        stale = self.add_task()  # a printed id that is not listed, and only a finished row: the printed id stands
        self.agents(self.finished(f"task-{stale}"))
        env = dict(self.env, FAKE_CLAUDE_BG_SAID="backgrounded \u00b7 abc123 \u00b7 x")
        detail = self.one(self.events("launch", str(stale), env=env), "launched")["detail"]
        self.assertEqual([e["id"] for e in sessions(stale)], ["abc123"])
        self.assertIn("claude agents does not list abc123 yet", detail)

    # --- a merged task's worktrees are removed when they are safe to remove

    def merged_task(self, *entries, sessions=True, **meta):
        """A done, merged task. `entries` are the sessions run.py recorded (default: the first attempt's);
        sessions=False leaves the `sessions` meta out."""
        extra = {"sessions": json.dumps(list(entries) or [self.entry(1, 1)])} if sessions else {}
        task = self.add_task(attempt=1, verdict_ref=SHA_A, merged_at="x", merged_by="operator", **extra, **meta)
        self.tg("done", str(task))
        return task

    def rows_only(self, *sids):
        """`claude rm` of these sessions removes the row and leaves the folder, as for a later session of a folder."""
        with open(self.rm_file, "w") as fh:
            json.dump({sid: {"row_only": True} for sid in sids}, fh)

    def short(self, rev="HEAD", cwd=None):
        return self.git("rev-parse", rev, cwd=cwd)[:7]

    def no_force(self):
        self.assertTrue(all("--force-remove-worktree" not in c for c in self.calls()))

    def test_70_a_merged_clean_locked_folder_left_after_rm_is_unlocked_and_removed(self):
        task = self.merged_task(self.entry(1, 1), self.entry(1, 2))
        wt = self.worktree("task-1")
        self.claude_lock("task-1", self.dead_pid())
        self.agents(self.finished("task-1", 1), self.finished("task-1", 2))
        self.rows_only("sess-task-1-1", "sess-task-1-2")
        events = self.events("merged", str(task))
        self.assertEqual([e["detail"] for e in self.named(events, "removed") if e["session"] is None],
                         [f"worktree task-1 (merged at {self.short()})"])
        self.assertEqual(self.named(events, "kept"), [])
        self.assertEqual(self.worktree_state(), (1, "", []))  # folder, registration and branch are gone
        self.assertEqual([c[1] for c in self.calls("rm")], ["sess-task-1-2", "sess-task-1-1"])  # each row once
        self.no_force()

    def test_70_rows_that_name_a_removed_folder_go_and_a_refusal_is_reported_not_fatal(self):
        task = self.merged_task(self.entry(1, 1), self.entry(1, 2))
        self.worktree("task-1")
        self.agents(self.finished("task-1", 1), self.finished("task-1", 2))
        with open(self.rm_file, "w") as fh:
            json.dump({"sess-task-1-1": {"row_only": True}, "sess-task-1-2": {"exit": 1, "stderr": "boom\nmore"}}, fh)
        events = self.events("merged", str(task))
        self.assertEqual(len(self.named(events, "removed")), 2)  # the first session's row, then the folder
        self.assertEqual([e["detail"] for e in self.named(events, "kept")], ["task-1: claude rm said: boom"])
        self.assertEqual(self.worktree_state()[2], [])
        self.assertEqual([c[1] for c in self.calls("rm")], ["sess-task-1-2", "sess-task-1-1", "sess-task-1-2"])

    def test_70_pr_mode_a_head_equal_to_pushed_is_merged_after_a_squash(self):
        self.pr_config()
        wt = self.worktree("task-1")
        pushed = self.wt_commit(wt)  # a squash merge leaves this commit out of main
        extra = self.worktree("verify-1-1")
        later = self.wt_commit(extra, "later.txt")
        task = self.merged_task(pushed=pushed)
        self.assertNotEqual(self.git("merge-base", "HEAD", pushed), pushed)
        self.agents(self.finished("task-1"), self.finished("verify-1-1"))
        self.rows_only("sess-task-1-1", "sess-verify-1-1")
        events = self.events("merged", str(task))
        self.assertEqual([e["detail"] for e in self.named(events, "removed") if e["session"] is None],
                         [f"worktree task-1 (merged at {pushed[:7]})"])
        self.assertEqual([e["detail"] for e in self.named(events, "kept")], [f"verify-1-1: commit {later[:7]} is not merged, and no branch holds it"])
        self.assertEqual(self.worktree_state()[2], ["verify-1-1"])
        self.assertNotIn("worktree-task-1", self.worktree_state()[1])
        self.assertIn("worktree-verify-1-1", self.worktree_state()[1])

    def test_70_a_branch_whose_tip_is_not_merged_keeps_the_folder_until_another_branch_holds_it(self):
        task = self.merged_task()
        wt = self.worktree("task-1")
        tip = self.wt_commit(wt)
        self.git("checkout", "-q", "--detach", "HEAD~1", cwd=wt)  # the folder is at a merged commit; the branch is not
        self.agents(self.finished("task-1"))
        self.rows_only("sess-task-1-1")
        events = self.events("merged", str(task))
        self.assertEqual([e["detail"] for e in self.named(events, "kept")],
                         [f"task-1: commit {tip[:7]} of branch worktree-task-1 is not merged, and no other branch holds it"])
        self.assertEqual((self.calls("rm"), os.path.isdir(wt)), ([], True))
        self.git("branch", "saved", tip)
        events = self.events("merged", str(task))
        self.assertEqual(len(self.named(events, "removed")), 2)
        self.assertFalse(os.path.exists(wt))
        self.assertEqual(self.git("rev-parse", "saved"), tip)

    def test_70_git_refusing_the_removal_keeps_the_folder_and_its_lock_without_force(self):
        sub = os.path.join(self.dir, "sub")
        os.makedirs(sub)
        self.git("init", "-q", "-b", "main", cwd=sub)
        for key, value in (("user.name", "t"), ("user.email", "t@example.com"), ("commit.gpgsign", "false")):
            self.git("config", key, value, cwd=sub)
        self.git("commit", "-q", "--allow-empty", "-m", "s", cwd=sub)
        self.git("-c", "protocol.file.allow=always", "submodule", "add", "-q", sub, "libs")
        self.git("commit", "-q", "-m", "add libs")
        task = self.merged_task()
        wt = self.worktree("task-1")
        self.git("-c", "protocol.file.allow=always", "submodule", "update", "--init", "-q", cwd=wt)
        reason = self.claude_lock("task-1", self.dead_pid())
        self.assertEqual(self.git("status", "--porcelain", cwd=wt), "")
        self.agents(self.finished("task-1"))
        self.rows_only("sess-task-1-1")
        events = self.events("merged", str(task))
        (kept,) = self.named(events, "kept")
        self.assertEqual(kept["detail"], "task-1: git worktree remove said: fatal: working trees containing submodules "
                                         "cannot be moved or removed")
        self.assertEqual(self.named(events, "removed")[-1]["session"], "sess-task-1-1")
        self.assertTrue(os.path.isdir(wt))
        self.assertIn("locked " + reason, self.git("worktree", "list", "--porcelain"))
        self.assertIn("worktree-task-1", self.worktree_state()[1])
        self.no_force()

    # --- review fixes: what counts as merged, locks, processes, repeated lines

    def dead_pid(self):
        child = subprocess.Popen([sys.executable, "-c", "pass"])
        child.wait()
        return child.pid

    def claude_lock(self, folder, pid):
        reason = f"claude session {folder} (pid {pid} start 2026-10-28T10:00:00)"
        self.git("worktree", "lock", "--reason", reason, self.wt_path(folder))
        return reason

    def closed_at(self, tip, merged=False, **meta):
        """A done task whose verified commit is `tip`, local mode."""
        task = self.add_task(attempt=1, verdict_ref=tip, verdict="test-verified", sessions="[]", **meta)
        if merged:
            self.tg("edit", str(task), "--meta", 'merged_at="2026-10-26 10:00 UTC"', "merged_by=operator")
        self.tg("done", str(task))
        return task

    def test_72_a_detached_head_at_the_task_tip_does_not_make_it_merged(self):
        wt = self.worktree("task-1")
        tip = self.wt_commit(wt)
        task = self.closed_at(tip)
        self.git("checkout", "-q", "--detach", tip)
        self.agents(self.finished("task-1"))
        events = self.events("record")
        self.assertEqual(self.one(events, "unmerged")["task"], task)
        self.assertEqual(self.named(events, "merged"), [])
        self.assertNotIn("merged_at", self.meta(task))
        self.assertEqual((self.named(events, "removed"), self.named(events, "kept")), ([], []))
        self.assertTrue(os.path.isdir(wt))
        self.assertIn("worktree-task-1", self.worktree_state()[1])
        self.assertEqual(self.calls("rm"), [])

    def test_72_pr_mode_does_not_trust_the_main_checkouts_head(self):
        self.pr_config()
        self.fake_host()
        wt = self.worktree("task-1")
        tip = self.wt_commit(wt)
        self.git("merge", "--ff-only", "-q", "worktree-task-1")  # the operator's checkout holds the tip; the request did not
        task = self.merged_task(pushed=self.git("rev-parse", "HEAD~1"))
        self.agents(self.finished("task-1"))
        self.rows_only("sess-task-1-1")
        events = self.events("merged", str(task))
        self.assertEqual([e["detail"] for e in self.named(events, "kept")],
                         [f"worktree-task-1: branch stays, commit {tip[:7]} is not merged"])
        self.assertFalse(os.path.isdir(wt))  # #127: the folder goes; the branch, which holds the tip, stays
        self.assertEqual(self.git("rev-parse", "worktree-task-1"), tip)

    def test_72_a_pushed_head_that_is_not_in_this_clone_says_to_fetch(self):
        self.pr_config()
        self.fake_host()
        wt = self.worktree("task-1")
        self.wt_commit(wt)
        task = self.merged_task(pushed="f" * 40)
        self.agents(self.finished("task-1"))
        self.rows_only("sess-task-1-1")
        events = self.events("merged", str(task))
        tip = self.git("rev-parse", "worktree-task-1")
        self.assertEqual([e["detail"] for e in self.named(events, "kept")],
                         [f"worktree-task-1: branch stays, commit {tip[:7]} is not merged"])
        self.assertFalse(os.path.isdir(wt))  # #127: the folder goes; the branch keeps the commit

    def test_73_only_the_lock_of_an_ended_claude_session_is_released(self):
        task = self.merged_task(self.entry(1, 1))
        operator, live, ended = (self.worktree(f"verify-1-{n}") for n in (1, 2, 3))
        self.git("worktree", "lock", "--reason", "do not touch", operator)
        self.claude_lock("verify-1-2", os.getpid())
        reason = self.claude_lock("verify-1-3", self.dead_pid())
        self.agents()
        events = self.events("merged", str(task))
        self.assertEqual(sorted(e["detail"] for e in self.named(events, "kept")), [
            "verify-1-1: locked (do not touch)",
            f"verify-1-2: still running (pid {os.getpid()} holds its lock)"])
        self.assertEqual([e["detail"] for e in self.named(events, "removed")],
                         [f"worktree verify-1-3 (merged at {self.short()})"])
        self.assertEqual(self.worktree_state()[2], ["verify-1-1", "verify-1-2"])
        listing = self.git("worktree", "list", "--porcelain")
        self.assertIn("locked do not touch", listing)
        self.assertNotIn(reason, listing)
        self.no_force()

    def test_73_a_lock_that_names_another_folder_is_not_claudes_for_this_one(self):
        task = self.merged_task()
        self.worktree("task-1")
        self.git("worktree", "lock", "--reason", f"claude session task-2 (pid {self.dead_pid()} start x)", self.wt_path("task-1"))
        self.agents()
        events = self.events("merged", str(task))
        (kept,) = self.named(events, "kept")
        self.assertTrue(kept["detail"].startswith("task-1: locked (claude session task-2 "), kept)
        self.assertTrue(os.path.isdir(self.wt_path("task-1")))

    def test_74_a_process_with_its_working_directory_in_the_folder_keeps_it(self):
        if not shutil.which("lsof"):
            self.skipTest("lsof is not installed")
        task = self.merged_task()
        wt = self.worktree("task-1")
        child = subprocess.Popen(["sleep", "30"], cwd=wt)
        self.addCleanup(lambda: (child.kill(), child.wait()))
        self.agents()
        events = self.events("merged", str(task))
        self.assertEqual([e["detail"] for e in self.named(events, "kept")], [f"task-1: process {child.pid} (sleep) uses it"])
        self.assertTrue(os.path.isdir(wt))
        child.kill()
        child.wait()
        events = self.events("merged", str(task))
        self.assertEqual(len(self.named(events, "removed")), 1)
        self.assertFalse(os.path.exists(wt))

    def test_74_without_lsof_the_process_check_is_skipped(self):
        task = self.merged_task()
        wt = self.worktree("task-1")
        bare = os.path.join(self.dir, "bare")  # python and git only: no lsof
        os.makedirs(bare)
        os.symlink(shutil.which("git"), os.path.join(bare, "git"))
        os.symlink(sys.executable, os.path.join(bare, "python3"))
        os.symlink(os.path.join(self.bin, "claude"), os.path.join(bare, "claude"))
        env = dict(self.env, PATH=bare)
        self.agents()
        out = self.run_cmd("merged", str(task), pre=["--json"], env=env)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(len(self.named(json.loads(out.stdout), "removed")), 1)
        self.assertFalse(os.path.exists(wt))

    def test_74_the_session_list_is_read_again_before_the_folders_go(self):
        task = self.merged_task(self.entry(1, 1))
        wt = self.worktree("task-1")
        self.agents(self.finished("task-1", 1))
        self.rows_only("sess-task-1-1")
        with open(os.path.join(self.dir, "after.json"), "w") as fh:
            fh.write("[" + json.dumps(self.row("task-1", 2)) + "]")
        env = dict(self.env, FAKE_CLAUDE_AFTER_RM=os.path.join(self.dir, "after.json"))
        out = self.run_cmd("merged", str(task), pre=["--json"], env=env)
        self.assertEqual(out.returncode, 0, out.stderr)
        events = json.loads(out.stdout)
        self.assertEqual([e["detail"] for e in self.named(events, "kept")], ["task-1: still running"])
        self.assertTrue(os.path.isdir(wt))

    def test_75_a_kept_line_is_repeated_by_record_only_when_its_reason_changes(self):
        task = self.merged_task()
        wt = self.worktree("task-1")
        with open(os.path.join(wt, "a.txt"), "w") as fh:
            fh.write("x\n")
        self.agents()
        first = self.events("record")
        self.assertEqual([e["detail"] for e in self.named(first, "kept")], ["task-1: uncommitted changes (?? a.txt)"])
        self.assertEqual(self.meta(task)["cleanup_kept"], {"task-1": "uncommitted changes (?? a.txt)"})
        self.sweep_again()
        self.assertEqual(self.named(self.events("record"), "kept"), [])
        with open(os.path.join(wt, "b.txt"), "w") as fh:
            fh.write("y\n")
        self.sweep_again()
        changed = self.events("record")
        self.assertEqual([e["detail"] for e in self.named(changed, "kept")], ["task-1: uncommitted changes (?? a.txt, ?? b.txt)"])
        merged = self.events("merged", str(task))  # an explicit run.py merged always says it
        self.assertEqual(len(self.named(merged, "kept")), 1)
        os.remove(os.path.join(wt, "a.txt"))
        os.remove(os.path.join(wt, "b.txt"))
        self.sweep_again()
        removed = self.events("record")
        self.assertEqual(len(self.named(removed, "removed")), 1)
        self.assertEqual(self.meta(task)["cleanup_kept"], {})

    def test_117_a_session_the_cli_no_longer_has_counts_as_removed(self):
        task = self.merged_task(self.entry(1, 1))
        wt = self.worktree("task-1")
        self.agents(self.finished("task-1", 1))
        with open(self.rm_file, "w") as fh:
            json.dump({"sess-task-1-1": {"exit": 1, "stderr": "No job matching 'sess-task-1-1'"}}, fh)
        events = self.events("merged", str(task))
        self.assertEqual(self.named(events, "kept"), [])
        self.assertIn("(the CLI no longer had the session)", self.named(events, "removed")[0]["detail"])
        self.assertFalse(os.path.isdir(wt))

    def test_the_folders_of_sessions_that_claude_agents_does_not_list_go_after_the_merge(self):
        """An account handover: the sessions ran under another account, so there is no row and no claude rm."""
        self.commit_file(".gitignore", ".data/\n")
        task = self.merged_task(self.entry(1, 1), self.entry(1, kind="verify"))
        self.worktree("task-1")
        self.worktree("verify-1-1")
        data, live = self.worktree("verify-1-2"), self.worktree("verify-1-3")
        self.touch(data, ".data/pg/base")
        for folder in ("task-1", "verify-1-1", "verify-1-2"):
            self.claude_lock(folder, self.dead_pid())
        self.claude_lock("verify-1-3", os.getpid())  # the other account's session still runs
        self.agents()
        events = self.events("record")
        self.assertEqual([e["detail"] for e in self.named(events, "removed")],
                         [f"worktree task-1 (merged at {self.short()})", f"worktree verify-1-1 (merged at {self.short()})"])
        self.assertEqual([e["detail"] for e in self.named(events, "kept")],
                         ["verify-1-2: ignored files that may be data: .data/",
                          f"verify-1-3: still running (pid {os.getpid()} holds its lock)"])
        self.assertEqual({e["next"] for e in self.named(events, "kept")}, {f"run.py merged {task}, once that is settled"})
        self.assertEqual(self.worktree_state()[2], ["verify-1-2", "verify-1-3"])
        self.assertTrue(os.path.isdir(live) and os.path.isfile(os.path.join(data, ".data", "pg", "base")))
        self.assertEqual(self.calls("rm"), [])

    def test_an_unmerged_commit_is_discarded_only_when_a_branch_other_than_the_folders_own_holds_it(self):
        for other in (False, True):
            self.fresh()
            task = self.merged_task()
            wt = self.worktree("task-1")
            side = self.wt_commit(wt)
            if other:
                self.git("branch", "keep", side)
            self.agents(self.finished("task-1"))
            with open(self.rm_file, "w") as fh:
                json.dump({"sess-task-1-1": {"exit": 1, "stderr": f"unpushed; pass --discard-unpushed {side}@wt-1"}}, fh)
            events = self.events("merged", str(task))
            self.assertEqual(["--discard-unpushed" in c for c in self.calls("rm")], [False, True] if other else [False, False])
            self.assertFalse(os.path.isdir(wt))
            self.assertEqual(self.git("rev-parse", "keep" if other else "worktree-task-1"), side)
            if other:
                self.assertIn(f"(discarded {side}, which branch keep holds)", self.one(events, "removed")["detail"])

    def test_76_the_removed_line_counts_the_ignored_files_it_took_with_the_folder(self):
        self.commit_file(".gitignore", "*.pyc\nbuild/\n")
        task = self.merged_task()
        wt = self.worktree("task-1")
        for n in range(6):
            with open(os.path.join(wt, f"f{n}.pyc"), "w") as fh:
                fh.write("x\n")
        self.agents()
        events = self.events("merged", str(task))
        self.assertEqual(self.one(events, "removed")["detail"],
                         f"worktree task-1 (merged at {self.short()}) (ignored files removed: 6: "
                         "f0.pyc, f1.pyc, f2.pyc, f3.pyc, f4.pyc, ...)")

    # --- 0.10.2: ignored data and Docker containers keep a merged worktree

    def test_98_a_disposable_pattern_in_the_config_lets_ignored_data_go(self):
        self.commit_file(".gitignore", "infra/.data/\n*.sqlite\n")
        task = self.merged_task()
        wt = self.worktree("task-1")
        self.touch(wt, "infra/.data/redis/dump.rdb", "db/dev.sqlite")
        self.agents()
        events = self.events("merged", str(task))
        self.assertEqual([e["detail"] for e in self.named(events, "kept")],
                         ["task-1: ignored files that may be data: db/dev.sqlite, infra/.data/"])
        self.assertTrue(os.path.isdir(wt))
        self.write_config('[merge]\ndisposable = ["infra/.data/", "*.sqlite"]\n')
        events = self.events("merged", str(task))
        self.assertEqual([e["detail"] for e in self.named(events, "removed")],
                         [f"worktree task-1 (merged at {self.short()}) (ignored files removed: 2: db/dev.sqlite, infra/.data/)"])
        self.assertEqual(self.named(events, "kept"), [])
        self.assertFalse(os.path.exists(wt))

    def test_98_a_bang_pattern_turns_a_default_off(self):
        self.write_config('[merge]\ndisposable = ["!node_modules/"]\n')
        self.commit_file(".gitignore", "node_modules/\n__pycache__/\n")
        task = self.merged_task()
        wt = self.worktree("task-1")
        self.touch(wt, "node_modules/a/index.js", "src/__pycache__/m.pyc")
        self.agents()
        events = self.events("merged", str(task))
        self.assertEqual([e["detail"] for e in self.named(events, "kept")],
                         ["task-1: ignored files that may be data: node_modules/"])
        self.assertTrue(os.path.isdir(wt))

    def test_98_the_disposable_matcher(self):
        import run as runner
        defaults = list(runner.DISPOSABLE_DEFAULT)
        for path, expected in (("node_modules/", True), ("pkg/sub/node_modules/", True), ("src/__pycache__/", True),
                               ("src/a.pyc", True), (".DS_Store", True), ("src/.DS_Store", True), ("dist/", True),
                               ("apps/api/.hypothesis/.gitignore", True), ("my app/.venv/", True),
                               ("apps/web/next-env.d.ts", True), ("pkg.egg-info/", True), (".coverage.1234", True),
                               ("infra/.data/", False), (".env", False), ("apps/api/.env", False), ("a.log", False),
                               ("build", False), ("db/dev.sqlite", False)):
            self.assertEqual(runner.disposable(path, defaults), expected, path)
        for path, patterns, expected in (("infra/.data/", ["infra/.data/"], True),
                                         ("x/infra/.data/", ["infra/.data/"], False),
                                         ("apps/api/generated/", ["apps/*/generated/"], True),
                                         ("cache/x.db", ["cache/"], True),
                                         ("cache", ["cache/"], False),
                                         ("data.sqlite", ["*.sqlite"], True),
                                         ("Data.SQLITE", ["*.sqlite"], False),
                                         ("a/b/c.txt", ["/a/b/"], True),
                                         ("node_modules/", [], False)):
            self.assertEqual(runner.disposable(path, patterns), expected, (path, patterns))
        self.assertEqual(runner.unquoted('"my app/.venv/"'), "my app/.venv/")
        self.assertEqual(runner.unquoted("a.log"), "a.log")
        self.assertEqual(runner.disposable_patterns({"merge": {"disposable": ["!node_modules/", "*.sqlite"]}}),
                         [p for p in defaults if p != "node_modules/"] + ["*.sqlite"])
        self.assertEqual(runner.disposable_patterns({"merge": {"disposable": []}}), defaults)

    def test_98_a_compose_project_started_from_the_folder_keeps_it(self):
        task = self.merged_task()
        wt = self.worktree("task-1")
        self.docker(self.container("c1", "vmt-postgres", mounts=["/var/lib/docker/volumes/pg/_data"],
                                   compose=os.path.join(wt, "infra")))
        self.agents()
        events = self.events("merged", str(task))
        self.assertEqual([e["detail"] for e in self.named(events, "kept")],
                         ["task-1: used by docker: container vmt-postgres (running) was started by docker compose from infra"])
        self.assertTrue(os.path.isdir(wt))

    def test_98_a_stopped_container_keeps_the_folder_too(self):
        task = self.merged_task()
        wt = self.worktree("task-1")
        self.docker(*(self.container(f"c{n}", f"s{n}", state="exited", mounts=[os.path.join(wt, name)])
                      for n, name in enumerate("abcd", 1)))
        self.agents()
        events = self.events("merged", str(task))
        self.assertEqual([e["detail"] for e in self.named(events, "kept")],
                         ["task-1: used by docker: container s1 (exited) mounts a, container s2 (exited) mounts b, "
                          "container s3 (exited) mounts c, and 1 more"])
        self.assertTrue(os.path.isdir(wt))

    def test_98_containers_outside_the_folder_do_not_keep_it(self):
        task = self.merged_task()
        self.worktree("task-1")
        self.worktree("verify-1-1")
        sibling = os.path.join(self.root, ".claude", "worktrees", "task-10", "data")
        self.docker(self.container("c1", "app", mounts=[self.root]),  # the main checkout, a folder above
                    self.container("c2", "other", mounts=[sibling]),  # task-10 starts with task-1 but is not in it
                    self.container("c3", "pg", state="exited", mounts=["/var/lib/docker/volumes/pg/_data"]),
                    self.container("c4", "stack", compose=self.root),
                    ghosts=["gone1"])  # removed after ps: inspect exits 1 and still lists the others
        self.agents()
        events = self.events("merged", str(task))
        short = self.short()
        self.assertEqual(sorted(e["detail"] for e in self.named(events, "removed")),
                         [f"worktree task-1 (merged at {short})", f"worktree verify-1-1 (merged at {short})"])
        self.assertEqual(self.named(events, "kept"), [])
        self.assertEqual(self.docker_calls(),
                         [["ps", "-a", "-q", "--no-trunc"], ["inspect", "c1", "c2", "c3", "c4", "gone1"]])

    def test_98_docker_on_path_that_does_not_answer_keeps_every_folder(self):
        task = self.merged_task()
        wt = self.worktree("task-1")
        daemon = "Cannot connect to the Docker daemon at unix:///var/run/docker.sock. Is the docker daemon running?"
        self.docker(fail="ps", stderr=daemon)
        self.agents(self.finished("task-1"))
        events = self.events("merged", str(task))
        self.assertEqual([e["detail"] for e in self.named(events, "kept")],
                         [f"task-1: docker did not answer (docker ps: {daemon}); start Docker"])
        self.assertEqual(self.calls("rm"), [])
        self.assertTrue(os.path.isdir(wt))
        self.docker(self.container("c1", "app", mounts=["/elsewhere"]), fail="inspect", stderr="error during connect: EOF")
        events = self.events("record")
        self.assertEqual([e["detail"] for e in self.named(events, "kept")],
                         ["task-1: docker did not answer (docker inspect: error during connect: EOF); "
                          "start Docker"])
        self.assertTrue(os.path.isdir(wt))
        self.docker()
        self.sweep_again()
        events = self.events("record")
        self.assertEqual(self.named(events, "kept"), [])
        self.assertEqual(self.calls("rm"), [["rm", "sess-task-1-1"]])
        self.assertFalse(os.path.exists(wt))

    def test_98_without_docker_the_container_check_is_skipped(self):
        task = self.merged_task()
        wt = self.worktree("task-1")
        bare = os.path.join(self.dir, "bare")  # git, python and claude only: no docker
        os.makedirs(bare)
        os.symlink(shutil.which("git"), os.path.join(bare, "git"))
        os.symlink(sys.executable, os.path.join(bare, "python3"))
        os.symlink(os.path.join(self.bin, "claude"), os.path.join(bare, "claude"))
        self.docker(fail="ps")  # it would keep the folder if run.py called it
        self.agents()
        out = self.run_cmd("merged", str(task), pre=["--json"], env=dict(self.env, PATH=bare))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(len(self.named(json.loads(out.stdout), "removed")), 1)
        self.assertFalse(os.path.exists(wt))
        self.assertEqual(self.docker_calls(), [])

    # --- 0.10.3: the report file, a lost verdict

    VERIFIER_REPORT = (f"Task: 1\nStatus: PASS\nVerdict: test-verified\nBranch: None\nHead: {SHA_A}\nRan: make test: ok\n"
                       f"Checkpoint: {CHECKPOINT}\n")

    def write_report(self, wtname, session, text):
        """A session's report file, as the Write tool leaves it."""
        path = os.path.join(self.wt_path(wtname), ".agentic-team", f"report-{session}.md")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text)
        return path

    def write_transcript(self, wtname, sid, text):
        """The session's transcript, as claude keeps it: thinking and text are two records of one message."""
        folder = os.path.join(self.home, ".claude", "projects", re.sub(r"[^A-Za-z0-9]", "-", self.wt_path(wtname)))
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"{sid}-0000.jsonl")
        records = [{"type": "user", "message": {"role": "user", "content": "the brief"}},
                   {"type": "assistant", "message": {"id": "m1", "content": [{"type": "thinking", "thinking": ""}]}},
                   {"type": "assistant", "message": {"id": "m1", "content": [{"type": "text", "text": text}]}}]
        with open(path, "w") as fh:
            fh.write("not json\n" + "".join(json.dumps(r) + "\n" for r in records))
        return path

    def verifying_task(self, *rows, entries=()):
        """A task with a PASS result, a verifier session recorded for it, and these rows in `claude agents`."""
        task = self.running_task()
        self.record_sessions(task, self.entry(task), *(entries or [self.entry(task, kind="verify")]))
        self.add_result(task, "PASS", f"Task: {task}\nStatus: PASS\nHead: {SHA_A}\nCheckpoint: {CHECKPOINT}\n")
        self.agents(*rows)
        return task

    def verify_rows(self, task):
        return [r for r in self.results(task) if r["kind"] == "verify"]

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root writes a read-only file")
    def test_110_a_scratch_line_that_cannot_be_written_refuses_the_launch(self):
        exclude = os.path.join(self.root, ".git", "info", "exclude")
        with open(exclude, "w") as fh:
            fh.write("/.agentic-team/\n")
        os.chmod(exclude, 0o444)
        self.add_task()
        try:
            out = self.run_cmd("launch", "1")
        finally:
            os.chmod(exclude, 0o644)
        self.assertEqual(out.returncode, 2)
        self.assertIn(f"cannot write {exclude}", out.stderr)
        self.assertIn("Make the file writable", out.stderr)
        self.assertNotIn("launched", out.stdout)

    def test_110_an_unscoped_task_refuses_verify_and_the_over_verifier_stays(self):
        task = self.running_task()
        self.pass_report(task)
        self.add_result(task, "BLOCKED", "Verdict: verify-blocked\n", kind="verify", by="verify-1-1")
        self.agents(self.row("verify-1-1", status="idle", state="blocked"))
        self.tg("edit", str(task), "--meta", "verify=")
        out = self.run_cmd("verify", str(task), "--again", env=dict(self.env, FAKE_CLAUDE_STOP_STOPS_ROW="1"))
        self.assertEqual(out.returncode, 2)
        self.assertIn(f"task {task} is not scoped", out.stderr)
        self.assertEqual(self.calls("stop"), [])

    def test_110_no_instruction_file_tells_a_session_to_use_mktemp(self):
        base = os.path.dirname(HERE)
        text = {}
        for folder in ("agents", "templates", "playbooks"):
            for where, _, names in os.walk(os.path.join(base, folder)):
                for name in names:
                    with open(os.path.join(where, name), encoding="utf-8") as fh:
                        text[name] = re.sub(r"\s+", " ", fh.read())
        mentions = {name: re.findall(r"mktemp|/tmp", body) for name, body in text.items() if re.search(r"mktemp|/tmp", body)}
        self.assertEqual(mentions, {"worker.md": ["mktemp", "/tmp"]})  # only the rule that forbids both
        self.assertIn("Do not use `mktemp`, `/tmp` or another folder outside your worktree", text["worker.md"])

    def test_109_the_worker_report_format_has_an_evidence_line(self):
        with open(os.path.join(os.path.dirname(HERE), "agents", "worker.md"), encoding="utf-8") as fh:
            block = re.search(r"```text\n(.*?)```", fh.read(), re.S).group(1)
        self.assertRegex(block, r"(?m)^Ran: .*\nEvidence: ")

    def test_101_a_missing_info_folder_is_created(self):
        shutil.rmtree(os.path.join(self.root, ".git", "info"))
        self.ok("launch", str(self.add_task()))
        with open(os.path.join(self.root, ".git", "info", "exclude")) as fh:
            self.assertEqual(fh.read(), "/.agentic-team/\n/.agentic-team-scratch/\n")

    def test_101_a_launch_deletes_a_report_of_the_same_session_name(self):
        task, wt, _ = self.retry_ready()
        old = self.write_report("task-1", "task-1-1", "attempt 1\n")
        same = self.write_report("task-1", "task-1-2", "an earlier run of attempt 2\n")
        self.ok("launch", str(task))
        self.assertTrue(os.path.isfile(old))
        self.assertFalse(os.path.exists(same))
        self.assertEqual(self.git("status", "--porcelain", cwd=wt), "")
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=wt), self.git("rev-parse", "worktree-task-1"))

    def test_101_a_verifier_that_ended_is_salvaged_from_its_report_file(self):
        task = self.verifying_task(self.finished("verify-1-1"))
        self.write_report("verify-1-1", "verify-1-1", self.VERIFIER_REPORT)
        events = self.events("record")
        self.assertEqual(self.one(events, "salvaged")["detail"], f"PASS from report-verify-1-1.md (result #{self.results(1)[-1]['id']})")
        self.assertEqual(self.one(events, "verified")["detail"], f"Verdict test-verified by verify-1-1 (result #{self.results(1)[-1]['id']})")
        self.assertEqual(self.named(events, "arrived"), [])
        self.assertEqual([(r["status"], r["author"], r["attempt"], r["body"]) for r in self.verify_rows(task)],
                         [("PASS", "verify-1-1", 1, self.VERIFIER_REPORT)])
        self.assertEqual(self.calls("stop"), [])  # it has ended
        events = self.events("record")
        self.assertEqual(self.named(events, "salvaged"), [])
        self.assertEqual(len(self.verify_rows(task)), 1)
        closed = self.events("close", str(task), "--ref", "output.tar")  # no --verdict: the row is the verifier's
        self.assertIn("test-verified at output.tar", self.one(closed, "closed")["detail"])

    def test_101_a_verifier_idle_after_its_turn_is_salvaged_and_stopped(self):
        for status in ("idle", None):  # None: no process runs it
            self.fresh()
            task = self.verifying_task(self.row("verify-1-1", status=status, state="blocked"))
            report = self.VERIFIER_REPORT.replace("Task: 1", f"Task: {task}")
            sid = f"sess-verify-{task}-1"
            self.write_report(f"verify-{task}-1", f"verify-{task}-1", report)
            events = self.events("record")
            self.assertEqual(self.one(events, "salvaged")["detail"], f"PASS from report-verify-{task}-1.md (result #{self.results(task)[-1]['id']})")
            self.assertEqual(self.named(events, "stuck"), [])
            self.assertEqual(self.named(events, "verified")[-1]["task"], task)
            self.assertEqual(self.calls("stop")[-1], ["stop", sid])

    def test_101_a_verifier_that_said_it_will_check_back_counts_as_working(self):
        task = self.verifying_task(self.row("verify-1-1", status="idle", state="working"))
        path = self.write_transcript("verify-1-1", "sess-verify-1-1", "I will check back when the suite ends.")
        self.assertEqual(self.one(self.events("record"), "verifying")["detail"], "session sess-verify-1-1 (verify-1-1, idle)")
        refused = self.run_cmd("verify", str(task), "--again")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("is still running", refused.stderr)
        old = time.time() - 31 * 60
        os.utime(path, (old, old))
        self.one(self.events("record"), "no-verdict")
        self.agents(self.row("verify-1-1", status="idle", state="working", startedAt=int(time.time() * 1000)))
        self.one(self.events("record"), "verifying")  # it started later than the transcript's last write

    def test_101_verify_again_stops_an_idle_verifier(self):
        task = self.running_task()
        self.record_sessions(task, self.entry(task), self.entry(task, kind="verify"))
        self.pass_report(task)
        self.agents(self.row("verify-1-1", status="idle", state="blocked"))
        self.one(self.events("record"), "no-verdict")
        self.ok("verify", str(task), "--again", "--dry-run")
        self.assertEqual(self.calls("stop"), [])
        events = self.events("verify", str(task), "--again")
        self.assertEqual(self.one(events, "verifying")["session"], "verify-1-1-2")
        self.assertEqual(self.calls("stop"), [["stop", "sess-verify-1-1"]])

    def test_101_status_shows_a_verifier_with_no_result(self):
        tip, task = self.adopt_setup()
        self.ok("adopt", str(task), "--branch", "feat", "--head", tip)
        self.assertIn("adopted; next: verify", self.status_sections()["Waiting for verification or triage"])
        self.ok("verify", str(task))
        section = self.status_sections()["In flight"]
        self.assertIn("verify-1-1", section)
        self.assertIn("verifier verify-1-1 has filed no result; run.py record checks it", section)
        self.assertNotIn("adopted; next: verify", section)
        self.add_result(task, "PASS", self.VERIFIER_REPORT, kind="verify", by="verify-1-1")
        sections = self.status_sections()
        self.assertIn("None.", sections["In flight"])
        self.assertIn("completed: a", sections["Waiting for verification or triage"])

    # --- 0.11.0: wake the Manager

    WAKE = "run.py record, then run.py wait again while work is in flight"

    def test_102_notify_to_sets_shows_and_clears_the_address(self):
        path = os.path.join(self.root, ".agentic-team", "notify-to")
        shown = self.one(self.events("notify-to"), "notify-to")
        self.assertEqual((shown["detail"], shown["next"]),
                         ("none set", "run.py notify-to \"<this session's name from ListAgents>\""))
        events = self.events("notify-to", "  manager-7 ")
        self.assertEqual(self.one(events, "notify-to")["detail"],
                         "manager-7")
        with open(path) as fh:
            self.assertEqual(fh.read(), "manager-7\n")
        self.assertEqual(self.one(self.events("notify-to"), "notify-to")["detail"], "manager-7")
        self.ok("notify-to", "the manager")  # a second Manager replaces the name
        self.assertEqual(self.one(self.events("notify-to"), "notify-to")["detail"], "the manager")
        for bad in ("", "a`b", "two\nlines", "manager [3fa9c1]", "x" * 201):
            out = self.run_cmd("notify-to", bad)
            self.assertEqual(out.returncode, 2, bad)
            self.assertIn("give the bare name from the first line of ListAgents, without its [ref]", out.stderr)
        both = self.run_cmd("notify-to", "manager-7", "--clear")
        self.assertEqual(both.returncode, 2)
        self.assertIn("give a session name or --clear, not both", both.stderr)
        self.assertEqual(self.one(self.events("notify-to"), "notify-to")["detail"], "the manager")
        events = self.events("notify-to", "--clear")
        self.assertEqual(self.one(events, "notify-to")["detail"], "cleared")
        self.assertFalse(os.path.exists(path))
        self.ok("notify-to", "--clear")  # nothing to clear is fine
        self.assertEqual(self.one(self.events("notify-to"), "notify-to")["detail"], "none set")

    def test_102_wait_exits_when_a_result_arrives_and_a_second_wait_is_harmless(self):
        task = self.running_task()
        self.agents(self.row("task-1"))
        first = self.start_wait("--timeout", "30")
        second = self.start_wait("--timeout", "30")
        self.add_result(task, "PASS", f"Task: 1\nStatus: PASS\nHead: {SHA_A}\n")
        for proc in (first, second):
            (event,) = self.end_wait(proc)
            self.assertEqual(event, {"event": "changed", "task": task, "attempt": None, "session": None,
                                     "detail": "new result #1: task PASS", "next": self.WAKE})
        self.assertEqual(len(self.results(task)), 1)

    def test_102_wait_exits_when_a_session_changes(self):
        cases = [
            ((self.finished("task-1"),), "session sess-task-1-1 is idle/done; was busy/working", "sess-task-1-1"),
            ((self.row("task-1", status="idle", state="blocked"),),
             "session sess-task-1-1 is idle/blocked; was busy/working", "sess-task-1-1"),
            ((self.row("task-1", status="waiting", state="blocked", waitingFor="permission prompt"),),
             "session sess-task-1-1 is waiting/blocked, waiting for permission prompt; was busy/working", "sess-task-1-1"),
            ((self.row("task-1", status=None, state="failed"),), "session sess-task-1-1 is None/failed; was busy/working",
             "sess-task-1-1"),
            ((), "session sess-task-1-1 is none; was busy/working", "sess-task-1-1"),
            ((self.row("task-1"), self.row("verify-1-1")), "session sess-verify-1-1 is busy/working; was none",
             "sess-verify-1-1"),
            ((self.row("task-1", status="idle", state="working"),),
             "session sess-task-1-1 is idle/working; was busy/working", "sess-task-1-1"),
        ]
        task = self.running_task()
        for rows, detail, sid in cases:
            with self.subTest(detail=detail):
                self.agents(self.row("task-1"))
                proc = self.start_wait("--timeout", "30")
                self.swap_agents(*rows)
                (event,) = self.end_wait(proc)
                self.assertEqual((event["event"], event["task"], event["session"], event["detail"], event["next"]),
                                 ("changed", task, sid, detail, self.WAKE))

    def test_102_wait_exits_when_a_session_goes_idle_and_busy_again(self):
        task = self.running_task()
        self.agents(self.row("task-1", status="idle", state="working"))
        proc = self.start_wait("--timeout", "30")
        self.swap_agents(self.row("task-1"))
        (event,) = self.end_wait(proc)
        self.assertEqual((event["task"], event["detail"]),
                         (task, "session sess-task-1-1 is busy/working; was idle/working"))

    def test_102_wait_reports_a_row_filed_after_record_at_the_first_poll(self):
        task = self.running_task()
        self.agents(self.row("task-1"))
        self.ok("record")
        self.assertTrue(os.path.isfile(os.path.join(self.root, ".agentic-team", "record-seen.json")))
        self.add_result(task, "PASS", f"Task: 1\nStatus: PASS\nHead: {SHA_A}\n")  # after record, before wait
        started = time.time()
        (event,) = self.events("wait", "--timeout", "60", "--interval", "30", "--tg-interval", "30")
        self.assertLess(time.time() - started, 20)
        self.assertEqual(event["detail"], f"new result #{self.results(task)[-1]['id']}: task PASS")

    def test_102_wait_goes_on_over_a_row_that_record_saw(self):
        task = self.running_task()
        self.agents(self.row("task-1"))
        self.add_result(task, "OPEN", "Question: x\n", kind="ask", by="worker")
        self.ok("record")
        (event,) = self.events("wait", "--timeout", "1", "--interval", "0.2")
        self.assertEqual(event["event"], "timeout")

    def manager_wait(self, session, *args):
        """start_wait in a session with this id, the Manager being session `mgr-1`."""
        os.makedirs(os.path.join(self.root, ".agentic-team"), exist_ok=True)
        with open(os.path.join(self.root, ".agentic-team", "manager-session"), "w") as fh:
            fh.write("mgr-1\n")
        saved = self.env
        self.env = dict(saved, CLAUDE_CODE_SESSION_ID=session)
        try:
            return self.start_wait(*args)
        finally:
            self.env = saved

    def test_102_the_managers_wait_locks_wait_pid_while_it_runs(self):
        import mailbox as mbx
        self.running_task()
        self.agents(self.row("task-1"))
        path = os.path.join(self.root, ".agentic-team", "wait.pid")
        proc = self.manager_wait("mgr-1", "--timeout", "6")  # long enough for the two checks below on a loaded machine
        with open(path) as fh:
            self.assertEqual(int(fh.read()), proc.pid)
        self.assertTrue(mbx.wait_running(os.path.dirname(path)))
        (event,) = self.end_wait(proc)
        self.assertEqual(event["event"], "timeout")
        self.assertFalse(mbx.wait_running(os.path.dirname(path)))

    def test_102_an_operators_wait_takes_no_marker(self):
        self.running_task()
        self.agents(self.row("task-1"))
        proc = self.manager_wait("operator-9", "--timeout", "1.5")
        self.assertFalse(os.path.exists(os.path.join(self.root, ".agentic-team", "wait.pid")))
        self.end_wait(proc)

    def test_102_a_row_that_record_filed_itself_does_not_wake_the_next_wait(self):
        task = self.running_task()
        self.agents(self.finished("task-1"))
        with open(os.path.join(self.logs, "sess-task-1-1.txt"), "w") as fh:
            fh.write("Task: 1\nStatus: PASS\n")  # incomplete: record files DIED
        self.ok("record")
        self.assertEqual([r["status"] for r in self.results(task)], ["DIED"])
        self.agents(self.row("task-1"))
        (event,) = self.events("wait", "--timeout", "1", "--interval", "0.2")
        self.assertEqual(event["event"], "timeout")

    def test_102_wait_goes_on_over_quiet_rows_and_returns_on_a_check_missing(self):
        task = self.running_task()
        self.agents(self.row("task-1"))
        proc = self.start_wait("--timeout", "30")
        for kind, status in (("ack", "ACKED"), ("answer", "ANSWERED"), ("steer", "OPEN"), ("triage", "OK"),
                             ("note", "OK"), ("check", "OK")):
            self.add_result(task, status, "ok", kind=kind, by="manager")
        time.sleep(1.2)
        self.assertIsNone(proc.poll())  # none of them ended the wait
        self.add_result(task, "MISSING", "needs #9", kind="check", by="manager")
        (event,) = self.end_wait(proc)
        self.assertEqual((event["event"], event["task"]), ("changed", task))
        self.assertRegex(event["detail"], r"^new result #\d+: check MISSING$")

    def test_102_wait_exits_on_each_kind_of_row_that_needs_the_manager(self):
        task = self.running_task()
        self.agents(self.row("task-1"))
        for kind, status in (("task", "PASS"), ("verify", "PASS"), ("revise", "ISSUES"), ("ask", "OPEN")):
            with self.subTest(kind=kind):
                proc = self.start_wait("--timeout", "30")
                self.add_result(task, status, "x", kind=kind, by="worker")
                (event,) = self.end_wait(proc)
                self.assertRegex(event["detail"], rf"^new result #\d+: {kind} {status}$")

    def test_102_wait_names_only_the_report_when_an_ack_came_before_it(self):
        task = self.running_task()
        self.agents(self.row("task-1"))
        proc = self.start_wait("--timeout", "30")
        self.add_result(task, "ACKED", "ok", kind="ack", by="worker")
        time.sleep(0.8)
        self.add_result(task, "PASS", f"Task: 1\nStatus: PASS\nHead: {SHA_A}\n")
        (event,) = self.end_wait(proc)
        self.assertEqual(event["detail"], f"new result #{self.results(task)[-1]['id']}: task PASS")

    def test_102_wait_exits_when_a_decision_is_answered(self):
        self.running_task()
        self.agents(self.row("task-1"))
        decision = self.tg("add", "Which way?", "--type", "decision")["id"]
        proc = self.start_wait("--timeout", "30")
        self.tg("done", str(decision))
        (event,) = self.end_wait(proc)
        self.assertEqual((event["event"], event["task"], event["detail"]),
                         ("changed", decision, f"decision #{decision} is not open; was open"))

    def test_102_wait_exits_when_a_decision_opens(self):
        self.running_task()
        self.agents(self.row("task-1"))
        proc = self.start_wait("--timeout", "30")
        other = self.tg("add", "Which database?", "--type", "decision")["id"]
        (event,) = self.end_wait(proc)
        self.assertEqual((event["event"], event["task"], event["detail"]),
                         ("changed", other, f"decision #{other} is open; was not open"))

    def test_102_wait_with_nothing_in_flight_exits_at_once(self):
        task = self.running_task()
        self.add_result(task, "PASS", f"Task: 1\nStatus: PASS\nHead: {SHA_A}\n")
        self.agents(self.finished("task-1"))
        self.tg("add", "Which way?", "--type", "decision")  # an open decision alone is not in flight
        started = time.time()
        (event,) = self.events("wait", "--timeout", "60")
        self.assertLess(time.time() - started, 30)
        self.assertEqual(event, {"event": "nothing-in-flight", "task": None, "attempt": None, "session": None,
                                 "detail": "no live session, open request or CI run to watch", "next": "run.py record"})
        self.assertEqual(len(self.calls("agents")), 1)

    def test_102_wait_refuses_a_bad_limit(self):
        for args in (("--timeout", "0"), ("--timeout", "6601"), ("--interval", "0"), ("--host-interval", "-1")):
            out = self.run_cmd("wait", *args)
            self.assertEqual(out.returncode, 2, args)
        self.assertIn("at most 6600 seconds (110 minutes)", self.run_cmd("wait", "--timeout", "7200").stderr)

    # --- merge.remove_worktrees = false

    def test_71_remove_worktrees_false_removes_nothing_and_says_so_once(self):
        self.write_config("[merge]\nremove_worktrees = false\n")
        task = self.merged_task(self.entry(1, 1))
        self.worktree("task-1")
        self.worktree("verify-1-1")
        self.agents(self.finished("task-1"), self.finished("verify-1-1"))
        events = self.events("merged", str(task))
        self.assertEqual(sorted(e["detail"] for e in self.named(events, "kept")),
                         ["task-1: merge.remove_worktrees is false", "verify-1-1: merge.remove_worktrees is false"])
        self.assertEqual(self.named(events, "removed"), [])
        self.assertEqual(self.calls("rm"), [])
        self.assertEqual(self.worktree_state()[2], ["task-1", "verify-1-1"])
        self.assertEqual(self.worktree_state()[0], 3)
        later = self.events("record")
        self.assertEqual((self.named(later, "kept"), self.named(later, "removed")), ([], []))
        self.assertEqual(self.calls("rm"), [])
        self.assertEqual(self.worktree_state()[2], ["task-1", "verify-1-1"])

    # --- the scratch folders of in-task verifiers

    def scratch_folder(self, name="verify-1-1", big=3 << 20):
        path = os.path.join(self.root, ".agentic-team", "scratch", name)
        os.makedirs(os.path.join(path, "base"))
        with open(os.path.join(path, "head.log"), "w") as fh:
            fh.write("1 passed\n")
        with open(os.path.join(path, "base", "big.log"), "w") as fh:
            fh.write("x" * big)
        with open(os.path.join(path, "base", "main.py"), "w") as fh:
            fh.write("print(1)\n")
        return path

    @staticmethod
    def age(path, days):
        old = (time.time() - days * 86400,) * 2
        for dirpath, dirs, files in os.walk(path, topdown=False):
            for f in files + dirs:
                os.utime(os.path.join(dirpath, f), old)
        os.utime(path, old)

    def archived(self, name="verify-1-1"):
        base = os.path.join(self.root, ".agentic-team", "archive", "scratch", name)
        return sorted(os.path.relpath(os.path.join(d, f), base) for d, _, files in os.walk(base) for f in files)

    def test_remove_worktrees_false_keeps_the_scratch_folder(self):
        self.write_config("[merge]\nremove_worktrees = false\n")
        task = self.merged_task(self.entry(1, 1))
        self.worktree("task-1")
        scratch = self.scratch_folder()
        self.agents(self.finished("task-1"))
        self.events("merged", str(task))
        self.events("record")
        self.assertTrue(os.path.isfile(os.path.join(scratch, "head.log")))
        self.assertEqual(self.archived(), [])

    def proof_folder(self, tid=1, attempt=1):
        path = os.path.join(self.root, ".agentic-team", "proof", f"task-{tid}-{attempt}")
        os.makedirs(path)
        with open(os.path.join(path, "a.png"), "w") as fh:
            fh.write("png")
        return path

    def test_proof_folders_stay_while_the_worktree_stays_and_with_remove_worktrees_false(self):
        task = self.merged_task(self.entry(1, 1))
        self.worktree("task-1")
        self.touch(self.wt_path("task-1"), "dirty.txt")
        proof = self.proof_folder()
        self.agents(self.finished("task-1"))
        self.events("merged", str(task))
        self.assertTrue(os.path.isdir(self.wt_path("task-1")) and os.path.isdir(proof))

    def scratch_tasks(self):
        """A done task 1, an abandoned task 2, a running task 3 and a task 4 that waits for its merge, each with a folder."""
        self.add_task(attempt=1, verdict_ref=SHA_A, merged_at="x", merged_by="operator")
        self.tg("done", "1")
        self.add_task(attempt=1, abandoned="died")
        self.add_task(attempt=1, start=True, sessions=json.dumps([self.entry(3, 1)]))
        self.add_task(attempt=1, start=True, verdict_ref=SHA_A, verdict="test-verified", phase="awaiting_merge")
        return {n: self.scratch_folder(f"verify-{n}-1", big=1024) for n in (1, 2, 3, 4)}

    def test_cleanup_scratch_dry_run_lists_and_deletes_nothing(self):
        folders = self.scratch_tasks()
        self.agents()
        events = self.events("cleanup", "--scratch")
        lines = {e["task"]: e["detail"] for e in self.named(events, "scratch") if e["task"]}
        self.assertIn("would remove (done)", lines[1])
        self.assertIn("would remove (abandoned)", lines[2])
        self.assertIn("kept, task running", lines[3])
        self.assertIn("kept, task waiting", lines[4])
        self.assertIn("rerun with --apply", self.named(events, "scratch")[-1]["detail"])
        self.assertTrue(all(os.path.isdir(p) for p in folders.values()))
        self.assertEqual(self.archived(), [])

    def test_cleanup_scratch_apply_removes_finished_tasks_only(self):
        folders = self.scratch_tasks()
        self.agents()
        self.events("cleanup", "--scratch", "--apply")
        self.assertEqual([os.path.isdir(folders[n]) for n in (1, 2, 3, 4)], [False, False, True, True])
        self.assertEqual(self.archived("verify-1-1"), ["head.log"])

    def test_cleanup_scratch_never_touches_a_task_with_a_live_session(self):
        folders = self.scratch_tasks()
        self.tg("done", "3")
        self.agents(self.row("task-3", 1))
        self.events("cleanup", "--scratch", "--older-than", "0", "--apply")
        self.assertTrue(os.path.isdir(folders[3]))

    def test_a_sweep_says_nothing_about_a_scratch_folder_that_stays(self):
        task = self.merged_task(self.entry(1, 1))
        scratch = self.scratch_folder()
        self.agents(self.row("task-1", 1))
        for _ in range(2):
            events = self.events("record")
            self.assertEqual([e for e in self.named(events, "kept") if "scratch" in e["detail"]], [])
        self.assertTrue(os.path.isdir(scratch))

    def test_a_live_session_at_the_merge_keeps_the_scratch(self):
        task = self.merged_task(self.entry(1, 1))
        scratch = self.scratch_folder()
        self.agents(self.row("task-1", 1))
        events = self.events("merged", str(task))
        self.assertTrue(os.path.isdir(scratch))
        self.assertTrue(any("scratch verify-1-1: a session of the task still runs" in e["detail"]
                            for e in self.named(events, "kept")))

    def test_removing_scratch_never_changes_the_mode_of_a_file_behind_a_link(self):
        task = self.merged_task(self.entry(1, 1))
        self.worktree("task-1")
        scratch = self.scratch_folder()
        outside = os.path.join(self.dir, "outside.txt")
        with open(outside, "w") as fh:
            fh.write("x")
        os.chmod(outside, 0o640)
        sub = os.path.join(scratch, "ro")
        os.makedirs(sub)
        os.symlink(outside, os.path.join(sub, "link"))
        os.chmod(sub, 0o500)
        self.agents(self.finished("task-1"))
        self.events("merged", str(task))
        self.assertFalse(os.path.exists(scratch))
        self.assertEqual(stat.S_IMODE(os.stat(outside).st_mode), 0o640)

    def test_cleanup_scratch_removes_nothing_when_tg_cannot_be_read(self):
        folders = self.scratch_tasks()
        orphan = self.scratch_folder("verify-9-1", big=1024)
        for path in list(folders.values()) + [orphan]:
            self.age(path, 10)
        self.agents()
        wrapper = os.path.join(self.dir, "tg-snapshot-fails.py")
        with open(wrapper, "w") as fh:
            fh.write("import subprocess, sys\n"
                     "if 'snapshot' in sys.argv:\n    sys.stderr.write('database is locked\\n')\n    sys.exit(1)\n"
                     f"sys.exit(subprocess.call([sys.executable, {TG!r}] + sys.argv[1:]))\n")
        out = self.run_cmd("cleanup", "--scratch", "--older-than", "7", "--apply", tg=wrapper)
        self.assertEqual(out.returncode, 1)
        self.assertIn("database is locked", out.stderr)
        self.assertTrue(all(os.path.isdir(p) for p in [*folders.values(), orphan]))

    def test_cleanup_needs_scratch(self):
        self.assertEqual(self.run_cmd("cleanup").returncode, 2)

    # --- review fixes

    def test_53_a_row_that_a_refused_rm_left_behind_is_finished_not_running(self):
        task = self.add_task(attempt=1, verdict_ref=SHA_A, merged_at="x", merged_by="operator",
                             sessions=json.dumps([self.entry(1, 1)]))
        self.tg("done", str(task))
        wt = self.worktree("task-1")
        head = self.git("rev-parse", "HEAD")
        side = self.wt_commit(wt)
        # What claude 2.1.311 lists after a refused `claude rm`: the session ended; no status, no pid, the repo root.
        left = {"id": "sess-task-1-1", "name": "task-1-1", "cwd": self.root, "state": "done"}
        self.agents(left)

        def table(commit):
            with open(self.rm_file, "w") as fh:
                json.dump({"sess-task-1-1": {"exit": 1, "stderr": f"unpushed commits; pass --discard-unpushed {commit}@wt-1"}}, fh)

        table(side)
        self.assertEqual(self.one(self.events("record"), "slots")["detail"], "0/2 live")
        self.assertFalse(os.path.isdir(wt))  # #127: record's sweep removed the clean folder; the branch keeps the commit
        self.assertEqual(self.git("rev-parse", "worktree-task-1"), side)
        events = self.events("merged", str(task))
        self.assertEqual([e["detail"] for e in self.named(events, "kept")], [f"task-1: claude rm would lose commit {side[:7]}, which is not merged"])
        self.git("branch", "-f", "worktree-task-1", head)  # now the commit is merged: the owner's rm may discard it
        self.git("worktree", "add", "-q", wt, "worktree-task-1")
        self.agents(left)
        table(head)
        events = self.events("merged", str(task))
        self.assertNotIn("still running", json.dumps(events))
        self.assertIn("discarded", self.one(events, "removed")["detail"])
        self.assertEqual(self.calls("rm")[-1], ["rm", "sess-task-1-1", "--discard-unpushed", f"{head}@wt-1"])
        for row in ({"state": "done", "status": "busy"}, {"state": "blocked", "status": "idle"}):
            self.agents({**left, **row})  # a busy or asking session is still live
            self.assertEqual(self.one(self.events("record"), "slots")["detail"], "1/2 live")

    def test_23_a_detached_worktree_gets_a_fix_that_keeps_its_commits(self):
        task, wt, head = self.retry_ready()
        self.git("checkout", "-q", "--detach", cwd=wt)
        moved = self.wt_commit(wt, "more.txt")
        out = self.run_cmd("launch", str(task))
        self.assertEqual(out.returncode, 2)
        self.assertIn(f"is on a detached HEAD at {moved[:7]}, which holds worktree-task-1 (at {head[:7]}); "
                      "run git -C .claude/worktrees/task-1 switch -C worktree-task-1 (this keeps the commits)", out.stderr)
        self.git("switch", "-C", "worktree-task-1", cwd=wt)  # the suggested command
        self.assertEqual(self.git("rev-parse", "worktree-task-1"), moved)
        self.ok("launch", str(task))
        # A detached commit that is not built on the branch: no switch is suggested.
        self.agents(self.finished("task-1", 2))
        self.add_result(task, "ISSUES", f"Task: 1\nStatus: ISSUES\nBranch: worktree-task-1\nHead: {moved}\n", attempt=2)
        self.git("checkout", "-q", "--detach", "HEAD~2", cwd=wt)
        side = self.wt_commit(wt, "side.txt")
        out = self.run_cmd("launch", str(task), "--no-premise", "two unrelated ISSUES")
        self.assertEqual(out.returncode, 2)
        self.assertIn(f"detached HEAD at {side[:7]}, which is not built on worktree-task-1 (at {moved[:7]})", out.stderr)
        self.assertIn(f"git -C .claude/worktrees/task-1 branch <name> {side[:7]}", out.stderr)
        self.assertNotIn("switch -C", out.stderr)
        self.assertEqual(self.git("rev-parse", "worktree-task-1"), moved)

    def test_36_an_unrecorded_row_is_recorded_for_the_attempt_it_was_filed_for(self):
        task = self.running_task(sessions=[])
        self.agents(self.finished("task-1"))
        self.one(self.events("record"), "died")
        entry = {"id": "sess-task-1-1", "kind": "task", "attempt": 1, "name": "task-1", "worktree": "task-1"}
        self.assertEqual(self.meta(task)["sessions"], [entry])
        self.tg("edit", str(task), "--meta", "attempt=2")  # a later attempt must not inherit the old row
        died = self.one(self.events("record"), "died")
        self.assertEqual((died["attempt"], died["session"]), (2, None))
        self.assertIn("no session recorded for attempt 2", self.results(task)[-1]["body"])
        stuck_task = self.running_task(sessions=[])
        self.agents(self.row(f"task-{stuck_task}", status="waiting", waitingFor="a permission"))
        self.one(self.events("record"), "stuck")
        self.assertEqual([e["id"] for e in self.meta(stuck_task)["sessions"]], [f"sess-task-{stuck_task}-1"])

    def test_99_a_transition_error_in_record_stays_with_its_task(self):
        self.unlisted_pairs = [("reported", "seen_running", None)]
        odd = self.running_task(phase="reported")  # a hand edit: the attempt has no row, so the rows say running
        other = self.running_task()
        self.agents(self.finished(f"task-{other}"))
        out = self.run_cmd("record", pre=["--json"])
        self.assertEqual(out.returncode, 1, out.stderr)
        events = json.loads(out.stdout)
        error = self.one(events, "transition-error")
        self.assertEqual((error["task"], error["attempt"]), (odd, 1))
        self.assertEqual(error["detail"], f"internal error: #{odd} has no transition for event seen_running from phase reported")
        self.assertEqual(error["next"], f"check #{odd}; if its phase is wrong, tg edit {odd} --meta phase=<the right phase> "
                         "and run.py record, else report the bug in run.py")
        self.assertEqual(self.one(events, "died")["task"], other)  # the drain goes on with the next task
        self.assertEqual((self.meta(odd)["phase"], self.meta(other)["phase"]), ("reported", "stopped"))
        self.assertEqual([e["event"] for e in events if e["task"] == odd], ["transition-error"])

    def test_23_a_locked_stale_registration_gets_the_unlock_fix(self):
        task, wt, head = self.retry_ready()
        self.git("worktree", "lock", "--reason", "claude session task-1-1 (pid 1)", wt)
        shutil.rmtree(wt)
        out = self.run_cmd("launch", str(task))
        self.assertEqual(out.returncode, 2)
        self.assertIn("stale worktree registration that is locked; run git worktree unlock .claude/worktrees/task-1, "
                      "then git worktree prune, then rerun", out.stderr)
        self.assertNotIn("fatal", out.stderr)
        other = self.add_task()
        self.add_result(other, "ISSUES", "Task: 2\n")  # unrelated; the first attempt of task 2 meets a locked stale folder
        stale = self.worktree(f"task-{other}")
        self.git("worktree", "lock", "--reason", "claude session task-2-1 (pid 1)", stale)
        shutil.rmtree(stale)
        out = self.run_cmd("launch", str(other))
        self.assertEqual(out.returncode, 2)
        self.assertLess(out.stderr.index(f"`git worktree unlock .claude/worktrees/task-{other}`"),
                        out.stderr.index("`git worktree prune`"))

    def test_23_a_base_on_a_retry_whose_branch_remains_says_how_much_is_on_it(self):
        task, wt, head = self.retry_ready()
        self.git("worktree", "remove", "-f", wt)
        base = self.git("rev-parse", "main")
        out = self.run_cmd("launch", str(task), "--base", "main")
        self.assertEqual(out.returncode, 2)
        self.assertIn(f"continues on branch worktree-task-1 at {head[:7]} and holds 1 commit beyond {base[:7]}; "
                      "--base applies to a first attempt.", out.stderr)
        self.assertIn("git branch -D worktree-task-1, then rerun with --base.", out.stderr)

    def test_23_the_base_hint_names_the_pushed_branch_in_pr_mode_only(self):
        task = self.running_task()
        self.add_result(task, "ISSUES", "Task: 1\nStatus: ISSUES\n")
        text = "pass --base <sha|branch>"
        self.assertTrue(self.run_cmd("launch", str(task)).stderr.rstrip().endswith(text))
        self.pr_config()
        self.fake_host()
        out = self.run_cmd("launch", str(task))
        self.assertIn(f"{text} (in pr mode, --base replaces the pushed branch task-1)", out.stderr)

    # --- 0.12.0: every hint leads out (#56, #57, #58, #59, #61, #62)

    def test_104_a_pause_at_the_last_attempt_does_not_use_it(self):
        task = self.running_task(attempt=3)
        self.worktree("task-1")
        self.agents(self.row("task-1", 3))
        self.orders("STOP: paused by operator 2026-11-05 10:00 UTC\n")
        stopped = self.one(self.events("stop", str(task)), "stopped")
        self.assertIn("(a pause: the attempt does not count)", stopped["detail"])
        self.assertIn("\nReason: pause\n", self.results(task)[-1]["body"])
        self.agents()
        self.assertEqual(self.one(self.events("record"), "stopped")["next"], "run.py launch 1 after the pause")
        body = self.results(task)[-1]["body"]
        self.assertIn("\nReason: pause\n", body)
        self.assertIn("Head: ", body)
        self.orders("None yet.\n")
        self.assertIn("1-4.ctx.json", self.ok("launch", str(task), "--dry-run").stdout)

    def test_104_a_verifier_on_a_prompt_after_its_verdict_keeps_it(self):
        task = self.verifying_task(self.row("verify-1-1", status="waiting", state="blocked", waitingFor="permission prompt"))
        self.add_result(task, "PASS", "Status: PASS\nVerdict: test-verified\nRan: make test\n", kind="verify",
                        by="verify-1-1")
        events = self.events("record")
        stopped = self.one(events, "stopped-idle")
        self.assertEqual(stopped["session"], "sess-verify-1-1")
        self.assertIn("waited on permission prompt with its verdict filed; stopped it", stopped["detail"])
        verified = self.one(events, "verified")
        self.assertIn("Verdict test-verified by verify-1-1", verified["detail"])
        self.assertEqual(verified["next"], "run run.py close 1")
        self.assertEqual(self.named(events, "stuck"), [])
        self.assertIn(["stop", "sess-verify-1-1"], self.calls("stop"))
        self.assertEqual([(r["status"], r["author"]) for r in self.verify_rows(task)], [("PASS", "verify-1-1")])

    def test_104_close_stops_a_live_verifier_and_cleanup_removes_its_worktree(self):
        task = self.running_task(sessions=[self.entry(1), self.entry(1, kind="verify")])
        wt, head = self.pass_report(task)
        self.worktree("verify-1-1", head)
        self.add_result(task, "PASS", "Status: PASS\nVerdict: test-verified\nRan: make test\n", kind="verify",
                        by="verify-1-1")
        self.agents(self.finished("task-1"), self.row("verify-1-1", status="idle", state="blocked"))
        self.orders("MERGE: verified branches into main\n")
        events = self.events("close", str(task), env=dict(self.env, FAKE_CLAUDE_STOP_STOPS_ROW="1"))
        self.one(events, "merged")
        self.assertIn(["stop", "sess-verify-1-1"], self.calls("stop"))
        self.assertIn(["rm", "sess-verify-1-1"], self.calls("rm"))
        self.assertEqual(self.named(events, "kept"), [])
        self.assertFalse(os.path.isdir(self.wt_path("verify-1-1")))
        self.assertEqual([r for r in self.results(task) if r["status"] == "STOPPED"], [])

    def test_104_abandon_stops_a_live_verifier(self):
        task = self.running_task(attempt=3, sessions=[self.entry(1, 3), self.entry(1, 3, kind="verify")])
        self.worktree("task-1")
        self.agents(self.row("task-1", 3), self.row("verify-1-3", status="idle", state="blocked"))
        self.ok("abandon", str(task), "stuck", "--why", "tested")
        self.assertIn(["stop", "sess-task-1-3"], self.calls("stop"))
        self.assertIn(["stop", "sess-verify-1-3"], self.calls("stop"))
        filed = [r for r in self.results(task) if r["status"] == "ABANDONED"]
        self.assertEqual(len(filed), 1)
        self.assertIn("Session: sess-task-1-3", filed[0]["body"])

    # --- check-report and the Follow-ups counts (issue #69)

    def check_report(self, follow_ups):
        """Write a full report with this Follow-ups field and run check-report on it."""
        path = os.path.join(self.dir, "report.md")
        with open(path, "w") as fh:
            fh.write(f"Task: 1\nStatus: PASS\nSummary: it works\nBranch: worktree-task-1\nHead: {SHA_A}\nWorktree: w\nRan: make test: ok\n"
                     f"Files: None\nIssues: None\nDeviations: None\nFollow-ups: {follow_ups}\nCheckpoint: {CHECKPOINT}\n")
        return self.run_cmd("check-report", path)

    def test_120_check_report_refuses_a_verifier_status_that_disagrees_with_its_verdict(self):
        path = os.path.join(self.dir, "report.md")
        for status, verdict, ok in (("ISSUES", "artifact-verified", False), ("BLOCKED", "test-verified", False),
                                    ("ISSUES", "verify-failed", True)):
            with self.subTest(status=status, verdict=verdict):
                issues = "- blocking: a check fails" if status == "ISSUES" else "None"
                with open(path, "w") as fh:
                    fh.write(f"Task: 1\nStatus: {status}\nVerdict: {verdict}\nSummary: s\nHead: {SHA_A}\nIssues:\n{issues}\n"
                             f"Follow-ups: None\nCheckpoint: {CHECKPOINT}\n")
                out = self.run_cmd("check-report", path, "--verifier")
                if ok:
                    self.assertNotIn("needs `Verdict:", out.stderr)
                else:
                    self.assertEqual(out.returncode, 2, out.stdout)
                    self.assertIn(f"Status {status} needs `Verdict: ", out.stderr)

    def test_107_check_report_refuses_an_unlabelled_line(self):
        out = self.check_report("\ncaller: src/b.py: calls the old name\n- fix the README too\nBug: src/c.py: wrong")
        self.assertEqual((out.returncode, out.stdout), (2, ""))
        hint = ("start it with one of caller, doc, test, other, found, split, flake, decision, nonblocking, design, "
                "as `<label>: <path or question>: <why>`")
        self.assertEqual(out.stderr.splitlines(), [
            f"run.py: Follow-ups line with no label: `- fix the README too`; {hint}",
            f"run.py: Follow-ups line with no label: `Bug: src/c.py: wrong`; {hint}"])

    def test_check_report_refuses_a_summary_over_three_lines_or_2000_characters(self):
        body = (f"Task: 1\nStatus: PASS\n%sBranch: worktree-task-1\nHead: {SHA_A}\nWorktree: w\nRan: make test: ok\n"
                f"Files: None\nIssues: None\nDeviations: None\nFollow-ups: None\nCheckpoint: {CHECKPOINT}\n")
        path = os.path.join(self.dir, "report.md")
        for summary, ok in (("Summary: a\nb\nc\n", True), ("Summary: a\nb\nc\nd\n", False),
                            ("Summary: " + "x" * 2000 + "\n", True), ("Summary: " + "x" * 2001 + "\n", False),
                            ("Summary: a\nNotes: b\nAcceptance evidence: c\nNeeds CI: no\n", True)):
            with open(path, "w") as fh:
                fh.write(body % summary)
            out = self.run_cmd("check-report", path)
            self.assertEqual(out.returncode, 0 if ok else 2, (summary[:30], out.stderr))
            if not ok:
                self.assertIn("the `Summary:` has", out.stderr)

    def test_check_report_and_report_field_both_treat_a_fenced_summary_as_missing(self):
        body = (f"Task: 1\nStatus: PASS\nRan: x\n```\nSummary: from a log\n```\nBranch: worktree-task-1\nHead: {SHA_A}\n"
                f"Worktree: w\nFiles: None\nIssues: None\nDeviations: None\nFollow-ups: None\nCheckpoint: {CHECKPOINT}\n")
        path = os.path.join(self.dir, "report.md")
        with open(path, "w") as fh:
            fh.write(body)
        self.assertIn("needs a non-empty `Summary:` line", self.run_cmd("check-report", path).stderr)
        import report_summary
        import run as run_module
        self.assertEqual(run_module.report_field(body, "Summary"), "")
        self.assertEqual(report_summary.summarize("task", "PASS", body).split(" · ")[0], "✅ PASS")

    def test_107_check_report_names_a_missing_status_and_checkpoint(self):
        path = os.path.join(self.dir, "report.md")
        with open(path, "w") as fh:
            fh.write("Task: 1\nStatus: PASS | ISSUES | BLOCKED\nFollow-ups: None\n")
        out = self.run_cmd("check-report", path)
        self.assertEqual((out.returncode, out.stdout), (2, ""))
        self.assertEqual(out.stderr.splitlines(), ["run.py: no `Status:` line that says PASS, ISSUES or BLOCKED",
                                                   "run.py: no `Checkpoint:` line"])
        missing = self.run_cmd("check-report", os.path.join(self.dir, "nothing.md"))
        self.assertEqual(missing.returncode, 2)
        self.assertIn("run.py: cannot read ", missing.stderr)
        self.assertNotIn("Traceback", missing.stderr)

    def test_107_check_report_needs_no_config(self):
        empty = os.path.join(self.dir, "empty")  # not a repository, no .agentic-team.toml
        os.makedirs(empty)
        with open(os.path.join(empty, "report.md"), "w") as fh:
            fh.write(f"Task: 1\nStatus: ISSUES\nSummary: s\nAsked: #4\nFollow-ups: None\nCheckpoint: {CHECKPOINT}\n")
        out = self.run_cmd("check-report", os.path.join("empty", "report.md"), root=empty, tg=None)
        self.assertEqual((out.returncode, out.stdout, out.stderr), (0, "ok\n", ""))
        self.assertEqual(self.run_cmd("status", root=empty, tg=None).returncode, 2)  # a command that builds Run refuses

    def test_107_the_brief_names_check_report_with_the_report_file(self):
        task = self.add_task()
        report = self.section(self.brief(task), "REPORT")
        path = os.path.join(self.root, ".claude", "worktrees", "task-1", ".agentic-team", "report-task-1-1.md")
        command = (f'"{sys.executable}" "{RUN}" check-report "{path}" '
                   f'--mailbox "{self.inbox_file("1-1.ctx.json")}" --acceptance 1 --base {self.git("rev-parse", "HEAD")} --target "main" '
                   f'--proof-dir "{self.root}/.agentic-team/proof/task-1-1" --proof')  # 0.16.0: also its steers; 0.17.0: its evidence; 0.28.0: its base
        self.assertIn(f"\n`{command}`\n", report)
        self.assertLess(report.index("check-report"), report.index("report --status"))
        os.makedirs(os.path.dirname(path))
        with open(path, "w") as fh:
            fh.write(f"Task: 1\nStatus: PASS\nSummary: s\nProof:\n- cli: `make test`: ok\nEvidence: it is done -> make test: ok\n"
                     f"Follow-ups:\n- caller: src/b.py: calls it\nCheckpoint: {CHECKPOINT}\n")
        out = subprocess.run(["bash", "-c", command], capture_output=True, text=True, cwd=self.dir, env=self.env)
        self.assertEqual((out.returncode, out.stdout), (0, "ok\n"), out.stderr)
        with open(path, "w") as fh:
            fh.write(f"Task: 1\nStatus: PASS\nSummary: s\nFollow-ups:\n- fix the docs\nCheckpoint: {CHECKPOINT}\n")
        out = subprocess.run(["bash", "-c", command], capture_output=True, text=True, cwd=self.dir, env=self.env)
        self.assertEqual(out.returncode, 2)
        self.assertIn("`- fix the docs`", out.stderr)

    def evidence_report(self, status, evidence, after=""):
        path = os.path.join(self.dir, "report.md")
        with open(path, "w") as fh:
            fh.write(f"Task: 1\nStatus: {status}\nSummary: s\nRan: make test: ok\n{evidence}{after}Files: None\nFollow-ups: None\n"
                     f"Checkpoint: {CHECKPOINT}\n")
        return path

    def test_109_check_report_counts_evidence_lines_of_a_pass(self):
        problem = "run.py: PASS needs one `Evidence:` line per ACCEPTANCE line: found {}, ACCEPTANCE has 2\n"
        cases = {
            "two lines": ("PASS", "Evidence:\nfirst -> make test: ok\nsecond -> src/a.py:3\n", (0, "ok\n", "")),
            "one line": ("PASS", "Evidence: first -> make test: ok\n", (2, "", problem.format(1))),
            "none": ("PASS", "Evidence: None\n", (2, "", problem.format(0))),
            "no field": ("PASS", "", (2, "", problem.format(0))),
            "issues": ("ISSUES", "Asked: #4\n", (0, "ok\n", "")),
            "blocked": ("BLOCKED", "Evidence: None\nAsked: none: no ask is left\n", (0, "ok\n", "")),
        }
        for name, (status, evidence, expected) in cases.items():
            with self.subTest(name):
                out = self.run_cmd("check-report", self.evidence_report(status, evidence), "--acceptance", "2")
                self.assertEqual((out.returncode, out.stdout, out.stderr), expected)

    def test_109_evidence_starts_on_its_line_and_ends_at_the_next_field(self):
        def found(text):
            path = os.path.join(self.dir, "report.md")
            with open(path, "w") as fh:
                fh.write(f"Task: 1\nStatus: PASS\nSummary: s\n{text}Checkpoint: {CHECKPOINT}\n")
            out = self.run_cmd("check-report", path, "--acceptance", "99")
            return int(re.search(r"found (\d+),", out.stderr).group(1))
        self.assertEqual(found("Ran: make test\nOK\nEvidence: first -> ok\nsecond -> src/a.py:3\nFiles: a\n"), 2)
        self.assertEqual(found("Evidence: first -> ok\nFiles: a.txt\nb.txt\nIssues: None\n"), 1)
        self.assertEqual(found("Evidence:\n\n  - a -> b\n\nDeviations: None\n"), 1)
        self.assertEqual(found("Ran: x\nEvidence: None\nFiles: a\n"), 0)

    def test_107_status_counts_worker_follow_ups_by_label_and_the_mean_attempts(self):
        first = self.add_task("First", attempt=3)
        self.add_result(first, "ISSUES", "Task: 1\nStatus: ISSUES\nFollow-ups:\n- caller: src/b.py: calls the old name\n"
                        "- found: src/c.py: off by one\n- leftover process: pid 4242 port 8080\n", attempt=1)
        for status in ("DIED", "STOPPED", "BLOCKED"):  # the Manager's rows are not worker reports
            self.add_result(first, status, "Session: s\nFollow-ups: caller: not a report\n", attempt=2, by="manager")
        self.add_result(first, "PASS", "Task: 1\nStatus: PASS\nFollow-ups: None\n", attempt=3)
        self.add_result(first, "PASS", "Status: PASS\nVerdict: test-verified\nFollow-ups: decision: keep the name?\n"
                        "doc: README.md: a verifier line\n", kind="verify", attempt=3, by="verify-1-3")
        self.tg("done", str(first))
        second = self.add_task("Second", attempt=1)
        self.add_result(second, "PASS", "Task: 2\nStatus: PASS\nFollow-ups:\ncaller: src/d.py: calls it\nfix the docs\n")
        self.tg("done", str(second))
        third = self.running_task()  # not done: its report counts, its attempt does not
        self.add_result(third, "BLOCKED", "Task: 3\nStatus: BLOCKED\nFollow-ups: test: tests/test_d.py: needs a case\n")
        data = json.loads(self.ok("status", pre=["--json"]).stdout)
        self.assertEqual(data["follow_ups"], [{"Label": "caller", "Lines": 2}, {"Label": "test", "Lines": 1},
                                              {"Label": "found", "Lines": 1}, {"Label": "unlabelled", "Lines": 1}])
        self.assertEqual(data["attempts"], {"tasks": 2, "mean": 2.0})
        section = self.status_sections()["Follow-ups by label"]
        self.assertEqual(section.splitlines()[0], "Follow-ups by label (4)")
        for line in ("| caller | 2 |", "| test | 1 |", "| found | 1 |", "| unlabelled | 1 |",
                     "Attempts per task done in the period: mean 2.00 over 2 tasks."):
            self.assertIn(line, section)
        later = json.loads(self.ok("status", "--since", "2099-01-01", pre=["--json"]).stdout)
        self.assertEqual((later["follow_ups"], later["attempts"]), ([], {"tasks": 0, "mean": None}))
        self.assertIn("Attempts per task done in the period: no task done.",
                      self.status_sections("--since", "2099-01-01")["Follow-ups by label"])


class RoleTest(Base):
    """agentic-team 0.17.0: a task names a role (its `role` meta, else [roles] default); the role adds a method to the worker
    brief and review checks to the verifier brief, and supplies the task's default tier and verify kind."""

    def role_file(self, name, method="Method text of {name}.", review="Review text of {name}.", **front):
        """A project role file. `front` overrides the frontmatter keys (a value None leaves the key out); `method` or
        `review` None leaves the section out."""
        keys = {"fits": f"tasks for the {name} tests", "tier": None, "verify_kind": None, "skills": None, **front}
        lines = ["---"] + [f"{k}: {v}" for k, v in keys.items() if v is not None] + ["---", ""]
        if method is not None:
            lines += ["## Method", "", method.format(name=name), ""]
        if review is not None:
            lines += ["## Review", "", review.format(name=name), ""]
        folder = os.path.join(self.root, ".claude", "agentic-team", "roles")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"{name}.md")
        with open(path, "w") as fh:
            fh.write("\n".join(lines))
        return path

    def bg_flag(self, flag, call=-1):
        argv = self.calls("--bg")[call]
        return argv[argv.index(flag) + 1] if flag in argv else None

    def verify_text(self, task, *extra):
        self.add_result(task, "PASS", f"Task: {task}\nStatus: PASS\nHead: {SHA_A}\nFiles: out.txt\n")
        return self.ok("verify", str(task), "--dry-run", *extra).stdout

    def refused(self, *args, **kw):
        out = self.run_cmd(*args, **kw)
        self.assertEqual(out.returncode, 2, out.stderr)
        return out.stderr

    # --- the briefs

    # --- tier and verify kind

    def test_03_the_tier_comes_from_the_flag_then_the_meta_then_the_role(self):
        self.role_file("judge", tier="judgement", verify_kind="design-doc")
        cases = ((dict(role="judge"), (), "opus", "judgement", "role judge"),
                 (dict(role="judge", tier="mechanical"), (), "haiku", "mechanical", "meta"),
                 (dict(role="judge", tier="mechanical"), ("--tier", "implementation"), "sonnet", "implementation", "--tier"),
                 (dict(role="judge"), ("--tier", "mechanical"), "haiku", "mechanical", "--tier"),
                 (dict(), (), "sonnet", "implementation", "default"))
        for meta, flags, model, tier, source in cases:
            with self.subTest(meta=meta, flags=flags):
                self.fresh()
                self.role_file("judge", tier="judgement", verify_kind="design-doc")
                task = self.add_task(**meta)
                events = self.events("launch", str(task), *flags)
                self.assertEqual(self.bg_flag("--model"), model)
                detail = self.one(events, "launched")["detail"]
                self.assertIn(f"tier {tier} ({source})", detail)
                if meta.get("role") and source != "role judge":
                    self.assertIn("; role judge", detail)
                entry = self.meta(task)["sessions"][0]
                want = "design-doc" if meta.get("role") else "code"
                self.assertEqual((entry["role"], entry["tier"], entry["verify_kind"]),
                                 (meta.get("role"), tier, want))

    def test_03b_a_changed_or_deleted_role_file_fails_no_command_but_verify(self):
        path = self.role_file("judge", tier="judgement", verify_kind="design-doc")
        task = self.add_task(role="judge")
        self.ok("launch", str(task))
        wt, head = self.pass_report(task)
        self.add_result(task, "PASS", "Status: PASS\nVerdict: test-verified\n", kind="verify", by="verify-1-1")
        for damage in ("broken", "deleted"):
            with self.subTest(damage):
                if damage == "broken":
                    with open(path, "w") as fh:
                        fh.write("no frontmatter at all\n")
                else:
                    os.remove(path)
                for command in (("record",), ("status",)):
                    self.ok(*command)
                self.assertEqual(self.named(self.events("record"), "warn"), [])  # the stored values are used: nothing to warn about
                err = self.refused("verify", str(task), "--again")
                self.assertIn("no role named 'judge'" if damage == "deleted" else f"role file {path}: ", err)
                self.assertIn("available roles:", err)
        events = self.events("close", str(task))  # stored design-doc: test-verified does not close
        self.assertEqual(self.one(events, "verdict")["detail"], "test-verified; not closed")
        self.assertIn("design-doc", self.one(events, "verdict")["next"])
        self.assertEqual(self.named(events, "warn"), [])

    # --- lookup

    def test_06_an_unknown_role_refuses_launch_and_verify_and_only_warns_in_record(self):
        self.role_file("known")
        task = self.add_task(role="nosuch")
        err = self.refused("launch", str(task))
        self.assertIn("no role named 'nosuch'", err)
        self.assertIn("available roles: architect (plugin), known (project), product-manager (plugin), rebase (plugin), software-engineer (plugin), ux-designer (plugin)", err)
        self.assertEqual(self.calls("--bg"), [])
        running = self.running_task(role="nosuch")
        self.pass_report(running)
        err = self.refused("verify", str(running), "--dry-run")
        self.assertIn("no role named 'nosuch'", err)
        self.assertIn("available roles:", err)
        events = self.events("record")
        warns = [e for e in self.named(events, "warn") if e["task"] == running]
        self.assertEqual(len(warns), 1)
        self.assertIn("no role named 'nosuch'", warns[0]["detail"])
        self.assertIn("read as no role", warns[0]["detail"])

    def test_07_a_broken_role_file_is_refused_with_its_path_and_the_problem(self):
        cases = (("no fits", dict(fits=None), "no `fits` line"),
                 ("no method", dict(method=None), "no ## Method section"),
                 ("an empty method", dict(method="  "), "no ## Method section, or it is empty"),
                 ("a bad tier", dict(tier="poetry"), "no tier or models.overrides entry named 'poetry'"),
                 ("a tier with no model", dict(tier="verifier"), "tier 'verifier' has no model"),
                 ("a bad verify kind", dict(verify_kind="essay"), "verify_kind must be one of code, schema, design-doc"),
                 ("an unknown key", dict(color="blue"), "unknown key 'color'"),
                 ("skills without brackets", dict(skills="a:b"), "skills must be a list in brackets"),
                 ("an unclosed list", dict(skills="[a:b"), "a list has no closing ]"),
                 ("a bad skill name", dict(skills="[a:b, c d]"), "'c d' is not a skill name"),
                 ("text after a list", dict(skills="[a] b"), "text after the closing ]"))
        for label, front, problem in cases:
            with self.subTest(label):
                self.fresh()
                path = self.role_file("bad", **front)
                task = self.add_task(role="bad")
                err = self.refused("launch", str(task))
                self.assertIn(f"role file {path}: ", err)
                self.assertIn(problem, err)
                self.assertIn("available roles:", err)
                self.assertEqual(self.calls("--bg"), [])
                out = self.run_cmd("roles")
                self.assertEqual(out.returncode, 1, out.stderr)
                self.assertIn(f"role-broken: bad (project): {path}: ", out.stdout)
                self.assertIn(problem, out.stdout)
                self.assertIn("software-engineer (plugin)", out.stdout)  # the good roles are still listed
                rows = json.loads(self.run_cmd("roles", pre=["--json"]).stdout)
                self.assertIn(problem, next(r for r in rows if r["name"] == "bad")["error"])

    def test_07_a_file_with_no_frontmatter_and_a_bad_file_name_are_broken(self):
        folder = os.path.dirname(self.role_file("ok"))
        with open(os.path.join(folder, "plain.md"), "w") as fh:
            fh.write("## Method\n\ntext\n")
        with open(os.path.join(folder, "Bad Name.md"), "w") as fh:
            fh.write("---\nfits: x\n---\n\n## Method\n\ntext\n")
        out = self.run_cmd("roles")
        self.assertEqual(out.returncode, 1)
        self.assertIn("plain (project)", out.stdout)
        self.assertIn("must start with a --- line", out.stdout)
        self.assertIn("the file name must be lowercase letters, digits and -", out.stdout)
        self.assertIn("2 role files broken", out.stderr)

    def test_07_the_frontmatter_reads_colons_comments_and_blank_lines(self):
        self.role_file("tidy", fits="code: features, fixes   # a comment", tier="judgement  # why", skills="[a:b]   # two\n\n# note")
        row = next(r for r in json.loads(self.ok("roles", pre=["--json"]).stdout) if r["name"] == "tidy")
        self.assertEqual((row["fits"], row["tier"], row["skills"]), ("code: features, fixes", "judgement", ["a:b"]))

    # --- extends (#114)

    def test_07b_a_project_role_extends_the_shipped_role_of_its_own_name(self):
        path = self.role_file("software-engineer", fits=None, extends="software-engineer",
                              method="1. Paste the red line at base.\n2. Deflake: reproduce first.",
                              review="1. Mutation check: delete each new guard.")
        plugin = os.path.join(os.path.dirname(os.path.dirname(RUN)), "templates", "roles", "software-engineer.md")
        role = self.section(self.brief(self.add_task(role="software-engineer")), "ROLE")
        self.assertIn(f"Role: software-engineer ({path}, extends {plugin}).", role)
        self.assertIn("1. Read the code you will change", role)
        self.assertIn("12. Atomic commits;", role)
        self.assertTrue(role.endswith("a rerun finds nothing left.\n\n14. Paste the red line at base.\n15. Deflake: reproduce first."), role)
        review = self.section(self.verify_text(self.running_task(role="software-engineer")), "ROLE")
        self.assertIn("5. Leftovers: no debug output", review)
        self.assertTrue(review.endswith("8. Sweep: a sweep diff without its script or codemod is a miss.\n\n9. Mutation check: delete each new guard."), review)
        row = next(r for r in json.loads(self.ok("roles", pre=["--json"]).stdout) if r["name"] == "software-engineer")
        self.assertEqual((row["source"], row["tier"], row["verify_kind"], row["error"]),
                         ("project, extends plugin:software-engineer", "implementation", "code", None))
        self.assertTrue(row["fits"].startswith("code changes"))
        self.assertIn("role: software-engineer (project, extends plugin:software-engineer); fits: code changes",
                      self.ok("roles").stdout)

    def test_07b_a_broken_extends_is_refused(self):
        cases = (("an unknown parent", {}, dict(extends="nosuch"), "extends: no role named 'nosuch' to extend"),
                 ("its own name with no shipped file", {}, dict(extends="bad"), "extends: no role named 'bad' to extend"),
                 ("a parent that extends", dict(extends="architect"), dict(extends="mid"), "a role extends one level only"),
                 ("a broken parent", dict(fits=None), dict(extends="mid"), "the parent role file"),
                 ("a drop line", {}, dict(extends="mid", drop="[review 1]"), "unknown key 'drop'"),
                 ("a bad parent name", {}, dict(extends="Mid Role"), "'Mid Role' is not a role name"))
        for label, mid, front, problem in cases:
            with self.subTest(label):
                self.fresh()
                self.role_file("mid", **mid)
                path = self.role_file("bad", **front)
                err = self.refused("launch", str(self.add_task(role="bad")))
                self.assertIn(f"role file {path}: ", err)
                self.assertIn(problem, err)
                out = self.run_cmd("roles")
                self.assertEqual(out.returncode, 1, out.stderr)
                self.assertIn(problem, out.stdout)

    def test_07b_continuation_lines_stay_with_their_item_and_an_empty_skills_line_clears_the_parents(self):
        self.role_file("base", method="1. one\n   more of one\n\n2. two", skills="[a:b]")
        self.role_file("child", fits=None, extends="base", skills="[]", method="Lead of child.\n\n1. three")
        role = self.section(self.brief(self.add_task(role="child")), "ROLE")
        self.assertTrue(role.endswith("1. one\n   more of one\n2. two\n\nLead of child.\n\n3. three"), role)
        self.assertNotIn("Load these skills", role)

    def test_07b_the_size_warning_counts_the_merged_role(self):
        self.role_file("base", method=" ".join(["word"] * 400), review=None)
        self.role_file("child", fits=None, extends="base", method=" ".join(["word"] * 301), review=None)
        (warn,) = self.named(self.events("launch", str(self.add_task(role="child")), "--dry-run"), "warn")
        self.assertIn("is 701 words", warn["detail"])

    # --- [roles] default

    # --- size

    def test_09c_the_architect_role_has_the_lifecycle_rule_in_its_method_and_review(self):
        folder = os.path.join(os.path.dirname(HERE), "templates", "roles")
        with open(os.path.join(folder, "architect.md"), encoding="utf-8") as fh:
            method, review = fh.read().split("## Review")
        self.assertIn("stateDiagram-v2", method)
        self.assertIn("transition table", method)
        self.assertIn("stateDiagram-v2", review)

    def test_09d_the_worker_instructions_forbid_wait_loops_and_scratch_deletion(self):
        with open(os.path.join(os.path.dirname(HERE), "agents", "worker.md"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("**No wait loops.**", text)
        self.assertIn("`sleep`", text)
        flat = re.sub(r"\s+", " ", text)
        self.assertIn("Delete nothing you put there; `run` removes the folder with the worktree after the merge. The one "
                      "exception: a worker may delete a cache folder in its own worktree that its own run made. A verifier "
                      "deletes nothing at all.", flat)
        self.assertIn("unless the brief allows it, except the one exception in Scratch files", flat)
        self.assertNotIn("Leave what you put there", flat)  # one rule, not two readings
        self.assertIn("To wait for a service you started, use the tool's own wait option", flat)
        self.assertIn("readiness check that has its own timeout", flat)

    # --- the ask cap

    def test_12_the_ask_cap_takes_the_resolved_tier(self):
        self.role_file("sweeper", tier="mechanical")
        for meta, want in ((dict(role="sweeper"), 0), (dict(role="sweeper", asks=2), 2), (dict(role="sweeper", tier="judgement"), 3)):
            with self.subTest(meta=meta):
                self.fresh()
                self.role_file("sweeper", tier="mechanical")
                task = self.add_task(**meta)
                mailbox = self.section(self.brief(task), "MAILBOX")
                self.assertEqual("Ask. This task allows no asks." in mailbox, want == 0)
                self.ok("launch", str(task))
                with open(os.path.join(self.root, ".agentic-team", "inbox", f"{task}-1.ctx.json")) as fh:
                    self.assertEqual(json.load(fh)["asks_cap"], want)

    def test_12_asks_cap_is_given_the_tier(self):
        import run as runner
        fake = types.SimpleNamespace(config=config.load(self.root))
        self.assertEqual(runner.asks_cap(fake, {"meta": {}}, "mechanical"), 0)
        self.assertEqual(runner.asks_cap(fake, {"meta": {}}, "judgement"), 3)
        self.assertEqual(runner.asks_cap(fake, {"meta": {"asks": 1}}, "mechanical"), 1)


class Issue89Test(Base):
    """agentic-team 0.18.0: blocking findings, the path check, [scope] adjacent."""

    def report(self, status="PASS", **fields):
        path = os.path.join(self.dir, "report.md")
        text = {"Task": "1", "Status": status, "Summary": "the change works", "Ran": "make test: ok", "Evidence": "a -> make test: ok", "Files": "None",
                "Issues": "None", "Deviations": "None", "Follow-ups": "None", "Checkpoint": CHECKPOINT, **fields}
        with open(path, "w") as fh:
            fh.write("".join(f"{k}: {v}\n" for k, v in text.items() if v is not None))
        return path

    def verify_text(self, task):
        self.add_result(task, "PASS", f"Task: {task}\nStatus: PASS\nHead: {SHA_A}\nFiles: out.txt\n")
        return self.ok("verify", str(task), "--dry-run").stdout

    def check(self, path, *flags):
        out = self.run_cmd("check-report", path, *flags)
        return out.returncode, out.stdout, out.stderr

    # --- verifier reports

    def test_verifier_issues_status_needs_a_blocking_line(self):
        code, out, err = self.check(self.report("ISSUES", Issues="None"), "--verifier")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("Status ISSUES needs at least one `blocking:` line under `Issues:`", err)
        self.assertEqual(self.check(self.report("ISSUES", Issues=None), "--verifier")[0], 2)

    def test_verifier_with_only_nonblocking_findings_reports_pass(self):
        follow = "nonblocking: docs/a.md: wrong count: the corrected number changes no conclusion"
        self.assertEqual(self.check(self.report("PASS", **{"Follow-ups": follow}), "--verifier"), (0, "ok\n", ""))
        code, _, err = self.check(self.report("PASS", Issues="blocking: a defect"), "--verifier")
        self.assertEqual(code, 2)
        self.assertIn("a PASS report has no blocking finding", err)

    def test_every_issues_block_of_a_verifier_report_is_read(self):
        import run as runner
        body = ("Task: 1\nStatus: ISSUES\nVerdict: verify-failed\nIssues: blocking: src/a.py:1: one\n"
                "Issues: blocking: src/b.py:2: two\nFollow-ups: None\nCheckpoint: x\n")
        self.assertEqual(runner.issue_lines(body), ["blocking: src/a.py:1: one", "blocking: src/b.py:2: two"])
        mixed = ("Status: ISSUES\nIssues:\n- blocking: one\nFiles: None\nIssues: None\nIssues: blocking: two\n"
                 "Checkpoint: x\n")
        self.assertEqual(runner.issue_lines(mixed), ["blocking: one", "blocking: two"])
        self.assertEqual(runner.report_field(body, "Issues").splitlines(), ["blocking: src/a.py:1: one", "blocking: src/b.py:2: two"])
        self.assertEqual(runner.report_field(body, "Ran"), "")

    def test_a_verifier_report_with_two_issues_blocks_warns_and_stays_valid(self):
        path = os.path.join(self.dir, "report.md")
        with open(path, "w") as fh:
            fh.write(f"Task: 1\nStatus: ISSUES\nVerdict: verify-failed\nSummary: s\nIssues: blocking: one\nIssues: blocking: two\n"
                     f"Follow-ups: None\nCheckpoint: {CHECKPOINT}\n")
        code, out, err = self.check(path, "--verifier")
        self.assertEqual((code, out), (0, "ok\n"))
        self.assertIn("warning: the report has more than one `Issues:` field; write a single `Issues:` field, one finding per line", err)
        self.assertNotIn("warning", self.check(self.report("ISSUES", Issues="\nblocking: one\nblocking: two"), "--verifier")[2])

    # --- [report] require_ran

    def test_check_report_names_the_required_ran_lines_a_pass_report_lacks(self):
        ran = "\n`make test`: ok\nreuse: searched src/: nothing to reuse"
        flags = ("--require-ran", "reuse:", "--require-ran", "mutation:")
        code, out, err = self.check(self.report(Ran=ran), *flags)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("missing: `mutation:`", err)
        self.assertNotIn("missing: `reuse:`", err)
        self.assertEqual(self.check(self.report(Ran=ran + "\n- mutation: deleted the guard, test_x failed"), *flags),
                         (0, "ok\n", ""))
        self.assertEqual(self.check(self.report("ISSUES", Ran=ran, Asked="none: the timebox ran out"), *flags)[0], 0)
        self.assertEqual(self.check(self.report(Ran=ran)), (0, "ok\n", ""))  # no [report] require_ran: as before

    # --- [report] checks

    def test_check_report_runs_the_check_commands_before_it_accepts_a_pass(self):
        marker = os.path.join(self.dir, "ran")
        ok = f"echo run >> {shlex.quote(marker)}"
        self.assertEqual(self.check(self.report(), f"--check={ok}", "--check=true"), (0, "ok\n", ""))
        with open(marker) as fh:
            self.assertEqual(fh.read(), "run\n")
        failing = "echo one; echo two; echo 'bad ref docs/a.md:3' >&2; exit 3"
        code, out, err = self.check(self.report(), "--check=true", f"--check={failing}", f"--check={ok}")
        self.assertEqual((code, out), (2, ""))
        self.assertIn(f"report check `{failing}` exited 3", err)
        self.assertIn("bad ref docs/a.md:3", err)
        self.assertIn("two", err)
        with open(marker) as fh:
            self.assertEqual(fh.read(), "run\n")  # a failing check stops the later ones
        long = "for i in $(seq 1 50); do echo line$i; done; exit 1"
        err = self.check(self.report(), f"--check={long}")[2]
        self.assertIn("line50", err)
        self.assertIn("line31", err)
        self.assertNotIn("line30\n", err)

    def test_a_check_that_runs_too_long_is_refused_with_its_command(self):
        code, _, err = self.check(self.report(), "--check=sleep 30", "--check-timeout", "1")
        self.assertEqual(code, 2)
        self.assertIn("report check `sleep 30` timed out after 1 seconds", err)

    # --- cost defaults

    def verifier_model_of(self, config_text="", **meta):
        self.fresh()
        self.write_config(config_text)
        task = self.running_task(**meta)
        self.add_result(task, "PASS", f"Task: {task}\nStatus: PASS\nHead: {self.git('rev-parse', 'HEAD')}\n")
        return re.search(r"--model (\S+)", self.run_cmd("verify", str(task), "--dry-run").stderr).group(1)

    def test_the_verifier_model_comes_from_verifier_by_tier_then_verifier(self):
        by_tier = ('[models]\nverifier = "haiku"\n[models.verifier_by_tier]\nimplementation = "sonnet"\n'
                   'judgement = "opus"\n"data migration" = "fable"\n[models.overrides]\n'
                   '"data migration" = "opus"\n')
        for name, config_text, meta, want in (
                ("a tier of the table", by_tier, {}, "sonnet"),
                ("another tier of the table", by_tier, {"tier": "judgement"}, "opus"),
                ("an override key of the table", by_tier, {"tier": "data migration"}, "fable"),
                ("a tier the table lacks falls back to verifier", by_tier, {"tier": "mechanical"}, "haiku"),
                ("no table: verifier", '[models]\nverifier = "haiku"\n', {}, "haiku"),
                ("neither: the model that differs from the worker's", "", {"model": "opus"}, "sonnet"),
                ("neither, the worker on sonnet", "", {"model": "sonnet"}, "opus")):
            with self.subTest(name):
                self.assertEqual(self.verifier_model_of(config_text, **meta), want)

    def test_the_model_flag_beats_verifier_by_tier(self):
        self.write_config('[models.verifier_by_tier]\nimplementation = "sonnet"\n')
        task = self.running_task()
        self.add_result(task, "PASS", f"Task: {task}\nStatus: PASS\nHead: {self.git('rev-parse', 'HEAD')}\n")
        self.assertIn("--model haiku", self.run_cmd("verify", str(task), "--dry-run", "--model", "haiku").stderr)

    def test_status_shows_no_cost_and_status_json_names_no_money(self):
        task = self.running_task(sessions=[])
        self.record_sessions(task, {**self.entry(task, 1), "model": "sonnet", "usage": {"out": 9, "in": 9, "cache_read": 9, "cache_write": 9}})
        self.assertTrue(self.status_sections()["In flight"].splitlines()[2].rstrip().endswith("| Checkpoint |"))
        self.assertNotIn("$", self.ok("status").stdout + self.ok("status", pre=["--json"]).stdout)

    # --- check-report: a clean tree, a hanging child, signals

    def clean_repo(self):
        repo = os.path.join(self.dir, "chk")
        os.makedirs(repo)
        self.git("init", "-q", "-b", "main", cwd=repo)
        for key, value in (("user.name", "t"), ("user.email", "t@example.com"), ("commit.gpgsign", "false")):
            self.git("config", key, value, cwd=repo)
        self.commit_file("a.txt", "a\n", cwd=repo)
        return repo

    def at(self, repo, path, *flags, timeout=60):
        out = subprocess.run([sys.executable, RUN, "check-report", path, *flags], capture_output=True, text=True, cwd=repo,
                             timeout=timeout)
        return out.returncode, out.stdout, out.stderr

    def test_check_report_refuses_a_pass_on_a_dirty_tree_before_it_runs_the_checks(self):
        repo = self.clean_repo()
        marker = os.path.join(self.dir, "ran")
        check = f"--check=echo run >> {shlex.quote(marker)}"
        with open(os.path.join(repo, "a.txt"), "w") as fh:
            fh.write("changed\n")
        with open(os.path.join(repo, "new.txt"), "w") as fh:
            fh.write("new\n")
        code, out, err = self.at(repo, self.report(), check)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("the worktree has uncommitted changes (a.txt, new.txt)", err)
        self.assertIn("commit them", err)
        self.assertFalse(os.path.exists(marker))
        self.assertEqual(self.at(repo, self.report("ISSUES", Asked="none: x"), check)[0], 0)  # only a worker PASS is held
        self.git("add", "-A", cwd=repo)
        self.git("commit", "-q", "-m", "all", cwd=repo)
        self.assertEqual(self.at(repo, self.report(), check), (0, "ok\n", ""))
        self.assertTrue(os.path.exists(marker))

    def test_check_report_names_the_files_that_a_check_leaves_behind(self):
        repo = self.clean_repo()
        code, out, err = self.at(repo, self.report(), "--check=echo x > leftover.txt; echo y > other.txt")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("report check `echo x > leftover.txt; echo y > other.txt` left files behind in the worktree "
                      "(leftover.txt, other.txt)", err)
        os.remove(os.path.join(repo, "leftover.txt"))
        os.remove(os.path.join(repo, "other.txt"))
        self.commit_file(".gitignore", "build.out\n", cwd=repo)  # an ignored file is not a leftover
        self.assertEqual(self.at(repo, self.report(), "--check=echo x > build.out"), (0, "ok\n", ""))

    def grandchild_check(self, pidfile, sleeper="exec sleep 60"):
        script = ("import subprocess, time\n"
                  f"subprocess.Popen(['/bin/sh', '-c', 'echo $$ > {pidfile}; {sleeper}'], start_new_session=True)\n"
                  "time.sleep(60)\n")
        return f"{shlex.quote(sys.executable)} -c {shlex.quote(script)}"

    def assert_gone(self, pidfile):
        with open(pidfile) as fh:
            pid = int(fh.read())
        try:
            for _ in range(50):
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    return
                time.sleep(0.1)
            self.fail(f"process {pid} of the check is still alive")
        finally:
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGKILL)

    def test_a_timed_out_check_does_not_hang_on_a_child_that_holds_its_output(self):
        repo = self.clean_repo()
        pidfile = os.path.join(self.dir, "grandchild.pid")
        started = time.time()
        code, _, err = self.at(repo, self.report(), f"--check={self.grandchild_check(pidfile)}", "--check-timeout", "2",
                               timeout=30)
        self.assertEqual(code, 2)
        self.assertIn("timed out after 2 seconds", err)
        self.assertLess(time.time() - started, 2 + 8)  # the child ran setsid and holds the output: no pipe waits for it
        self.assert_gone(pidfile)  # the setsid child is killed too: no orphan

    def test_a_signal_kills_the_check_and_what_it_started(self):
        repo = self.clean_repo()
        pidfile = os.path.join(self.dir, "grandchild.pid")
        for signum, want in ((signal.SIGTERM, 128 + signal.SIGTERM), (signal.SIGINT, None)):
            with self.subTest(signum):
                with contextlib.suppress(OSError):
                    os.remove(pidfile)
                proc = subprocess.Popen([sys.executable, RUN, "check-report", self.report(),
                                         f"--check={self.grandchild_check(pidfile)}", "--check-timeout", "120"],
                                        cwd=repo, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                try:
                    for _ in range(100):
                        if os.path.exists(pidfile) and os.path.getsize(pidfile):
                            break
                        time.sleep(0.1)
                    time.sleep(0.3)
                    proc.send_signal(signum)
                    proc.communicate(timeout=20)
                finally:
                    if proc.poll() is None:
                        proc.kill()
                if want is not None:
                    self.assertEqual(proc.returncode, want)
                self.assertNotEqual(proc.returncode, 0)
                self.assert_gone(pidfile)

    # --- record runs the checks of a worker PASS

    def checked_task(self, check, **config_extra):
        self.write_config(f'[report]\nchecks = [{json.dumps(check)}]\n')
        task = self.running_task()
        wt, head = self.pass_report(task)
        return task, wt, head

    def test_record_files_issues_for_a_pass_whose_checks_fail_at_the_reported_head(self):
        task, wt, head = self.checked_task("grep -q nope out.txt")
        events = self.events("record")
        failed = self.one(events, "checks-failed")
        self.assertIn(f"result #1 said PASS, but the report checks fail at {head[:7]}; filed ISSUES", failed["detail"])
        arrived = self.one(events, "arrived")
        self.assertTrue(arrived["detail"].startswith("ISSUES by manager"), arrived)
        self.assertIn("fix round:", arrived["next"])
        rows = self.results(task)
        self.assertEqual([(r["status"], r["author"]) for r in rows], [("PASS", "worker"), ("ISSUES", "manager")])
        body = rows[-1]["body"]
        self.assertIn("Status: ISSUES\nAsked: none: filed by run.py record, not by the worker\nIssues: blocking: record ran "
                      f"the [report] checks at {head[:7]} and refused the PASS: report check `grep -q nope out.txt` exited 1", body)
        self.assertIn(f"Head: {head}", body)
        self.assertEqual(self.git("status", "--porcelain", cwd=wt), "")
        again = self.events("record")  # the ISSUES row is the newest: it is not checked or filed twice
        self.assertEqual(self.named(again, "checks-failed"), [])
        self.assertEqual(len(self.results(task)), 2)

    def test_record_checks_a_passing_pass_once(self):
        log = os.path.join(self.dir, "check.log")
        task, wt, head = self.checked_task(f"grep -q x out.txt && echo run >> {shlex.quote(log)}")
        first = self.events("record")
        self.assertEqual(self.named(first, "checks-failed"), [])
        self.assertEqual(self.one(first, "arrived")["detail"], "PASS by worker (result #1)")
        self.events("record")
        with open(log) as fh:
            self.assertEqual(fh.read(), "run\n")
        self.assertEqual(len(self.results(task)), 1)

    def test_record_refuses_a_pass_whose_worktree_is_dirty_or_whose_check_leaves_files(self):
        task, wt, head = self.checked_task("echo x > leftover.txt")
        failed = self.one(self.events("record"), "checks-failed")
        self.assertIn("filed ISSUES", failed["detail"])
        self.assertIn("left files behind in the worktree (leftover.txt)", self.results(task)[-1]["body"])
        os.remove(os.path.join(wt, "leftover.txt"))
        self.fresh()
        self.write_config('[report]\nchecks = ["true"]\n')
        task = self.running_task()
        wt, head = self.pass_report(task)
        with open(os.path.join(wt, "dirty.txt"), "w") as fh:
            fh.write("d\n")
        self.one(self.events("record"), "checks-failed")
        self.assertIn("the worktree has uncommitted changes (dirty.txt)", self.results(task)[-1]["body"])

    def test_record_skips_the_checks_when_the_worktree_is_not_at_the_reported_head(self):
        task, wt, head = self.checked_task("exit 1")
        self.wt_commit(wt, "later.txt")
        events = self.events("record")
        self.assertIn("the task worktree is not at the reported Head", self.one(events, "checks-skipped")["detail"])
        self.assertEqual(self.named(events, "checks-failed"), [])
        self.assertEqual(len(self.results(task)), 1)

    # --- Files: against git

    def in_repo(self, path, *flags):
        out = subprocess.run([sys.executable, RUN, "check-report", path, *flags], capture_output=True, text=True, cwd=self.root)
        return out.returncode, out.stdout, out.stderr

    def test_check_report_refuses_a_pass_whose_files_leave_out_a_changed_file(self):
        with open(os.path.join(self.root, "old.txt"), "w") as fh:
            fh.write("old\n")
        with open(os.path.join(self.root, "moved.txt"), "w") as fh:
            fh.write("a long line to be detected as a rename\n" * 5)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "setup")
        base = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "-b", "task")
        os.makedirs(os.path.join(self.root, "src"))
        self.commit_file("src/new.py", "x\n")
        os.remove(os.path.join(self.root, "old.txt"))
        self.git("mv", "moved.txt", "renamed.txt")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "own")
        self.git("checkout", "-q", "main")  # the target moves on: its file is not the task's own
        self.commit_file("target.txt", "t\n")
        self.git("checkout", "-q", "task")
        flags = ("--base", "main")
        code, out, err = self.in_repo(self.report(Files="`src/new.py`"), *flags)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("`Files:` leaves out 2 files that this task changed", err)
        self.assertIn("`old.txt`", err)
        self.assertIn("`renamed.txt`", err)
        self.assertNotIn("`moved.txt`", err)  # a rename counts as its new path
        self.assertNotIn("target.txt", err)
        self.assertNotIn("src/new.py`,", err)
        good = self.report(Files="`src/new.py` (new)\n- `old.txt` (deleted)\n- renamed.txt (from moved.txt)")
        self.assertEqual(self.in_repo(good, *flags), (0, "ok\n", ""))
        self.assertEqual(self.in_repo(self.report("ISSUES", Files="None", Asked="none: the timebox ran out"), *flags)[0], 0)
        self.assertEqual(self.in_repo(self.report(Files="None")), (0, "ok\n", ""))  # no --base: no check
        self.assertEqual(self.in_repo(self.report(Files="None"), "--base", "no-such-ref")[0], 0)  # git cannot say: no check
        self.assertEqual(base, self.git("merge-base", "task", "main"))

    def test_a_directory_covers_its_files_only_over_twenty_changed_files(self):
        self.git("checkout", "-q", "-b", "task")
        os.makedirs(os.path.join(self.root, "pkg"))
        os.makedirs(os.path.join(self.root, "other"))
        for i in range(3):
            self.commit_file(f"pkg/f{i}.py", "x\n")
        code, _, err = self.in_repo(self.report(Files="`pkg/`"), "--base", "main")
        self.assertEqual(code, 2)
        self.assertIn("leaves out 3 files", err)
        for i in range(3, 21):
            self.commit_file(f"pkg/f{i}.py", "x\n")
        self.assertEqual(self.in_repo(self.report(Files="`pkg/` (21 files)"), "--base", "main"), (0, "ok\n", ""))
        self.assertEqual(self.in_repo(self.report(Files="pkg/**"), "--base", "main"), (0, "ok\n", ""))
        self.commit_file("other/x.py", "x\n")
        code, _, err = self.in_repo(self.report(Files="`pkg/`"), "--base", "main")
        self.assertEqual(code, 2)
        self.assertIn("`other/x.py`", err)

    def test_the_files_check_goes_from_the_merge_base_with_the_target(self):
        base = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "-b", "task")
        os.makedirs(os.path.join(self.root, "src"))
        self.commit_file("src/own.py", "x\n")
        self.git("checkout", "-q", "main")
        self.commit_file("target.txt", "t\n")
        self.git("checkout", "-q", "task")
        self.git("rebase", "-q", "main")  # close's catch-up: base is an ancestor of HEAD, and the target's file came with the rebase
        flags = ("--base", base, "--target", "main")
        self.assertEqual(self.in_repo(self.report(Files="`src/own.py`"), *flags), (0, "ok\n", ""))
        code, _, err = self.in_repo(self.report(Files="`src/own.py`"), "--base", base)  # without --target: the old start
        self.assertEqual(code, 2)
        self.assertIn("`target.txt`", err)
        self.assertEqual(self.in_repo(self.report(Files="None"), *flags)[0], 2)

    def test_the_files_check_after_a_restack_and_for_an_unmerged_stacked_base(self):
        self.git("checkout", "-q", "-b", "dep")
        self.commit_file("dep.txt", "d\n")
        dep = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "-b", "task")
        os.makedirs(os.path.join(self.root, "src"))
        self.commit_file("src/own.py", "x\n")
        flags = ("--base", dep, "--target", "main")  # the base is unmerged: it is newer than the merge base with main
        self.assertEqual(self.in_repo(self.report(Files="`src/own.py`"), *flags), (0, "ok\n", ""))
        self.git("checkout", "-q", "main")  # dep lands under another SHA, and the target moves on
        self.commit_file("target.txt", "t\n")
        self.git("cherry-pick", dep)
        self.git("checkout", "-q", "task")
        self.git("rebase", "-q", "--onto", "main", "dep")  # the restack: the old base is no ancestor of HEAD any more
        self.assertNotEqual(self.git("merge-base", dep, "HEAD"), dep)
        self.assertEqual(self.in_repo(self.report(Files="`src/own.py`"), *flags), (0, "ok\n", ""))
        code, _, err = self.in_repo(self.report(Files="None"), *flags)
        self.assertEqual(code, 2)
        self.assertIn("leaves out 1 file that this task changed", err)
        self.assertNotIn("dep.txt", err)
        self.assertNotIn("target.txt", err)

    def test_the_directory_hint_is_named_only_over_twenty_changed_files(self):
        import run as runner
        few = runner.files_problems("Files: None\n", ["a.py"])
        self.assertNotIn("name a directory", few[0])
        many = runner.files_problems("Files: None\n", [f"d/f{i}.py" for i in range(21)])
        self.assertIn("name a directory such as `src/` (more than 20 files changed)", many[0])

    def test_only_the_first_files_field_and_adjacent_repeats_count(self):
        import run as runner
        report = "Files: `a.py`\nDeviations: none\nFiles: `b.py`\nCheckpoint: x\n"  # a Files line after other fields is text
        self.assertEqual(runner.report_field(report, "Files"), "`a.py`")
        self.assertEqual(len(runner.files_problems(report, ["b.py"])), 1)  # b.py is named only in the stray line
        issues = "Issues: blocking: one\nIssues: blocking: two\nFollow-ups: None\nIssues: blocking: stray\n"
        self.assertEqual(runner.report_field(issues, "Issues"), "blocking: one\nblocking: two")
        inside = "Files: `a.py`\nDeviations: moved things\nFiles: `b.py` is also mentioned\nFollow-ups: None\n"
        self.assertEqual(runner.report_field(inside, "Files"), "`a.py`")

    def test_asked_takes_the_first_asked_field(self):
        import run as runner
        self.assertEqual(runner.asked_problems("Asked: #12\nAsked: junk\n", "ISSUES"), [])
        self.assertEqual(len(runner.asked_problems("Asked: junk\nAsked: #12\n", "ISSUES")), 1)

    # --- the path check

    def test_the_path_check_refuses_a_missing_path_and_names_token_and_line(self):
        os.makedirs(os.path.join(self.dir, "src"))
        for name in ("a.py", "README.md"):
            with open(os.path.join(self.dir, name), "w") as fh:
                fh.write("x\n")
        with open(os.path.join(self.dir, "src", "b.py"), "w") as fh:
            fh.write("x\n")
        good = self.report(Files="`README.md`, `src/`", Evidence="\nfirst -> `a.py:3`\nsecond -> `src/b.py:2-9`",
                           Ran="`make test`: ok\n`python3 a.py`: ok")
        self.assertEqual(self.check(good), (0, "ok\n", ""))
        bad = self.report(Files="`src/missing.py`", Evidence="first -> `docs/gone.md:4`", Ran="`tests/test_x.py`: ok")
        code, out, err = self.check(bad)
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err.splitlines(), [
            "run.py: `src/missing.py` under Files is not a path in this worktree (line: `src/missing.py`); correct "
            "the path, or say on that line that it was deleted or removed",
            "run.py: `docs/gone.md:4` under Evidence is not a path in this worktree (line: first -> `docs/gone.md:4`); "
            "correct the path, or say on that line that it was deleted or removed",
            "run.py: `tests/test_x.py` under Ran is not a path in this worktree (line: `tests/test_x.py`: ok); "
            "correct the path, or say on that line that it was deleted or removed"])

    def test_the_path_check_skips_what_is_not_a_repository_path(self):
        tokens = ["make test", "src/<name>.py", "tests/*.py", "$HOME/x.py", "{a,b}/c.py", "https://x.io/a/b.html",
                  "--flag=a/b", "/etc/hosts", "~/notes.md", "os.path", "True", "v1.2", "node_modules/.bin/x y",
                  "yes/no|maybe"]
        report = self.report(Ran="\n".join(f"`{t}`: ok" for t in tokens))
        self.assertEqual(self.check(report), (0, "ok\n", ""))

    def test_the_path_check_exempts_a_deleted_line_and_a_blocked_report(self):
        report = self.report(Files="`old/gone.py` (deleted)\n`old/other.py` removed in this task")
        self.assertEqual(self.check(report), (0, "ok\n", ""))
        self.assertEqual(self.check(self.report("BLOCKED", Files="`no/such.py`", Asked="#4")), (0, "ok\n", ""))

    def test_the_path_check_looks_up_an_absolute_path_inside_the_worktree(self):
        inside = os.path.join(self.dir, "missing", "x.py")
        code, _, err = self.check(self.report(Files=f"`{inside}`"))
        self.assertEqual(code, 2)
        self.assertIn(f"`{inside}` under Files", err)

    def check_in(self, cwd, path):
        out = subprocess.run([sys.executable, RUN, "check-report", path], capture_output=True, text=True, cwd=cwd)
        return out.returncode, out.stderr

    def test_the_path_check_accepts_a_missing_path_that_git_ignores(self):
        repo = os.path.join(self.dir, "wt")
        os.makedirs(repo)
        subprocess.run(["git", "init", "-q", repo], check=True)
        with open(os.path.join(repo, ".gitignore"), "w") as fh:
            fh.write("/.agentic-team/shots/\n")
        self.assertEqual(self.check_in(repo, self.report(Files="`.agentic-team/shots/a.png`")), (0, ""))
        code, err = self.check_in(repo, self.report(Files="`src/missing.py`"))
        self.assertEqual(code, 2)
        self.assertIn("`src/missing.py` under Files", err)

    def test_the_path_check_skips_a_path_with_a_parent_segment(self):
        self.assertEqual(self.check(self.report(Files="`../x.py`, `a/../b.py`")), (0, "ok\n", ""))

    def test_the_path_check_without_a_repository_still_refuses_a_missing_path(self):
        code, _, err = self.check(self.report(Files="`src/missing.py`"))
        self.assertEqual(code, 2)
        self.assertIn("`src/missing.py` under Files", err)

    # --- [scope] adjacent

    def test_an_unknown_adjacent_kind_is_refused_naming_the_kinds(self):
        self.write_config('[scope]\nadjacent = ["lower-ratchet", "lower-ratchett"]\n')
        out = self.run_cmd("status")
        self.assertEqual(out.returncode, 2)
        self.assertIn('scope.adjacent: "lower-ratchett" is not an adjacent-change kind; the kinds are lower-ratchet, '
                      "stale-exemption, own-lint, own-dependents, own-registry, convention-place, moved-path "
                      "(did you mean lower-ratchet?)", out.stderr)


class ProofTest(Base):
    """agentic-team 0.38.0: the `Proof:` field of a worker report (check-report --proof, --proof-dir), the brief, the verdict comment."""

    def report(self, status="PASS", proof="", **fields):
        path = os.path.join(self.dir, "report.md")
        text = {"Task": "1", "Status": status, "Summary": "the change works", "Ran": "make test: ok", "Evidence": "a -> make test: ok",
                "Files": "None", "Issues": "None", "Deviations": "None", "Follow-ups": "None", "Checkpoint": CHECKPOINT, **fields}
        with open(path, "w") as fh:
            fh.write("".join(f"{k}: {v}\n" for k, v in text.items() if v is not None))
            if proof is not None:
                fh.write(f"Proof:{proof}\n")
        return path

    def check(self, path, *flags, cwd=None):
        out = subprocess.run([sys.executable, RUN, "check-report", path, *flags], capture_output=True, text=True, cwd=cwd or self.dir)
        return out.returncode, out.stdout, out.stderr

    def folder(self):
        folder = os.path.join(self.dir, "proof", "task-1-1")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "a.png"), "w") as fh:
            fh.write("png")
        return folder

    TEST = "- test: `tests/test_a.py::test_x`: red at base (AssertionError), green at head (1 passed)"

    def test_the_count_is_one_to_three_lines_with_proof_required(self):
        folder = self.folder()
        flags = ("--proof", "--proof-dir", folder)
        line = "- cli: `tool --check`: exits 3"
        for count, want in ((0, 2), (1, 0), (3, 0), (4, 2)):
            with self.subTest(count):
                body = "\n" + "\n".join([line] * count) if count else ""
                code, _, err = self.check(self.report(proof=body), *flags)
                self.assertEqual(code, want, err)
                if want:
                    self.assertIn("needs 1 to 3 `Proof:` lines", err)
        self.assertEqual(self.check(self.report(proof=" None"), *flags)[0], 2)

    def test_without_proof_a_missing_field_passes_and_a_malformed_one_is_refused(self):
        self.assertEqual(self.check(self.report(proof=None)), (0, "ok\n", ""))
        self.assertEqual(self.check(self.report(proof="\n" + "\n".join([self.TEST] * 4))), (0, "ok\n", ""))
        code, _, err = self.check(self.report(proof="\n- the tests pass"))
        self.assertEqual(code, 2)
        self.assertIn("Proof line with no kind: `the tests pass`", err)

    def test_an_unknown_kind_and_a_test_without_red_and_green_are_refused(self):
        code, _, err = self.check(self.report(proof="\n- screenshot: `a.png`: shows it"))
        self.assertEqual(code, 2)
        self.assertIn("Proof line with no kind", err)
        for text in ("- test: `tests/test_a.py::test_x`: green at head", "- test: `tests/test_a.py::test_x`: red at base"):
            code, _, err = self.check(self.report(proof="\n" + text), "--proof")
            self.assertEqual(code, 2)
            self.assertIn("a test proof shows the red run at base and the green run at head", err)
        self.assertEqual(self.check(self.report(proof="\n- TEST: x"), "--proof")[0], 2)
        self.assertEqual(self.check(self.report(proof="\n" + self.TEST.replace("test:", "test:", 1).replace("red", "RED")), "--proof")[0], 0)

    def test_a_relative_path_must_exist_in_the_worktree(self):
        repo = os.path.join(self.dir, "wt")
        os.makedirs(repo)
        code, _, err = self.check(self.report(proof="\n- shot: `docs/missing.png`: the banner"), "--proof", cwd=repo)
        self.assertEqual(code, 2)
        self.assertIn("`docs/missing.png` under Proof is not a path in this worktree", err)
        os.makedirs(os.path.join(repo, "docs"))
        with open(os.path.join(repo, "docs", "there.png"), "w") as fh:
            fh.write("x")
        self.assertEqual(self.check(self.report(proof="\n- shot: `docs/there.png`: the banner"), "--proof", cwd=repo)[0], 0)

    def test_an_absolute_path_must_be_a_file_under_the_proof_folder(self):
        folder = self.folder()
        flags = ("--proof", "--proof-dir", folder)
        self.assertEqual(self.check(self.report(proof=f"\n- shot: `{folder}/a.png`: the banner"), *flags), (0, "ok\n", ""))
        code, _, err = self.check(self.report(proof=f"\n- shot: `{folder}/gone.png`: the banner"), *flags)
        self.assertEqual(code, 2)
        self.assertIn("does not exist", err)
        outside = os.path.join(self.dir, "other.png")
        with open(outside, "w") as fh:
            fh.write("x")
        code, _, err = self.check(self.report(proof=f"\n- shot: `{outside}`: the banner"), *flags)
        self.assertEqual(code, 2)
        self.assertIn("is absolute and not under the proof folder", err)
        self.assertEqual(self.check(self.report(proof=f"\n- shot: `{folder}/../task-1-1/../../other.png`: x"), *flags)[0], 2)
        # a brief of 0.37.0 names no proof folder: an absolute path is then not judged
        self.assertEqual(self.check(self.report(proof=f"\n- shot: `{outside}`: x"), "--proof")[0], 0)
        self.assertEqual(self.check(self.report(proof=f"\n- shot: `{outside}`: x"))[0], 0)

    def test_only_https_urls_pass(self):
        self.assertEqual(self.check(self.report(proof="\n- url: https://ci.example/runs/9: green"), "--proof")[0], 0)
        code, _, err = self.check(self.report(proof="\n- url: http://ci.example/runs/9: green"), "--proof")
        self.assertEqual(code, 2)
        self.assertIn("http:// URL", err)

    def test_issues_and_blocked_reports_are_not_checked_and_a_verifier_report_is_not_either(self):
        bad = "\n- the tests pass\n" + "\n".join([self.TEST] * 5)
        self.assertEqual(self.check(self.report("ISSUES", proof=bad, Asked="#4"), "--proof"), (0, "ok\n", ""))
        self.assertEqual(self.check(self.report("BLOCKED", proof=bad, Asked="none: x"), "--proof"), (0, "ok\n", ""))
        self.assertEqual(self.check(self.report("PASS", proof=bad, Verdict="test-verified"), "--verifier", "--proof")[0], 0)

    def test_a_wrapped_line_counts_once(self):
        wrapped = "\n- test: `tests/test_a.py::test_x`: red at base,\n  green at head\n- cli: `x`: ok"
        self.assertEqual(self.check(self.report(proof=wrapped), "--proof")[0], 0)

    def test_blocking_evidence_is_a_category_of_the_verifier(self):
        import run as runner
        self.assertIn("evidence", runner.BLOCKING_CATEGORIES)
        path = os.path.join(self.dir, "verify.md")
        with open(path, "w") as fh:
            fh.write(f"Task: 1\nStatus: ISSUES\nVerdict: verify-failed\nSummary: not confirmed\nIssues: blocking[evidence]: the test also passes at base\n"
                     f"Follow-ups: None\nCheckpoint: {CHECKPOINT}\n")
        self.assertEqual(self.check(path, "--verifier"), (0, "ok\n", ""))
        self.assertIn("`blocking[evidence]:`", briefs.VERIFIER_FINDINGS)

    def test_the_verdict_comment_shows_proof_first(self):
        import run as runner
        self.assertEqual(runner.COMMENT_FIELDS[0], "Proof")
        self.assertEqual(brief_reports.PRIORITY.index("Proof") + 1, brief_reports.PRIORITY.index("Evidence"))
        self.assertIn("Proof", runner.PATH_FIELDS)
        task = {"id": 1, "title": "T"}
        source = {"id": 5, "author": "verifier", "body": "Status: PASS\nRan: make test\nProof:\n- cli: `x`: ok\n"}
        comment = runner.verdict_comment(types.SimpleNamespace(), task, 1, "test-verified", "abc", "code", source)
        self.assertLess(comment.index("Proof: "), comment.index("Ran: "))


class PrTest(Base):
    """merge.mode = "pr": close pushes and opens the request, record merges it. Tests run for gh; the ones marked both_hosts
    run for gh and glab."""

    @property
    def ci(self):
        return "ci.yml" if self.host == "github" else "pipeline"

    def published(self, **meta):
        """A task that passed, was closed, and was pushed with an open request (state UNKNOWN)."""
        task, wt, head = self.pr_task(**meta)
        self.fake_host(head=head, merge_state="UNKNOWN")
        self.ok("close", str(task), "--verdict", "test-verified", "--ran", "make test")
        return task, wt, head

    def advance_main(self, name="moved.txt", text="x\n"):
        clone = os.path.join(self.dir, "clone")
        if not os.path.isdir(clone):
            subprocess.run(["git", "clone", "-q", self.origin, clone], check=True)
            for key, value in (("user.name", "t"), ("user.email", "t@example.com"), ("commit.gpgsign", "false")):
                self.git("config", key, value, cwd=clone)
        else:
            self.git("pull", "-q", "origin", "main", cwd=clone)
        with open(os.path.join(clone, name), "w") as fh:
            fh.write(text)
        self.git("add", "-A", cwd=clone)
        self.git("commit", "-q", "-m", f"main: {name}", cwd=clone)
        self.git("push", "-q", "origin", "main", cwd=clone)
        return self.git("rev-parse", "HEAD", cwd=clone)

    # --- close and publish

    CLOSE = ("--verdict", "test-verified", "--ran", "make test")

    def requests_opened(self):
        return (self.host_calls("pr", "create") if self.host == "github" else
                [c for c in self.host_log() if c[:3] == ["api", "-X", "POST"] and c[3].endswith("/merge_requests")])

    def refused_first_publish(self, task, head):
        out = self.run_cmd("close", str(task), *self.CLOSE)
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn(f"main already holds the change of {head[:7]}", out.stderr)
        self.assertIsNone(self.remote_sha())
        self.assertEqual(self.requests_opened(), [])
        meta = self.meta(task)
        self.assertNotIn("pr", meta)
        self.assertNotIn("pushed", meta)
        return out.stderr

    def test_close_refuses_a_branch_pattern_that_names_the_target_or_a_ci_ref(self):
        for pattern, extra in (("dev/{id}", 'base = "dev/1"\n'), ("ci-{id}", ""), ("main/{id}", ""),
                               ("x/{id}", 'base = "x/1/y"\n')):
            with self.subTest(pattern):
                self.fresh()
                task, wt, head = self.pr_task()
                self.pr_config(f'branch = "{pattern}"\n{extra}')
                self.fake_host(head=head, merge_state="UNKNOWN")
                before = self.meta(task)
                out = self.run_cmd("close", str(task), *self.CLOSE)
                self.assertEqual(self.meta(task), before)  # refused before the verdict, the phase or a stop
                self.assertEqual(out.returncode, 2, out.stderr)
                self.assertIn("change [merge] branch", out.stderr)
                self.assertIsNone(self.remote_sha(pattern.format(id=task)))
                self.assertIsNone(self.remote_sha(f"task-{task}"))
                self.assertEqual(self.requests_opened(), [])
                self.assertNotIn("pr_branch", self.meta(task))

    def test_title_slug_cuts_symbols_and_length(self):
        import run as runner
        self.assertEqual(runner.title_slug("Fix: login (timeout) \u2014 2nd try!"), "fix-login-timeout-2nd-try")
        self.assertEqual(runner.title_slug("?!\u2014 ()"), "task")
        long = runner.title_slug("word " * 20 + "x")
        self.assertLessEqual(len(long), 40)
        self.assertFalse(long.endswith("-"))
        self.assertEqual(runner.title_slug("a" * 100), "a" * 40)
        self.assertEqual(runner.title_slug(None), "task")

    def test_close_refuses_a_first_publish_of_a_head_that_the_target_already_holds(self):
        task, wt, head = self.pr_task(files=("b.txt", "2\n"), earlier=[("a.txt", "1\n")])
        self.fake_host(head=head, merge_state="UNKNOWN")
        self.advance_main(name="a.txt", text="1\n")  # a squash merge by hand: both commits, new SHAs
        self.advance_main(name="b.txt", text="2\n")
        err = self.refused_first_publish(task, head)
        self.assertIn(f"merged by hand, landed another way, or the diff is empty; run.py merged {task} --by operator records it", err)
        self.ok("merged", str(task), "--by", "operator")
        self.assertEqual(self.meta(task)["merged_by"], "operator")

    def test_verify_ci_refuses_the_same_way_and_says_to_close_first(self):
        task, wt, head = self.pr_task(verify_mode=f"ci:{self.ci}")
        self.fake_host(head=head, merge_state="UNKNOWN")
        self.advance_main(name="out.txt", text="x\n")
        out = self.run_cmd("verify", str(task))
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn(f"main already holds the change of {head[:7]}", out.stderr)
        self.assertIn(f"run.py close {task} --verdict", out.stderr)
        self.assertIn(f"then run.py merged {task} --by operator", out.stderr)
        self.assertIsNone(self.remote_sha())
        self.assertEqual(self.requests_opened(), [])

    @both_hosts
    def test_80_close_pushes_and_opens_the_request_and_record_merges_it_under_the_merge_line(self):
        task, wt, head = self.pr_task()
        self.fake_host(head=head, merge_state="UNKNOWN")
        before = self.checkout()
        events = self.events("close", str(task), "--verdict", "test-verified", "--ran", "make test")
        for name in ("closed", "published", "pr-pending"):
            self.one(events, name)
        self.assertIn(f"{self.label()} ", self.one(events, "published")["detail"])
        self.assertIn(f"head {head[:7]} on origin/task-1, base main", self.one(events, "published")["detail"])
        self.assertEqual(self.remote_sha(), head)
        meta = self.meta(task)
        self.assertEqual((meta["pr"], meta["pr_branch"], meta["pushed"]), (1, "task-1", head))
        self.assert_awaiting(task)
        self.assertEqual(self.merges(), "")
        self.assertEqual(self.checkout(), before)
        (create,) = self.create_calls()
        if self.host == "github":
            self.assertEqual(create[:7], ["pr", "create", "--head", "task-1", "--base", "main", "--title"])
            self.assertIn("(task #1)", create[7])
            self.assertIn("Taskgraph #1: Sweep domains", self.host_stdin()[0]["stdin"])
        else:
            for field in ("source_branch=task-1", "target_branch=main", "remove_source_branch=false"):
                self.assertIn(field, create)
        request = "#1" if self.host == "github" else "!1"
        self.assertRegex(self.status_sections()["Closed, awaiting merge"], rf"{head}\s*\|\s*{re.escape(request)}\s*\|")
        self.fake_host(head=head, merge_state="BLOCKED", checks=("pass", "fail"))
        blocked = self.one(self.events("record"), "pr-blocked")
        self.assertIn("1 fail" if self.host == "github" else "pipeline failed", blocked["detail"])
        self.fake_host(head=head, merge_state="CLEAN")
        ready = self.one(self.events("record"), "ready-to-merge")
        self.assertEqual(ready["detail"], f"{self.label()} is clean")
        self.assertEqual(self.merge_calls(), [])
        self.orders("# Standing orders\n\n1. MERGE: verified branches into main\n")
        self.fake_host(head=head, merge_state="CLEAN", then={"state": "MERGED", "merge_commit": "c" * 40})
        events = self.events("record")
        self.assertEqual(self.one(events, "merged")["detail"], f"{self.label()} merged (merge) at {'c' * 40}")
        (call,) = self.merge_calls()
        if self.host == "github":
            self.assertEqual(call, ["pr", "merge", "1", "--merge", "--match-head-commit", head])
        else:
            self.assertEqual(call, ["api", "-X", "PUT", f"projects/{self.project}/merge_requests/1/merge", "-f", f"sha={head}",
                                    "-f", "should_remove_source_branch=false"])
        meta = self.meta(task)
        self.assertEqual(meta["merged_by"], "manager")
        self.assertIn("merged_at", meta)
        self.assertEqual((self.status_of(task), meta["phase"]), ("done", "merged"))
        self.assertIn(["rm", "sess-task-1-1"], self.calls("rm"))
        self.assertEqual(self.merges(), "")

    def verifier_row(self, task, head, verdict="artifact-verified", ran="make test: 12 passed\ndrove the CLI: ok"):
        self.add_result(task, "PASS", f"Task: 1\nStatus: PASS\nVerdict: {verdict}\nBranch: None\nHead: {head}\nRan: {ran}\n"
                        "Files: None\nIssues: None\nFollow-ups: None\n", kind="verify", by="verify-1-1")

    def test_97_close_posts_the_verdict_on_the_request(self):
        task, wt, head = self.pr_task()
        self.verifier_row(task, head)
        self.fake_host(head=head, merge_state="UNKNOWN")
        before = self.checkout()
        events = self.events("close", str(task))
        for name in ("closed", "published", "commented"):
            self.one(events, name)
        commented = self.one(events, "commented")
        self.assertTrue(commented["detail"].startswith(f"{self.label()} "))
        self.assertIn(f"verdict artifact-verified at {head[:7]}", commented["detail"])
        self.assertNotIn("replaced", commented["detail"])
        self.assertEqual((commented["task"], commented["attempt"]), (task, 1))
        self.assertEqual(self.comment_edits(), [])
        (post,) = self.comment_posts()
        self.assertEqual(len(self.host_calls("api", "repos/{owner}/{repo}/issues/1/comments?per_page=100&page=1")), 1)
        log = self.host_log()
        self.assertGreater(log.index(post), log.index(self.create_calls()[0]))
        (body,) = self.comment_bodies()
        self.assertEqual(body.splitlines()[0], "<!-- agentic-team verdict task=1 -->")
        for want in ("**Verdict: artifact-verified** for Taskgraph #1 (Sweep domains), attempt 1, verify kind `code`, "
                     "by verify-1-1 (verify result #2).",
                     f"Verified at: `{head}`. The task is closed.", "Ran: make test: 12 passed\ndrove the CLI: ok",
                     "Issues: None", "Follow-ups: None", "A later verdict on this task replaces this comment."):
            self.assertIn(want, body)
        self.assertNotIn("Branch: None", body)
        self.assertEqual(self.checkout(), before)
        self.assert_awaiting(task)

    @both_hosts
    def test_97_a_later_verdict_replaces_the_comment(self):
        task, wt, head = self.pr_task(verify_mode=f"ci:{self.ci}")
        self.fake_host(head=head, merge_state="UNKNOWN")
        self.ok("verify", str(task))
        self.assertEqual(self.comment_posts() + self.comment_edits(), [])
        self.fake_host(head=head, merge_state="UNKNOWN", runs=[{"id": 11, "state": "cancelled"}])
        self.one(self.events("record"), "verified")
        events = self.events("close", str(task))
        self.assertEqual(self.one(events, "verdict")["detail"], "verify-blocked; not closed")
        self.assertIn(f"verdict verify-blocked at {head[:7]}", self.one(events, "commented")["detail"])
        self.assertNotIn("replaced", self.one(events, "commented")["detail"])
        (first,) = self.comment_bodies()
        for want in ("**Verdict: verify-blocked**", f"by ci (verify result #{self.results(task)[-1]['id']})",
                     "The task stays in progress; next: retry the check when its cause is fixed, then run.py close 1.",
                     "Run: 11/1 https://ci.example/", "Conclusion: "):
            self.assertIn(want, first)
        self.fake_host(head=head, merge_state="UNKNOWN", runs=[{"id": 11, "state": "cancelled"}],
                       comments=[{"id": 55, "body": first}])
        events = self.events("close", str(task), "--verdict", "artifact-verified", "--override-verifier", "drove it",
                             "--ran", "https://ci.example/runs/11")
        for name in ("override", "closed", "commented"):
            self.one(events, name)
        self.assertTrue(self.one(events, "commented")["detail"].endswith("; replaced the earlier verdict comment"))
        self.assertEqual(len(self.comment_posts()), 1)
        (edit,) = self.comment_edits()
        self.assertTrue(edit[3].endswith("comments/55" if self.host == "github" else "notes/55"), edit)
        last = self.comment_bodies()[-1]
        for want in ("**Verdict: artifact-verified**", f"by manager (verify result #{self.results(task)[-1]['id']})", "The task is closed.",
                     "Overrides: verify-blocked (result #", "Reason: drove it", "Ran: https://ci.example/runs/11"):
            self.assertIn(want, last)
        self.assert_awaiting(task)

    def test_97_a_failed_comment_does_not_block_close(self):
        task, wt, head = self.pr_task()
        self.verifier_row(task, head, verdict="test-verified")
        self.fake_host(head=head, merge_state="UNKNOWN", comment="HTTP 403: Resource not accessible by integration")
        out = self.run_cmd("close", str(task), pre=["--json"])
        self.assertEqual(out.returncode, 0, out.stderr)
        events = json.loads(out.stdout)
        self.one(events, "closed")
        self.one(events, "published")
        self.assertEqual(self.named(events, "commented"), [])
        failed = self.one(events, "comment-failed")
        self.assertTrue(failed["detail"].startswith(f"{self.label()}: "))
        self.assertIn("HTTP 403", failed["detail"])
        self.assertEqual(failed["next"], f"fix the cause, then run.py close 1 (it posts the verdict again while the task is not merged); "
                                         f"else tell the operator to post it on {self.label()} by hand")
        self.assert_awaiting(task)
        self.assertEqual(self.remote_sha(), head)
        self.assertEqual(self.meta(task)["pr"], 1)
        self.fake_host(head=head, merge_state="UNKNOWN")
        events = self.events("close", str(task))
        self.one(events, "resumed")
        self.one(events, "commented")
        self.assertEqual(self.named(events, "published"), [])
        self.assertEqual(len(self.comment_posts()), 2)
        self.assertEqual(self.comment_edits(), [])

    def test_83_closed_and_moved_requests(self):
        task, wt, head = self.published()
        before = self.checkout()
        self.orders("MERGE: verified branches into main\n")
        self.fake_host(head=head, state="CLOSED")
        closed = self.one(self.events("record"), "pr-closed")
        self.assertEqual(closed["detail"], f"{self.label()} closed without a merge")
        self.assertIn(f'run.py add "{self.label()} for #1 was closed: redo or drop?" --type decision --meta decider=operator', closed["next"])
        self.fake_host(head="e" * 40, merge_state="CLEAN")
        changed = self.one(self.events("record"), "pr-changed")
        self.assertIn(f"head is {'e' * 7}, not the pushed {head[:7]}; not merged by run.py", changed["detail"])
        self.assertIn("run.py merged 1 --by operator", changed["next"])
        self.assertEqual(self.merge_calls(), [])
        self.assertNotIn("merged_at", self.meta(task))
        self.assertEqual(self.checkout(), before)

    # --- the request is behind its target

    def test_84_a_rebase_conflict_is_aborted(self):
        self.commit_file("f.txt", "one\n")
        task, wt, head = self.pr_task(files=("f.txt", "theirs\n"))
        self.local_catch_up()
        self.fake_host(head=head, merge_state="UNKNOWN")
        self.ok("close", str(task), "--verdict", "test-verified")
        self.advance_main("f.txt", "ours\n")
        self.fake_host(head=head, merge_state="BEHIND")
        conflict = self.one(self.events("close", str(task)), "conflict")
        self.assertIn("rebasing worktree-task-1 onto origin/main conflicted; rebase aborted", conflict["detail"])
        self.assertIn("--type decision", conflict["next"])
        git_dir = self.git("rev-parse", "--git-dir", cwd=wt)
        self.assertFalse(os.path.exists(os.path.join(wt, git_dir, "REBASE_HEAD")) or os.path.isdir(os.path.join(wt, git_dir, "rebase-merge")))
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=wt), head)
        self.assertEqual(self.git("status", "--porcelain", cwd=wt), "")
        self.assertEqual(self.remote_sha(), head)
        self.assertEqual(self.one(self.events("record"), "pr-behind")["task"], task)

    def test_84_a_rebase_that_changes_the_diff_is_undone(self):
        task, wt, head = self.published()
        self.local_catch_up()
        self.advance_main("out.txt", "x\n")  # the target already holds the task's change
        self.advance_main("later.txt", "y\n")
        self.fake_host(head=head, merge_state="BEHIND")
        changed = self.one(self.events("close", str(task)), "changed")
        self.assertIn("the rebase onto main changed the diff (different diff); restored " + head[:7], changed["detail"])
        self.assertIn("Rebase worktree-task-1 onto main by hand", changed["next"])
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=wt), head)
        self.assertEqual(self.remote_sha(), head)
        self.assertEqual(self.meta(task)["verdict_ref"], head)

    def test_84_a_dirty_worktree_or_a_live_session_is_not_rebased(self):
        task, wt, head = self.published()
        self.local_catch_up()
        self.advance_main()
        self.fake_host(head=head, merge_state="BEHIND")
        with open(os.path.join(wt, "scratch.txt"), "w") as fh:
            fh.write("x\n")
        line = self.one(self.events("close", str(task)), "pr-behind")
        self.assertIn(f"{self.label()} is behind main; cannot rebase: worktree dirty", line["detail"])
        self.assertIn("rebase worktree-task-1 by hand, then run.py close 1", line["next"])
        os.remove(os.path.join(wt, "scratch.txt"))
        self.agents(self.row("task-1"))
        line = self.one(self.events("close", str(task)), "pr-behind")
        self.assertIn("cannot rebase: session live", line["detail"])
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=wt), head)

    def test_86_a_half_closed_task_resumes_at_publish(self):
        self.pr_config()
        task = self.running_task(base=json.dumps(self.git("rev-parse", "HEAD")))
        wt, head = self.pass_report(task)
        self.agents(self.finished("task-1"))
        self.tg("edit", str(task), "--meta", f'verdict_ref="{head}"', "verdict=test-verified")
        self.tg("done", str(task))
        line = self.one(self.events("record"), "unpublished")
        self.assertEqual(line["detail"], f"closed at {head[:7]}, not pushed")
        self.assertEqual(line["next"], f"run.py close {task}")
        # the push happened and the tg edit was lost: a remote branch at our head is ours
        self.git("push", "-q", "origin", f"{head}:refs/heads/task-1")
        self.fake_host(head=head, merge_state="UNKNOWN")
        before = self.checkout()
        events = self.events("close", str(task))
        self.assertEqual(self.checkout(), before)
        self.assertEqual(self.one(events, "resumed")["detail"], "closed earlier; continuing at publish")
        self.one(events, "published")
        meta = self.meta(task)
        self.assertEqual((meta["pushed"], meta["pr"]), (head, 1))

    def no_commit_task(self):
        """A running task in pr mode whose worker passed with `Head:` at its base: no commit. (task, base)"""
        self.pr_config()
        base = self.git("rev-parse", "HEAD")
        task = self.running_task(base=json.dumps(base))
        self.pass_report(task, head=base)
        self.agents(self.finished(f"task-{task}"))
        return task, base

    def assert_nothing_published(self, task):
        self.assertEqual(self.create_calls(), [])
        self.assertEqual(self.merge_calls(), [])
        self.assertIsNone(self.remote_sha())
        meta = self.meta(task)
        self.assertEqual(meta["merged_by"], "no-change")
        self.assertTrue(meta["merged_at"])
        self.assertNotIn("pr", meta)
        self.assertEqual(self.status_of(task), "done")

    def test_107_resume_close_finishes_a_stuck_no_change_task(self):
        task, base = self.no_commit_task()
        self.tg("edit", str(task), "--meta", f'verdict_ref="{base}"', "verdict=test-verified")
        self.tg("done", str(task))
        self.fake_host(head=base, merge_state="UNKNOWN")
        events = self.events("close", str(task))
        self.assertEqual(self.one(events, "no-change")["task"], task)
        self.assertEqual(self.named(events, "resumed"), [])
        self.assert_nothing_published(task)

    def test_87_an_adopted_branch_is_pushed_without_a_worktree_and_a_hand_rebase_keeps_the_pin(self):
        self.pr_config()
        self.local_catch_up()
        self.fake_host()
        tip = self.feature_branch("feat")
        task = self.add_task()
        self.ok("adopt", str(task), "--branch", "feat", "--head", tip)
        self.fake_host(head=tip, merge_state="UNKNOWN")
        before = self.checkout()
        events = self.events("close", str(task), "--verdict", "test-verified", "--ran", "x")
        self.one(events, "published")
        self.assertEqual(self.remote_sha(), tip)
        self.assertEqual(self.checkout(), before)
        self.advance_main()
        self.fake_host(head=tip, merge_state="BEHIND")
        behind = self.one(self.events("close", str(task)), "pr-behind")
        self.assertIn("cannot rebase: worktree missing", behind["detail"])
        self.git("fetch", "-q", "origin")
        self.git("checkout", "-q", "feat")
        self.git("rebase", "-q", "origin/main")
        new = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")
        events = self.events("close", str(task))
        self.assertIn(f"same change at {new[:7]} (verified at {tip[:7]})", self.one(events, "rebased")["detail"])
        self.assertEqual(self.meta(task)["verdict_ref"], new)
        self.assertEqual((self.meta(task)["pushed"], self.remote_sha()), (new, new))

    def test_87_adopt_with_an_open_request_takes_its_branch_and_target(self):
        self.pr_config()
        tip = self.feature_branch("feat")
        task = self.add_task()
        base = self.git("rev-parse", "HEAD")
        self.fake_host(number=7, head="f" * 40, branch="feat", base="main")
        out = self.run_cmd("adopt", str(task), "--branch", "feat", "--head", tip, "--pr", "7")
        self.assertEqual(out.returncode, 2)
        self.assertIn(f"{self.label(7)} head is {'f' * 40}, not {tip}", out.stderr)
        self.fake_host(number=7, head=tip, branch="feat", base="develop", state="MERGED")
        out = self.run_cmd("adopt", str(task), "--branch", "feat", "--head", tip, "--pr", "7")
        self.assertIn(f"{self.label(7)} is MERGED; adopt takes an open request", out.stderr)
        self.fake_host(number=7, head=tip, branch="feat", base="develop")
        self.git("branch", "develop", "main")
        self.git("push", "-q", "origin", "develop")
        events = self.events("adopt", str(task), "--branch", "feat", "--head", tip, "--pr", "7")
        self.assertIn(self.label(7), self.one(events, "adopted")["detail"])
        meta = self.meta(task)
        self.assertEqual((meta["pr"], meta["pr_branch"], meta["pushed"], meta["target"]), (7, "feat", tip, "develop"))
        self.assertEqual(meta["base"], base)

    # --- verify --ci-ref (#140)

    def ci_ref_verified(self):
        """A pr-mode task whose verifier started with --ci-ref. Returns (task, head, events of the verify)."""
        task, wt, head = self.pr_task()
        self.fake_host(head=head, merge_state="UNKNOWN")
        events = self.events("verify", str(task), "--ci-ref")
        return task, head, events

    def test_140_verify_ci_ref_pushes_a_scratch_branch_and_a_passing_close_deletes_it(self):
        task, head, events = self.ci_ref_verified()
        self.assertEqual(self.one(events, "ci-ref")["detail"],
                         f"{head[:7]} on origin/ci-{task}-1; not the request's branch; a passing close or abandon deletes it")
        self.assertEqual(self.remote_sha(f"ci-{task}-1"), head)
        self.assertIsNone(self.remote_sha(f"task-{task}"))
        self.assertEqual(self.meta(task)["ci_refs"], [{"ref": f"ci-{task}-1", "head": head, "attempt": 1}])
        self.one(events, "verifying")
        self.verifier_row(task, head, verdict="check-only", ran="read the workflow")
        hint = self.one(self.events("close", str(task)), "verdict")["next"]
        self.assertIn(f"run.py verify {task} --again for a stronger verdict (add --ci-ref when only a CI run can prove "
                      f"the change), or run.py close {task} --verdict test-verified", hint)
        self.assertEqual(self.remote_sha(f"ci-{task}-1"), head)  # a check-only close keeps it for verify --again
        self.verifier_row(task, head, verdict="test-verified", ran="https://ci.example/runs/7")
        closed = self.events("close", str(task))
        self.assertEqual(self.one(closed, "ci-ref-deleted")["detail"], f"origin/ci-{task}-1")
        self.one(closed, "closed")
        self.assertIsNone(self.remote_sha(f"ci-{task}-1"))
        self.assertEqual(self.remote_sha(f"task-{task}"), head)
        self.assertNotIn("ci_refs", self.meta(task))

    def test_140_abandon_deletes_the_ci_ref(self):
        task, head, events = self.ci_ref_verified()
        self.assertEqual(self.remote_sha(f"ci-{task}-1"), head)
        self.assertEqual(self.one(self.events("abandon", str(task), "stuck", "--why", "tested"), "ci-ref-deleted")["detail"],
                         f"origin/ci-{task}-1")
        self.assertIsNone(self.remote_sha(f"ci-{task}-1"))
        self.assertNotIn("ci_refs", self.meta(task))

    @both_hosts
    def test_140_ci_ref_brief_names_the_branch_the_commit_and_the_verdict_rules(self):
        task, wt, head = self.pr_task()
        self.fake_host(head=head, merge_state="UNKNOWN")
        context = " ".join(self.section(self.ok("verify", str(task), "--ci-ref", "--dry-run").stdout, "CONTEXT").split())
        self.assertIsNone(self.remote_sha(f"ci-{task}-1"))  # a dry run pushes nothing
        self.assertNotIn("ci_refs", self.meta(task))
        self.assertIn(f"CI ref: run.py pushed the head `{head}` to the scratch branch `ci-{task}-1` on `origin`, not to "
                      "the request's branch", context)
        find = (f"gh run list --branch ci-{task}-1 --commit {head}" if self.host == "github"
                else f"glab ci list --ref ci-{task}-1")
        self.assertIn(f"`{find}", context)
        for rule in ("a green run that exercises the changed workflow or job is `test-verified`",
                     "a red run is `verify-failed`, with a `blocking:` line for each failed job",
                     "no run of that commit on that branch, or no run that exercises the change, is `check-only` with "
                     "the reason", "Put the URL of each run you judged under `Ran:`."):
            self.assertIn(rule, context)

    # --- verify_mode = ci:<name>

    def ci_rows(self, task):
        return [r for r in self.results(task) if r["kind"] == "verify" and r["author"] == "ci"]

    # --- 0.11.0: wait in pr mode

    def host_then(self, first, then):
        """The fake host answers as fake_host(**first) on the first call of each command, and as
        fake_host(**then) from the second call on. Neither may pass `then`."""
        path = os.path.join(self.dir, "gh.json" if self.host == "github" else "glab.json")
        self.fake_host(**then)
        with open(path) as fh:
            later = json.load(fh)
        self.fake_host(**first)
        with open(path) as fh:
            table = json.load(fh)
        for key, value in later.items():
            if table.get(key) != value:  # an answer may be a list of one (fake_host's views)
                table[key] = [table[key][0] if isinstance(table[key], list) else table[key],
                              value[0] if isinstance(value, list) else value]
        with open(path, "w") as fh:
            json.dump(table, fh)

    def request_reads(self):
        if self.host == "github":
            return self.host_calls("pr", "view")
        return [c for c in self.host_log() if c[:2] == ["api", f"projects/{self.project}/merge_requests/1"]]

    def test_102_wait_exits_when_the_request_changes(self):
        task, wt, head = self.published()
        self.host_then({"head": head, "merge_state": "UNKNOWN"},
                       {"head": head, "state": "MERGED", "merge_state": "UNKNOWN", "merge_commit": "c" * 40})
        (event,) = self.end_wait(self.start_wait("--timeout", "30", "--host-interval", "0.1"))
        label = self.label()
        self.assertEqual((event["event"], event["task"], event["detail"]),
                         ("changed", task, f"request is {label} MERGED/UNKNOWN at {head[:7]}; "
                                           f"was {label} OPEN/UNKNOWN at {head[:7]}"))
        self.assertNotIn("merged_at", self.meta(task))  # record merges and records it, not wait
        self.assertEqual(self.merge_calls(), [])

    def test_102_wait_reads_the_host_once_per_host_interval(self):
        task, wt, head = self.published()
        self.fake_host(head=head, merge_state="UNKNOWN")
        before = len(self.request_reads())
        (event,) = self.events("wait", "--timeout", "1", "--interval", "0.2")
        self.assertEqual(event["event"], "timeout")
        self.assertEqual(len(self.request_reads()) - before, 1)
        self.assertGreaterEqual(len(self.calls("agents")), 2)

    PR_MANAGER_PID = 4242

    def live_pr_manager(self, **row):
        """A pr-manager: its addr file names a socket that accepts, and `claude agents` lists its row."""
        bell = Doorbell(pid=self.PR_MANAGER_PID)
        self.addCleanup(bell.close)
        os.makedirs(os.path.join(self.root, ".agentic-team"), exist_ok=True)
        with open(os.path.join(self.root, ".agentic-team", "pr-manager.addr"), "w") as fh:
            fh.write(f"uds:{bell.path}\n")
        self.agents({"id": "sess-pr-manager", "name": "pr-manager", "cwd": self.root, "status": "busy",
                     "state": "working", "pid": self.PR_MANAGER_PID, **row})

    def test_102_wait_exits_when_the_request_changes_and_no_pr_manager_is_live(self):
        task, wt, head = self.published()
        self.host_then({"head": head, "merge_state": "BEHIND"}, {"head": head, "merge_state": "CLEAN"})
        (event,) = self.end_wait(self.start_wait("--timeout", "30", "--host-interval", "0.1"))
        label = self.label()
        self.assertEqual((event["event"], event["task"], event["detail"]),
                         ("changed", task, f"request is {label} OPEN/CLEAN at {head[:7]}; was {label} OPEN/BEHIND at {head[:7]}"))

    def test_102_wait_goes_on_when_the_request_changes_and_a_pr_manager_is_live(self):
        task, wt, head = self.published()
        self.live_pr_manager()
        self.host_then({"head": head, "merge_state": "BEHIND"}, {"head": "e" * 40, "merge_state": "CLEAN"})
        (event,) = self.events("wait", "--timeout", "2", "--interval", "0.2", "--host-interval", "0.1")
        self.assertEqual(event["event"], "timeout")

    def test_102_wait_exits_when_the_request_changes_and_the_pr_manager_is_stuck(self):
        task, wt, head = self.published()
        self.live_pr_manager(status="waiting", state="blocked", waitingFor="permission prompt")
        self.host_then({"head": head, "merge_state": "BEHIND"}, {"head": head, "merge_state": "CLEAN"})
        (event,) = self.end_wait(self.start_wait("--timeout", "30", "--host-interval", "0.1"))
        self.assertEqual((event["event"], event["task"]), ("changed", task))
        self.assertIn("OPEN/CLEAN", event["detail"])

    def test_102_wait_exits_when_the_request_changes_and_the_socket_has_no_row(self):
        task, wt, head = self.published()
        self.live_pr_manager(name="something-else", pid=1)
        self.host_then({"head": head, "merge_state": "BEHIND"}, {"head": head, "merge_state": "CLEAN"})
        (event,) = self.end_wait(self.start_wait("--timeout", "30", "--host-interval", "0.1"))
        self.assertEqual((event["event"], event["task"]), ("changed", task))

    def test_102_wait_exits_on_a_new_head_with_after_rebase_and_a_live_pr_manager(self):
        task, wt, head = self.published()
        self.after_rebase("true")
        self.live_pr_manager()
        self.host_then({"head": head, "merge_state": "CLEAN"}, {"head": "e" * 40, "merge_state": "CLEAN"})
        (event,) = self.end_wait(self.start_wait("--timeout", "30", "--host-interval", "0.1"))
        self.assertEqual((event["event"], event["task"]), ("changed", task))
        self.assertIn("e" * 7, event["detail"])

    def test_102_wait_exits_when_the_request_is_closed_even_with_a_live_pr_manager(self):
        task, wt, head = self.published()
        self.live_pr_manager()
        self.host_then({"head": head, "merge_state": "UNKNOWN"}, {"head": head, "state": "CLOSED", "merge_state": "UNKNOWN"})
        (event,) = self.end_wait(self.start_wait("--timeout", "30", "--host-interval", "0.1"))
        self.assertIn("CLOSED/UNKNOWN", event["detail"])

    def test_102_wait_exits_when_the_ci_run_passes(self):
        task, wt, head = self.pr_task(verify_mode=f"ci:{self.ci}")
        self.fake_host(head=head, merge_state="UNKNOWN")
        self.ok("verify", str(task))
        self.host_then({"head": head, "merge_state": "UNKNOWN", "runs": [{"id": 11, "state": "pending"}]},
                       {"head": head, "merge_state": "UNKNOWN", "runs": [{"id": 11, "state": "success"}]})
        (event,) = self.end_wait(self.start_wait("--timeout", "30", "--host-interval", "0.1"))
        self.assertEqual((event["event"], event["task"], event["detail"]),
                         ("changed", task, "CI run is run 11 attempt 1 success; was run 11 attempt 1 pending"))
        self.assertEqual(self.ci_rows(task), [])

    def test_102_wait_exits_when_the_ci_run_fails(self):
        task, wt, head = self.pr_task(verify_mode=f"ci:{self.ci}")
        self.fake_host(head=head, merge_state="UNKNOWN")
        self.ok("verify", str(task))
        self.host_then({"head": head, "merge_state": "UNKNOWN", "runs": [{"id": 11, "state": "pending"}]},
                       {"head": head, "merge_state": "UNKNOWN", "runs": [{"id": 11, "state": "failure"}]})
        (event,) = self.end_wait(self.start_wait("--timeout", "30", "--host-interval", "0.1"))
        self.assertEqual((event["event"], event["task"], event["detail"]),
                         ("changed", task, "CI run is run 11 attempt 1 failure; was run 11 attempt 1 pending"))
        self.assertEqual(self.ci_rows(task), [])  # record files the CI row, not wait

    def dispatch_calls(self):
        if self.host == "github":
            return self.host_calls("workflow run")
        return self.host_calls("api", "-X", "POST", f"projects/{self.project}/pipeline")

    @both_hosts
    def test_92_verify_pushes_opens_the_request_and_dispatches(self):
        task, wt, head = self.pr_task(verify_mode=f"ci:{self.ci}")
        self.fake_host(head=head, merge_state="UNKNOWN", dispatch="ok")
        before, keys = self.checkout(), set(self.meta(task))
        events = self.events("verify", str(task))
        self.one(events, "published")
        dispatched = self.one(events, "ci-dispatched")
        self.assertEqual(dispatched["detail"], f"{self.ci} on task-1 at {head[:7]}")
        self.assertEqual(dispatched["next"], "run.py record")
        (call,) = self.dispatch_calls()
        if self.host == "github":
            self.assertEqual(call, ["workflow", "run", "ci.yml", "--ref", "task-1"])
        else:
            self.assertEqual(call[-2:], ["-f", "ref=task-1"])
        self.assertEqual(self.remote_sha(), head)
        self.assertEqual(set(self.meta(task)) - keys, {"pr", "pr_branch", "pushed", "phase"})
        self.assertEqual(self.meta(task)["phase"], "verifying")
        self.assertEqual(self.calls("--bg"), [])
        self.assertEqual(self.status_of(task), "in_progress")
        self.assertEqual(self.checkout(), before)
        out = self.run_cmd("verify", str(task), "--model", "opus")
        self.assertEqual(out.returncode, 2)
        self.assertIn("verify_mode=ci runs on the branch head and starts no session; drop --ref/--model/--effort/--dry-run", out.stderr)
        self.assertEqual(self.run_cmd("verify", str(task), "--dry-run").returncode, 2)
        self.fake_host(head=head, merge_state="UNKNOWN", dispatch="none")
        waiting = self.one(self.events("verify", str(task)), "ci-waiting")
        self.assertIn(f"no run for {head[:7]} yet; {self.ci} has no manual trigger, the push or the request starts it", waiting["detail"])
        self.fake_host(head=head, merge_state="UNKNOWN", dispatch="error")
        failed = self.one(self.events("verify", str(task)), "ci-waiting")
        self.assertIn("dispatch failed:", failed["detail"])
        self.assertEqual(failed["next"], f"fix it, then run.py verify {task} --again")
        self.assertEqual(self.ci_rows(task), [])

    def test_93_a_finished_run_on_the_pushed_head_becomes_a_ci_verdict(self):
        task, wt, head = self.pr_task(verify_mode=f"ci:{self.ci}")
        self.fake_host(head=head, merge_state="UNKNOWN")
        self.ok("verify", str(task))
        self.fake_host(head=head, merge_state="UNKNOWN", runs=[{"id": 11, "state": "pending"}])
        pending = self.one(self.events("record"), "ci-pending")
        self.assertIn("run 11", pending["detail"])
        self.assertEqual(self.ci_rows(task), [])
        self.fake_host(head=head, merge_state="UNKNOWN", runs=[{"id": 11, "state": "success"}])
        events = self.events("record")
        self.assertEqual(self.one(events, "verified")["detail"].split(" (")[0], "Verdict test-verified by ci")
        (row,) = self.ci_rows(task)
        self.assertEqual((row["status"], row["attempt"]), ("PASS", 1))
        for line in ("Verdict: test-verified", f"Workflow: {self.ci}", "Run: 11/1 https://ci.example/", f"Head: {head}",
                     "Branch: origin/task-1", "Conclusion: success"):
            self.assertIn(line, row["body"])
        self.assertEqual(len(self.ci_rows(task)), 1)
        self.one(self.events("record"), "verified")
        self.assertEqual(len(self.ci_rows(task)), 1)
        closed = self.events("close", str(task))
        self.assertIn("test-verified at", self.one(closed, "closed")["detail"])
        self.assertEqual(self.meta(task)["verdict"], "test-verified")
        self.assertEqual([r for r in self.results(task) if r["author"] == "manager" and r["kind"] == "verify"], [])

    @both_hosts
    def test_94_a_cancelled_run_is_blocked_and_verify_again_files_each_new_run(self):
        task, wt, head = self.pr_task(verify_mode=f"ci:{self.ci}")
        self.fake_host(head=head, merge_state="UNKNOWN")
        self.ok("verify", str(task))
        self.fake_host(head=head, merge_state="UNKNOWN", runs=[{"id": 11, "state": "cancelled"}])
        verified = self.one(self.events("record"), "verified")
        self.assertIn("Verdict verify-blocked by ci", verified["detail"])
        self.assertEqual(verified["next"], f"run.py verify {task} --again")
        self.assertEqual(self.ci_rows(task)[0]["status"], "BLOCKED")
        refused = self.run_cmd("verify", str(task))
        self.assertEqual(refused.returncode, 2)
        self.assertIn(f"already has verify result #{self.ci_rows(task)[0]['id']} (Verdict: verify-blocked) from CI; "
                      f"run run.py close {task}, or pass --again to run it again", refused.stderr)
        self.fake_host(head=head, merge_state="UNKNOWN", runs=[{"id": 11, "state": "cancelled"}], dispatch="ok")
        seen = len(self.dispatch_calls())
        self.assertEqual(len(self.named(self.events("verify", str(task), "--again"), "ci-dispatched")), 1)
        self.assertEqual(len(self.dispatch_calls()), seen + 1)
        self.fake_host(head=head, merge_state="UNKNOWN", runs=[{"id": 12, "state": "success"}, {"id": 11, "state": "cancelled"}])
        self.assertIn("Verdict test-verified by ci", self.one(self.events("record"), "verified")["detail"])
        self.assertEqual([r["body"].splitlines()[0] for r in self.ci_rows(task)], ["Verdict: verify-blocked", "Verdict: test-verified"])
        self.assertIn("Run: 12/1", self.ci_rows(task)[1]["body"])

    def test_95_a_gitlab_job_decides_when_the_mode_names_one(self):
        self.host = "gitlab"
        task, wt, head = self.pr_task(verify_mode="ci:unit")
        self.fake_host(head=head, merge_state="UNKNOWN")
        self.ok("verify", str(task))
        self.fake_host(head=head, merge_state="UNKNOWN", runs=[{"id": 11, "state": "pending"}],
                       jobs=[{"name": "lint", "status": "failed"}, {"name": "unit", "status": "success"}])
        self.assertIn("Verdict test-verified by ci", self.one(self.events("record"), "verified")["detail"])
        (row,) = self.ci_rows(task)
        self.assertIn("Run: 11/5001", row["body"])
        self.assertIn("Workflow: unit", row["body"])
        self.assertTrue(self.host_calls("api", f"projects/{self.project}/pipelines/11/jobs"))
        other = self.running_task(verify_mode="ci:integration", attempt=1)
        wt2, head2 = self.pass_report(other, wt=self.worktree(f"task-{other}"))
        self.fake_host(head=head2, merge_state="UNKNOWN")
        self.ok("verify", str(other))
        self.fake_host(head=head2, merge_state="UNKNOWN", runs=[{"id": 21, "state": "success"}],
                       jobs=[{"name": "unit", "status": "success"}])
        blocked = [e for e in self.events("record") if e["task"] == other and e["event"] == "verified"][0]
        self.assertIn("Verdict verify-blocked by ci", blocked["detail"])
        self.assertIn("Conclusion: no job integration", self.ci_rows(other)[0]["body"])

    # --- carry-over

    def test_99_the_attempt_cap_holds_for_launch_and_adopt(self):
        self.pr_config()
        self.fake_host()
        task = self.running_task(attempt=3, verify_mode=f"ci:{self.ci}")
        self.add_result(task, "PASS", f"Task: 1\nBranch: worktree-task-1\nHead: {SHA_A}\n", attempt=3)
        self.add_result(task, "ISSUES", f"Verdict: verify-failed\nRun: 11/1 u\n", kind="verify", attempt=3, by="ci")
        tip = self.feature_branch("feat")
        for command in (("launch", str(task)), ("adopt", str(task), "--branch", "feat", "--head", tip)):
            out = self.run_cmd(*command)
            self.assertEqual(out.returncode, 2, command)
            self.assertIn("#1: attempt 3 has failed; run run.py abandon 1", out.stderr)
        self.assertEqual(self.calls("--bg"), [])

    # --- review fixes

    def test_86_an_open_request_with_no_pushed_head_is_never_merged(self):
        task, wt, head = self.published()
        self.tg("edit", str(task), "--unset-meta", "pushed")
        self.orders("MERGE: verified branches into main\n")
        self.fake_host(head=head, merge_state="CLEAN")
        line = self.one(self.events("record"), "pr-unpinned")
        self.assertIn("no pushed head is recorded", line["detail"])
        self.assertEqual(line["next"], f"run.py close {task} (pushes the branch and records the head)")
        self.assertEqual(self.merge_calls(), [])
        self.fake_host(head=head, merge_state="UNKNOWN")
        self.one(self.events("close", str(task)), "resumed")
        self.assertEqual(self.meta(task)["pushed"], head)

    def test_84_no_required_checks_do_not_stop_the_drain(self):
        self.host = "github"
        task, wt, head = self.published()
        self.fake_host(head=head, merge_state="BLOCKED",
                       extra={"pr checks": {"stdout": "", "stderr": "no required checks reported on the 'task-1' branch\n", "exit": 1}})
        events = self.events("record")
        self.assertIn("no required checks reported", self.one(events, "pr-blocked")["detail"])
        self.one(events, "slots")

    def test_84_a_host_failure_is_one_tasks_line_and_the_drain_goes_on(self):
        self.host = "github"
        task, wt, head = self.published()
        second = self.add_task("Second", attempt=1, verdict_ref=SHA_A, pr=2, pr_branch="task-2", pushed=SHA_A)
        self.tg("done", str(second))
        self.fake_host(number=2, head=SHA_A, merge_state="UNKNOWN",
                       extra={"pr view 1": {"stdout": "", "stderr": "authentication lapsed\n", "exit": 4}})
        out = self.run_cmd("record", pre=["--json"])
        self.assertEqual(out.returncode, 1)
        events = json.loads(out.stdout)
        error = self.one(events, "host-error")
        self.assertEqual((error["task"], error["detail"], error["next"]),
                         (task, "gh pr view failed: authentication lapsed", "fix it and run.py record"))
        self.assertEqual(self.one(events, "pr-pending")["task"], second)
        self.one(events, "slots")
        self.one(events, "ready")

    def test_85_a_deleted_remote_branch_is_named_not_blamed_on_someone_else(self):
        task, wt, head = self.published()
        self.advance_main("moved.txt")
        self.git("fetch", "-q", "origin")
        self.git("rebase", "-q", "origin/main", cwd=wt)
        self.git("push", "-q", "origin", ":refs/heads/task-1")
        self.fake_host(head=head, merge_state="UNKNOWN")
        out = self.run_cmd("close", str(task))
        self.assertEqual(out.returncode, 2)
        self.assertIn("remote branch origin/task-1 is gone", out.stderr)
        self.assertIn("unset the pr, pr_branch and pushed meta", out.stderr)

    # --- 0.27.2: a stacked base that merged under other SHAs is not published (#129)

    def stacked_task(self, with_dep=False, **meta):
        """A task launched with --base on a two-commit dependency branch, with one own commit, not closed yet. With
        `with_dep` a task before it is that dependency (merged, holding the branch). Returns (task, wt, head, dep_commits)."""
        self.pr_config()
        self.git("checkout", "-q", "-b", "dep")
        first = self.commit_file("dep.txt", "work\n")
        second = self.commit_file("dep2.txt", "more\n")
        self.git("checkout", "-q", "main")
        deps = ()
        if with_dep:
            dep_task = self.add_task("Dependency", start=True, verdict_ref=second, pushed=second,
                                     merged_at="2026-01-01T00:00:00Z")
            self.tg("done", str(dep_task))
            deps = (dep_task,)
        task = self.running_task(base=json.dumps(second), depends=deps, **meta)
        wt = self.worktree(f"task-{task}", base="dep")
        head = self.wt_commit(wt, "out.txt")
        self.pass_report(task, wt=wt, head=head)
        self.agents(self.finished(f"task-{task}"))
        return task, wt, head, (first, second)

    def close_stacked(self, task, head):
        self.fake_host(head=head, merge_state="UNKNOWN")
        return self.run_cmd("close", str(task), "--verdict", "test-verified", "--ran", "make test")

    def land_dep(self, squash):
        """The dependency merges into origin/main: its two commits one by one (a rebase merge), or as one commit."""
        self.advance_main("dep.txt", "work\n")
        if not squash:
            return self.advance_main("dep2.txt", "more\n")
        clone = os.path.join(self.dir, "clone")
        with open(os.path.join(clone, "dep2.txt"), "w") as fh:
            fh.write("more\n")
        self.git("add", "-A", cwd=clone)
        self.git("commit", "-q", "--amend", "-m", "squash: dep", cwd=clone)
        self.git("push", "-q", "-f", "origin", "main", cwd=clone)
        return self.git("rev-parse", "HEAD", cwd=clone)

    def test_129_a_failing_after_rebase_check_refuses_and_restores_the_head(self):
        task, wt, head, dep = self.stacked_task()
        self.after_rebase("echo boom >&2; exit 3")
        self.land_dep(squash=False)
        out = self.close_stacked(task, head)
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn("after_rebase failed after rebasing the own commits onto origin/main", out.stderr)
        self.assertIn(f"restored {head[:7]}", out.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=wt), head)
        self.assertNotIn("pushed", self.meta(task))

    def test_129_a_check_that_edits_a_tracked_file_and_fails_leaves_the_head_restored(self):
        task, wt, head, dep = self.stacked_task()
        self.after_rebase("echo y >> out.txt; exit 3")
        self.land_dep(squash=False)
        out = self.close_stacked(task, head)
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn(f"restored {head[:7]}", out.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=wt), head)
        self.assertEqual(self.git("status", "--porcelain", cwd=wt), "")

    def test_129_the_check_of_the_restack_is_not_run_again_by_the_push(self):
        task, wt, head, dep = self.stacked_task()
        log = os.path.join(self.dir, "check.log")
        self.after_rebase(f"echo x >> {log}")
        self.land_dep(squash=False)
        self.fake_host(head=head, merge_state="UNKNOWN")
        self.ok("close", str(task), "--verdict", "test-verified", "--ran", "make test")
        with open(log) as fh:
            self.assertEqual(len(fh.read().splitlines()), 1)
        self.ok("close", str(task))
        with open(log) as fh:
            self.assertEqual(len(fh.read().splitlines()), 1)

    def test_129_a_squashed_base_that_the_target_changed_again_is_stale_when_its_dependency_task_is_merged(self):
        task, wt, head, dep = self.stacked_task(with_dep=True)
        self.land_dep(squash=True)
        self.advance_main("dep.txt", "work edited\n")  # the same lines: merge-tree conflicts
        self.fake_host(head=head, merge_state="UNKNOWN")
        events = self.events("close", str(task), "--verdict", "test-verified", "--ran", "make test")
        new = self.git("rev-parse", "HEAD", cwd=wt)
        self.assertEqual(self.git("rev-list", f"origin/main..{new}").split(), [new])
        self.one(events, "rebased")
        self.assertEqual(self.meta(task)["pushed"], new)

    def test_129_an_unmerged_base_with_no_open_dependency_gets_a_warning(self):
        task, wt, head, dep = self.stacked_task()
        self.fake_host(head=head, merge_state="UNKNOWN")
        events = self.events("close", str(task), "--verdict", "test-verified", "--ran", "make test")
        self.assertIn(f"stacked base {dep[1][:7]} is not in origin/main and no open dependency holds it",
                      self.one(events, "warn")["detail"])

    def test_129_a_kept_worker_is_stopped_before_verify_ci_rebases(self):
        task, wt, head, dep = self.stacked_task(verify_mode="ci:ci.yml", revisions=1)
        self.agents({**self.finished(f"task-{task}"), "pid": 4242})
        self.land_dep(squash=False)
        self.fake_host(head=head, merge_state="UNKNOWN")
        out = self.run_cmd("verify", str(task))
        self.assertNotIn("session live", out.stderr)
        self.assertIn(["stop", f"sess-task-{task}-1"], self.calls("stop"))
        self.assertNotEqual(self.git("rev-parse", "HEAD", cwd=wt), head)

    def test_129_a_live_session_refuses_verify_ci_with_its_own_command(self):
        task, wt, head, dep = self.stacked_task(verify_mode="ci:ci.yml")
        self.agents(self.row(f"task-{task}"))
        self.land_dep(squash=False)
        self.fake_host(head=head, merge_state="UNKNOWN")
        out = self.run_cmd("verify", str(task))
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn("session live", out.stderr)
        self.assertIn(f"then run.py verify {task}", out.stderr)

    def test_129_a_reattach_launch_that_is_refused_removes_the_worktree_it_added(self):
        task, wt, head, dep = self.stacked_task()
        self.add_result(task, "ISSUES", "Task: 1\nStatus: ISSUES\n")
        self.agents()
        self.land_dep(squash=False)
        self.advance_main("out.txt", "theirs\n")
        self.git("worktree", "remove", "--force", wt)
        self.fake_host(head=head, merge_state="UNKNOWN")
        out = self.run_cmd("launch", str(task))
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn("conflicted; rebase aborted", out.stderr)
        self.assertFalse(os.path.exists(wt))
        self.assertEqual(self.git("rev-parse", "worktree-task-1"), head)

    def test_129_a_retry_launch_rebases_after_committing_the_wip(self):
        task, wt, head, dep = self.stacked_task()
        self.add_result(task, "ISSUES", "Task: 1\nStatus: ISSUES\n")
        self.land_dep(squash=False)
        with open(os.path.join(wt, "wip.txt"), "w") as fh:
            fh.write("w\n")
        self.fake_host(head=head, merge_state="UNKNOWN")
        self.events("launch", str(task))
        new = self.git("rev-parse", "HEAD", cwd=wt)
        self.assertEqual(len(self.git("rev-list", f"origin/main..{new}").split()), 2)  # own commit and the WIP
        self.assertEqual(self.git("log", "-1", "--format=%s", cwd=wt)[:8], "WIP task")

    def test_129_launch_dry_run_does_not_restack(self):
        task, wt, head, dep = self.stacked_task()
        self.add_result(task, "ISSUES", "Task: 1\nStatus: ISSUES\n")
        self.land_dep(squash=False)
        self.ok("launch", str(task), "--dry-run")
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=wt), head)

    def test_129_a_dirty_worktree_refuses_before_any_rebase(self):
        task, wt, head, dep = self.stacked_task()
        self.land_dep(squash=False)
        with open(os.path.join(wt, "scratch.txt"), "w") as fh:
            fh.write("x\n")
        out = self.close_stacked(task, head)
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn("cannot rebase them away: worktree dirty", out.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=wt), head)

    def test_129_an_unmerged_stacked_base_is_published_as_before(self):
        task, wt, head, dep = self.stacked_task()
        self.advance_main("unrelated.txt")
        self.fake_host(head=head, merge_state="UNKNOWN")
        events = self.events("close", str(task), "--verdict", "test-verified", "--ran", "make test")
        self.assertEqual(self.named(events, "rebased"), [])
        self.assertEqual((self.meta(task)["pushed"], self.remote_sha()), (head, head))
        self.assertEqual(self.git("rev-list", "--count", f"origin/main..{head}"), "3")

    def test_85_a_failing_ls_remote_is_reported_not_read_as_a_deleted_branch(self):
        task, wt, head = self.published()
        self.tg("edit", str(task), "--meta", f'pushed="{"b" * 40}"')
        self.git("remote", "set-url", "origin", os.path.join(self.dir, "no-such-remote.git"))
        out = self.run_cmd("close", str(task))
        self.assertEqual(out.returncode, 1)
        self.assertIn("ls-remote of origin failed:", out.stderr)
        self.assertNotIn("unset the pr", out.stderr)

    # --- 0.11.1: catch up on the host, and tell a failed push from a refused one

    def local_catch_up(self):
        """[merge] catch_up = "local": close rebases a behind request in its worktree and pushes it."""
        self.write_config(f'[merge]\nmode = "pr"\nhost = "{self.host}"\ncatch_up = "local"\n')

    def host_rebases(self, branch="task-1"):
        """Do on origin what the host's rebase does: rebase <branch> onto origin/main in the clone that advance_main
        made, and force it to origin. Returns the new head."""
        clone = os.path.join(self.dir, "clone")
        self.git("fetch", "-q", "origin", cwd=clone)
        self.git("checkout", "-q", "-B", "host-rebase", f"origin/{branch}", cwd=clone)
        self.git("rebase", "-q", "origin/main", cwd=clone)
        self.git("push", "-q", "-f", "origin", f"host-rebase:refs/heads/{branch}", cwd=clone)
        new = self.git("rev-parse", "HEAD", cwd=clone)
        self.git("checkout", "-q", "main", cwd=clone)
        return new

    def update_answer(self, kind):
        """The fake host's answer to the rebase request, as a fake_host `extra` table: ok, current, conflict (GitHub),
        unsupported, denied, or failed."""
        if self.host == "github":
            return {"pr update-branch": {
                "ok": {"stdout": "\u2713 PR branch updated\n"},
                "current": {"stdout": "\u2713 PR branch already up-to-date\n"},
                "conflict": {"stderr": "X Cannot update PR branch due to conflicts\n", "exit": 1},
                "unsupported": {"stderr": 'unknown command "update-branch" for "gh pr"\n', "exit": 1},
                "denied": {"stderr": "GraphQL: Resource not accessible by integration (updatePullRequestBranch)\n", "exit": 1},
                "failed": {"stderr": "HTTP 502: Bad Gateway\n", "exit": 1}}[kind]}
        return {f"api -X PUT projects/{self.project}/merge_requests/1/rebase": {
            "ok": {"stdout": json.dumps({"rebase_in_progress": True})},
            "unsupported": {"stdout": json.dumps({"message": "404 Not found"}), "exit": 1},
            "denied": {"stdout": json.dumps({"message": "403 Forbidden - Cannot push to source branch"}), "exit": 1},
            "failed": {"stdout": json.dumps({"message": "409 Conflict - Failed to enqueue the rebase operation"}), "exit": 1}}[kind]}

    def rebase_polls(self, *answers):
        """GitLab: the answers to the reads of the merge request with include_rebase_in_progress, in order."""
        return {f"api projects/{self.project}/merge_requests/1?include_rebase_in_progress=true":
                [{"stdout": json.dumps(a)} for a in answers]}

    def update_calls(self):
        return (self.host_calls("pr update-branch") if self.host == "github"
                else [c for c in self.host_log() if c == ["api", "-X", "PUT", f"projects/{self.project}/merge_requests/1/rebase"]])

    @both_hosts
    def test_103_a_behind_request_is_rebased_on_the_host_and_the_worktree_is_not_touched(self):
        task, wt, head = self.published()
        self.advance_main()
        new = self.host_rebases()
        self.fake_host(head=head, merge_state="BEHIND", then={"head": new, "merge_state": "UNKNOWN"},
                       extra=self.update_answer("ok"))
        before = self.checkout()
        events = self.events("close", str(task))
        rebased = self.one(events, "rebased")
        self.assertEqual((rebased["detail"], rebased["next"]),
                         (f"onto main at {new[:7]} on the host; same change as {head[:7]}",
                          "run.py record later; the host's CI tests the new head"))
        self.assertEqual(self.named(events, "pushed"), [])
        meta = self.meta(task)
        self.assertEqual((meta["verdict_ref"], meta["pushed"], meta["caught_up_from"]), (new, new, head))
        self.assertNotIn("host_rebase", meta)
        self.assertEqual(self.remote_sha(), new)
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=wt), head)  # the worktree is not touched
        self.assertEqual(self.git("status", "--porcelain", cwd=wt), "")
        self.assertEqual(self.checkout(), before)
        self.assertEqual(len(self.update_calls()), 1)
        if self.host == "github":
            self.assertEqual(self.update_calls()[0], ["pr", "update-branch", "1", "--rebase"])
        self.assertIn(f"Verified at: `{new}`.", self.comment_bodies()[-1])
        # a second close keeps the host's head: the local branch is behind it, and nothing is pushed
        self.fake_host(head=new, merge_state="UNKNOWN")
        events = self.events("close", str(task))
        self.assertEqual(self.named(events, "pushed") + self.named(events, "rebased"), [])
        self.assertEqual((self.meta(task)["verdict_ref"], self.meta(task)["pushed"], self.remote_sha()), (new, new, new))
        # the merge on the host lets record remove the worktree, though its HEAD is the head before the rebase
        self.fake_host(head=new, state="MERGED", merge_state="UNKNOWN", merge_commit="c" * 40)
        with open(self.rm_file, "w") as fh:
            json.dump({"sess-task-1-1": {"row_only": True}}, fh)
        events = self.events("record")
        self.one(events, "merged")
        self.assertEqual(self.named(events, "kept"), [])
        self.assertEqual([e["detail"] for e in self.named(events, "removed")],
                         ["session sess-task-1-1 worktree task-1", f"worktree task-1 (merged at {head[:7]})"])
        self.assertFalse(os.path.isdir(wt))

    @both_hosts
    def test_103_a_host_conflict_is_a_decision_and_nothing_moves(self):
        task, wt, head = self.published()
        self.advance_main()
        if self.host == "github":
            extra, why = self.update_answer("conflict"), "X Cannot update PR branch due to conflicts"
        else:
            why = "Rebase failed. Please rebase locally"
            extra = {**self.update_answer("ok"),
                     **self.rebase_polls({"rebase_in_progress": False, "merge_error": why, "sha": head})}
        self.fake_host(head=head, merge_state="BEHIND", extra=extra)
        conflict = self.one(self.events("close", str(task)), "conflict")
        self.assertEqual(conflict["detail"], f"the host could not rebase {self.label()} onto main: {why}")
        self.assertIn(f'run.py add "Rebase worktree-task-1 onto main for {self.label()}" --type decision', conflict["next"])
        meta = self.meta(task)
        self.assertEqual((meta["verdict_ref"], meta["pushed"]), (head, head))
        self.assertNotIn("host_rebase", meta)
        self.assertEqual((self.git("rev-parse", "HEAD", cwd=wt), self.remote_sha()), (head, head))

    @both_hosts
    def test_103_a_host_that_cannot_rebase_falls_back_to_the_local_rebase(self):
        task, wt, head = self.published()
        for kind in ("unsupported", "denied"):
            self.advance_main(f"{kind}.txt")
            self.fake_host(head=head, merge_state="BEHIND", extra=self.update_answer(kind))
            events = self.events("close", str(task))
            new = self.git("rev-parse", "HEAD", cwd=wt)
            self.assertNotEqual(new, head, kind)
            local = self.one(events, "catch-up-local")
            self.assertTrue(local["detail"].startswith(f"the host cannot rebase {self.label()} ({kind}: "), local["detail"])
            self.assertTrue(local["detail"].endswith("); rebasing it here"), local["detail"])
            self.assertLess(events.index(local), events.index(self.one(events, "rebased")))
            self.assertIn(f"onto origin/main at {new[:7]}; same change as {head[:7]}", self.one(events, "rebased")["detail"])
            self.one(events, "pushed")
            self.assertEqual((self.meta(task)["pushed"], self.remote_sha()), (new, new))
            self.assertNotIn("host_rebase", self.meta(task))
            head = new
        self.assertEqual(len(self.update_calls()), 2)

    def test_103_gitlab_reads_the_request_until_the_rebase_ends(self):
        self.host = "gitlab"
        task, wt, head = self.published()
        self.advance_main()
        new = self.host_rebases()
        busy = {"rebase_in_progress": True, "merge_error": None, "sha": head}
        self.fake_host(head=head, merge_state="BEHIND",
                       extra={**self.update_answer("ok"),
                              **self.rebase_polls(busy, busy, {"rebase_in_progress": False, "merge_error": None, "sha": new})})
        started = time.time()
        events = self.events("close", str(task))
        self.assertGreaterEqual(time.time() - started, 6 * POLL_SCALE)  # two waits of 3 seconds between three reads
        self.assertEqual(self.one(events, "rebased")["detail"], f"onto main at {new[:7]} on the host; same change as {head[:7]}")
        polls = [c for c in self.host_log() if c == ["api", f"projects/{self.project}/merge_requests/1?include_rebase_in_progress=true"]]
        self.assertEqual(len(polls), 3)
        self.assertEqual((self.meta(task)["pushed"], self.remote_sha()), (new, new))

    def test_103_github_reads_a_lagging_head_again(self):
        self.host = "github"
        task, wt, head = self.published()
        self.advance_main()
        new = self.host_rebases()
        self.fake_host(head=head, merge_state="BEHIND", then={"head": new, "merge_state": "UNKNOWN"},
                       extra=self.update_answer("ok"))
        path = os.path.join(self.dir, "gh.json")
        with open(path) as fh:
            table = json.load(fh)
        table["pr view"].insert(1, table["pr view"][0])  # the first read after the update still shows the old head
        with open(path, "w") as fh:
            json.dump(table, fh)
        reads, started = len(self.host_calls("pr view")), time.time()
        events = self.events("close", str(task))
        self.assertGreaterEqual(time.time() - started, 3 * POLL_SCALE)
        self.assertEqual(self.one(events, "rebased")["detail"], f"onto main at {new[:7]} on the host; same change as {head[:7]}")
        self.assertEqual(len(self.host_calls("pr view")) - reads, 3)  # publish, then two reads for the new head
        self.assertEqual((self.meta(task)["pushed"], self.remote_sha()), (new, new))

    def test_103_a_host_rebase_that_ends_late_is_taken_by_the_next_close(self):
        task, wt, head = self.published()
        self.advance_main()
        self.fake_host(head=head, merge_state="BEHIND", extra=self.update_answer("failed"))
        why = "HTTP 502: Bad Gateway"
        behind = self.one(self.events("close", str(task)), "pr-behind")
        self.assertEqual((behind["detail"], behind["next"]),
                         (f"{self.label()} is behind main; the host did not rebase it: {why}",
                          "run.py close 1 again later; or rebase worktree-task-1 by hand, then run.py close 1"))
        self.assertEqual(self.meta(task)["host_rebase"], head)
        new = self.host_rebases()  # the host did the rebase after all
        self.fake_host(head=new, merge_state="UNKNOWN")
        line = self.one(self.events("record"), "pr-rebased")
        self.assertEqual((line["detail"], line["next"]),
                         (f"{self.label()} head is {new[:7]}: the host rebased {head[:7]}; not checked yet",
                          "run.py close 1 (checks that the change is the same and records the new head)"))
        events = self.events("close", str(task))
        self.assertEqual(self.one(events, "rebased")["detail"], f"onto main at {new[:7]} on the host; same change as {head[:7]}")
        meta = self.meta(task)
        self.assertEqual((meta["verdict_ref"], meta["pushed"]), (new, new))
        self.assertNotIn("host_rebase", meta)
        self.assertEqual(len(self.update_calls()), 1)

    # --- 0.27.1: a rebase by someone else with the same change (#138), and [merge] after_rebase (#139)

    def after_rebase(self, command, catch_up="host"):
        self.write_config(f'[merge]\nmode = "pr"\nhost = "{self.host}"\ncatch_up = "{catch_up}"\nafter_rebase = \'{command}\'\n')

    def no_check_worktree(self):
        self.assertNotIn("after-rebase", self.git("worktree", "list"))
        self.assertFalse(os.path.exists(os.path.join(self.root, ".claude", "worktrees", "after-rebase-1")))

    def by_someone_else(self, events):
        return [e for e in self.named(events, "rebased") if "by someone else" in e["detail"]]

    def test_139_a_failing_check_after_a_local_rebase_restores_the_head(self):
        task, wt, head = self.published()
        self.after_rebase("echo boom >&2; exit 3", catch_up="local")
        self.advance_main()
        self.fake_host(head=head, merge_state="BEHIND")
        events = self.events("close", str(task))
        conflict = self.one(events, "conflict")
        self.assertIn("after_rebase failed after rebasing worktree-task-1 onto origin/main: `echo boom >&2; exit 3` "
                      f"exited 3: boom; restored {head[:7]}", conflict["detail"])
        self.assertIn("run.py round 1 rebase", conflict["next"])
        self.assertEqual(self.named(events, "rebased") + self.named(events, "pushed"), [])
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=wt), head)
        self.assertEqual(self.git("status", "--porcelain", cwd=wt), "")
        meta = self.meta(task)
        self.assertEqual((meta["pushed"], meta["verdict_ref"], self.remote_sha()), (head, head, head))

    def test_138_a_lease_push_over_a_rebase_that_loses_the_race_is_refused(self):
        task, wt, head = self.pr_task(verify_mode=f"ci:{self.ci}")
        self.fake_host(head=head, merge_state="UNKNOWN", runs=[{"id": 11, "state": "failure"}])
        self.ok("verify", str(task))
        self.ok("close", str(task))
        self.advance_main()
        new = self.host_rebases()
        other = os.path.join(self.dir, "other")
        subprocess.run(["git", "clone", "-q", self.origin, other], check=True)
        for key, value in (("user.name", "t"), ("user.email", "t@example.com"), ("commit.gpgsign", "false")):
            self.git("config", key, value, cwd=other)
        self.git("checkout", "-q", "-b", "task-1", "origin/task-1", cwd=other)
        stranger = self.commit_file("stranger.txt", "x\n", cwd=other)
        count = os.path.join(self.dir, "pushes")
        hook = os.path.join(self.root, ".git", "hooks", "pre-push")
        with open(hook, "w") as fh:  # the second push of close (the lease at the rebase) meets a push of someone else
            fh.write(f"#!/bin/sh\nn=$(cat {count} 2>/dev/null || echo 0); n=$((n+1)); echo $n > {count}\n"
                     f"[ $n -eq 2 ] && env -u GIT_DIR -u GIT_WORK_TREE git -C {other} push -q origin task-1\nexit 0\n")
        os.chmod(hook, 0o755)
        self.ok("launch", str(task))
        head2 = self.wt_commit(wt, "two.txt")
        self.pass_report(task, attempt=2, wt=wt, head=head2)
        self.agents(self.finished("task-1"), self.finished("task-1", 2))
        self.fake_host(head=head2, merge_state="UNKNOWN")
        events = self.events("close", str(task), "--verdict", "test-verified", "--ran", "x")
        self.assertIn(f"origin/task-1 is not at {new[:7]}; someone else pushed", self.one(events, "push-refused")["detail"])
        self.assertEqual((self.meta(task)["pushed"], self.remote_sha()), (head, stranger))

    def test_139_a_cached_result_is_not_run_again_and_a_leftover_folder_is_cleared(self):
        task, wt, head = self.published()
        log = os.path.join(self.dir, "check.log")
        self.after_rebase(f"echo x >> {log}; test ! -f moved.txt")
        self.advance_main()
        new = self.host_rebases()
        self.fake_host(head=new, merge_state="UNKNOWN")
        leftover = os.path.join(self.root, ".claude", "worktrees", "after-rebase-1")
        os.makedirs(leftover)
        with open(os.path.join(leftover, "junk.txt"), "w") as fh:
            fh.write("x\n")
        for _ in range(2):
            self.one(self.events("record"), "conflict")
            self.no_check_worktree()
        with open(log) as fh:
            self.assertEqual(len(fh.readlines()), 1)

    def test_139_a_check_that_cannot_run_is_not_a_conflict_and_is_not_cached(self):
        task, wt, head = self.published()
        self.after_rebase("test ! -f moved.txt")
        self.advance_main()
        new = self.host_rebases()
        self.fake_host(head=new, merge_state="UNKNOWN")
        folder = os.path.join(self.root, ".claude", "worktrees")
        os.makedirs(folder, exist_ok=True)
        os.chmod(folder, 0o500)
        self.addCleanup(self.open_folder, folder)
        events = self.events("record")
        self.assertIn("not checked: git worktree add failed", self.one(events, "pr-rebased")["detail"])
        self.assertEqual(self.named(events, "conflict") + self.by_someone_else(events), [])
        self.assertEqual(self.meta(task)["pushed"], head)
        os.chmod(folder, 0o755)
        self.one(self.events("record"), "conflict")  # it runs now, and the failure is real

    def test_139_a_timeout_kills_the_process_group(self):
        import run as runner
        pidfile = os.path.join(self.dir, "pid")
        fake = types.SimpleNamespace(config={"merge": {"after_rebase": f"echo $$ > {pidfile}; sleep 30 | cat"}})
        with unittest.mock.patch.object(runner, "AFTER_REBASE_TIMEOUT", 1):
            state, why = runner.after_rebase_check(fake, self.dir)
        self.assertEqual(state, runner.CHECK_SKIPPED)
        self.assertIn("ran longer than 1 seconds", why)
        with open(pidfile) as fh:
            pid = int(fh.read())
        for _ in range(50):
            try:
                os.killpg(pid, 0)
            except (ProcessLookupError, PermissionError):  # EPERM: the id was reused by a group that is not ours
                return
            time.sleep(0.1)
        self.fail("a child of the check still runs")

    def test_138_a_target_that_cannot_be_fetched_reads_as_a_changed_head(self):
        import run as runner
        with unittest.mock.patch.object(runner, "fetch_head", return_value=""), \
                unittest.mock.patch.object(runner, "same_change", side_effect=runner.Refused("git fetch failed")):
            self.assertFalse(runner.foreign_rebase_of(None, {"meta": {"pushed": "a" * 40}}, "b" * 40))

    def test_103_a_push_that_exits_0_and_leaves_the_remote_unchanged_is_push_failed(self):
        task, wt, head = self.published()
        self.local_catch_up()
        self.advance_main()
        self.fake_silent_push()
        self.fake_host(head=head, merge_state="BEHIND")
        events = self.events("close", str(task))
        failed = self.one(events, "push-failed")
        self.assertIn(f"git said: git exited 0 but no ref status for task-1 ", failed["detail"])
        self.assertIn("(a dropped connection during a long pre-push hook?)", failed["detail"])
        self.assertEqual(self.named(events, "push-refused"), [])
        self.assertEqual((self.meta(task)["pushed"], self.remote_sha()), (head, head))

    def test_103_a_dirty_task_worktree_pushes_from_the_root(self):
        task, wt, head = self.pr_task()
        self.log_push_dirs()
        with open(os.path.join(wt, "out.txt"), "a") as fh:  # an edit to a tracked file after the verdict
            fh.write("more\n")
        self.fake_host(head=head, merge_state="UNKNOWN")
        self.events("verify", str(task), "--ci-ref")
        self.assertEqual([os.path.realpath(d) for d in self.push_dirs()], [os.path.realpath(self.root)])

    # --- operator notices (notify-queue)

    def queue(self):
        return self.named(self.events("notify-queue"), "notify")

    def test_notify_a_closed_request_is_queued_once_even_after_the_queue_is_cleared(self):
        task, wt, head = self.published()
        self.orders("MERGE: verified branches into main\n")
        self.fake_host(head=head, state="CLOSED")
        self.ok("record")
        self.ok("record")
        (item,) = self.queue()
        self.assertEqual((item["task"], item["detail"]),
                         (task, f"[pr-closed] Task #{task}: {self.label()} closed without a merge"))
        self.assertEqual(item["next"], "reopen the request on the host, or tell the Manager to redo or drop the task")
        self.events("notify-queue", "--clear")
        self.ok("record")
        self.assertEqual(self.queue(), [])

    def test_notify_a_failed_push_is_queued_with_the_hook_line(self):
        task, wt, head = self.published()
        self.local_catch_up()
        self.advance_main()
        hook = os.path.join(self.root, ".git", "hooks", "pre-push")
        with open(hook, "w") as fh:
            fh.write("#!/bin/sh\necho 'pre-push: refused' >&2\nexit 1\n")
        os.chmod(hook, 0o755)
        self.fake_host(head=head, merge_state="BEHIND")
        self.ok("close", str(task))
        (item,) = self.queue()
        self.assertEqual((item["task"], item["detail"].split(";")[0]),
                         (task, f"[push-failed] Task #{task}: the push to origin/task-1 did not reach the remote"))
        self.assertIn("pre-push: refused", item["detail"])
        self.assertEqual(item["next"], "fix the push on the machine, or tell the Manager to retry")  # operator text, not `run.py close`

class MessagingTest(Base):
    """agentic-team 0.16.0: the Manager and a worker message each other through Taskgraph rows. Launch side first."""

    def setUp(self):
        super().setUp()
        self.managers = [Doorbell(pid=1111), Doorbell(pid=2222)]  # two Manager sessions: live sockets, which a brief may name
        self.SOCK, self.SOCK2 = self.managers[0].path, self.managers[1].path

    def tearDown(self):
        for bell in self.managers:
            bell.close()
        super().tearDown()

    def with_socket(self, path=None):
        return dict(self.env, CLAUDE_CODE_MESSAGING_SOCKET=path or self.SOCK)

    def ctx(self, task=1, attempt=1):
        with open(self.inbox_file(f"{task}-{attempt}.ctx.json")) as fh:
            return json.load(fh)

    def test_01_launch_writes_the_attempt_context_and_passes_the_hooks(self):
        task = self.add_task()
        self.ok("launch", str(task))
        ctx = self.ctx()
        self.assertEqual(ctx, {"python": sys.executable, "tg": TG, "db": self.db, "project": "demo", "task": 1, "attempt": 1,
                               "by": "task-1-1", "asks_cap": 3, "lock": os.path.join(self.root, ".agentic-team", "locks", "task-1.lock"),
                               "run_dir": os.path.join(self.root, ".agentic-team"), "scope": "src/", "inbox_dir": os.path.join(self.root, ".agentic-team", "inbox"),
                               "report_checks": {"armed": []}})
        argv = self.calls("--bg")[0]
        self.assertEqual(argv[argv.index("--settings") + 1], self.worker_settings(1, 1))
        self.assertEqual(argv.index("--settings"), argv.index("--name") + 2)  # right after --name, before the brief

    def test_02_the_settings_hold_cross_session_inbound_only_for_a_bypass_worker(self):
        for mode, bypass in (("auto", False), ("bypassPermissions", True)):
            with self.subTest(mode):
                self.fresh()
                self.write_config(sessions=f'permission_mode = "{mode}"\n')
                self.ok("launch", str(self.add_task()))
                settings = json.loads(self.calls("--bg")[0][self.calls("--bg")[0].index("--settings") + 1])
                self.assertEqual("crossSessionInbound" in settings, bypass)
                self.assertEqual(set(settings["hooks"]), {"SessionStart"})
                start = settings["hooks"]["SessionStart"][0]
                self.assertEqual(start["matcher"], "startup|resume|fork")

    def test_03_a_verifier_gets_no_hooks_no_mailbox_and_no_settings(self):
        task = self.running_task()
        self.add_result(task, "PASS", f"Task: 1\nStatus: PASS\nHead: {self.git('rev-parse', 'HEAD')}\n")
        self.agents(self.finished("task-1"))
        self.ok("verify", str(task))
        argv = self.calls("--bg")[0]
        self.assertEqual(argv[argv.index("--settings") + 1], self.verifier_settings())
        brief = argv[-1]
        self.assertIn("## MAILBOX\n\nNone. You file no question and take no message", brief)
        self.assertNotIn("mailbox.py", self.section(brief, "REPORT").split("check-report")[0])
        self.assertNotIn("--mailbox", brief)
        self.assertFalse(os.path.exists(self.inbox_file("1-1.ctx.json")))

    def test_05_the_ask_cap_comes_from_the_task_meta_the_tier_and_the_config(self):
        cases = ((dict(), "", 3), (dict(asks=0), "", 0), (dict(asks=1), "", 1), (dict(tier="mechanical"), "", 0),
                 (dict(tier="mechanical", asks=2), "", 2), (dict(), "[messaging]\nasks_per_attempt = 5\n", 5),
                 (dict(), "[messaging]\nasks_per_attempt = 0\n", 0))
        for meta, extra, want in cases:
            with self.subTest(meta=meta, config=extra):
                self.fresh()
                self.write_config(extra)
                task = self.add_task(**meta)
                mailbox = self.section(self.brief(task), "MAILBOX")
                if want:
                    self.assertIn(f"at most {want} question{'s' * (want != 1)}", mailbox)
                else:
                    self.assertIn("Ask. This task allows no asks. Do not ask.", mailbox)
                    self.assertNotIn(" ask --file ", mailbox)
                self.ok("launch", str(task))
                self.assertEqual(self.ctx()["asks_cap"], want)

    def test_06_notify_to_notes_the_managers_socket_and_no_brief_names_it(self):
        task = self.add_task()
        self.ok("notify-to", "manager-7")
        self.assertEqual(self.one(self.events("notify-to", "manager-7", env=self.with_socket()), "notify-to")["detail"],
                         f"manager-7, at uds:{self.SOCK}")
        with open(self.inbox_file("manager.addr").replace("inbox/", "")) as fh:
            self.assertEqual(json.load(fh)["socket"], self.SOCK)
        brief = self.brief(task)
        self.assertNotIn("SendMessage", brief)
        self.assertNotIn(self.SOCK, brief)
        self.assertNotIn("asked #<ask id>", self.section(brief, "MAILBOX"))

    def test_r4_9_a_stale_manager_socket_is_not_named_by_notify_to(self):
        self.managers[0].refuse()  # the Manager's session ended: the file stays, nothing listens
        events = self.events("notify-to", "manager-7", env=self.with_socket())
        self.assertEqual(self.one(events, "notify-to")["detail"], "manager-7")
        os.remove(self.SOCK)  # the socket file is gone too
        self.assertEqual(self.one(self.events("notify-to", "manager-7"), "notify-to")["detail"], "manager-7")
        with open(os.path.join(self.root, ".agentic-team", "manager.addr")) as fh:
            self.assertEqual(json.load(fh)["socket"], self.SOCK)  # the file itself is left for the next record to replace

    def test_07_run_py_writes_the_manager_address_except_for_wait_and_a_dry_run(self):
        path = os.path.join(self.root, ".agentic-team", "manager.addr")
        task = self.add_task()
        self.ok("launch", str(task), "--dry-run", env=self.with_socket())
        self.ok("record")  # no socket variable
        self.assertFalse(os.path.exists(path))
        self.agents(self.row("task-1"))
        self.running_task()
        proc = self.start_wait("--timeout", "1")
        self.end_wait(proc)
        self.assertFalse(os.path.exists(path))
        out = subprocess.run([sys.executable, RUN, "--root", self.root, "--tg", TG, "wait", "--interval", "0.2",
                              "--timeout", "1"], capture_output=True, text=True, cwd=self.dir, env=self.with_socket())
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertFalse(os.path.exists(path))
        self.ok("record", env=self.with_socket())
        with open(path) as fh:
            self.assertEqual(json.load(fh)["socket"], self.SOCK)
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)

    def test_08_the_session_id_of_the_row_is_recorded_when_the_row_has_one(self):
        task = self.add_task()
        uuid = "3fa9c1d2-0b7e-4c55-9a11-6d2f8e0b1c44"
        self.ok("launch", str(task), env=dict(self.env, FAKE_CLAUDE_BG_ROW=json.dumps(self.row("task-1", sessionId=uuid))))
        self.assertEqual(self.meta(task)["sessions"][0]["sessionId"], uuid)
        other = self.add_task("Other")  # a row with no sessionId: the entry is what it always was
        self.ok("launch", str(other))
        self.assertNotIn("sessionId", self.meta(other)["sessions"][0])

    def test_09_a_relaunch_of_an_attempt_drops_the_old_socket_address(self):
        task = self.add_task()
        os.makedirs(os.path.dirname(self.inbox_file("x")))
        with open(self.inbox_file("1-1.addr"), "w") as fh:
            json.dump({"socket": "/tmp/x.sock", "session_id": "old", "at": 1}, fh)
        self.ok("launch", str(task))
        self.assertFalse(os.path.exists(self.inbox_file("1-1.addr")))

    def test_10_check_report_names_a_steer_with_no_ack_and_stays_quiet_without_one(self):
        task = self.running_task()
        report = os.path.join(self.dir, "report.md")
        with open(report, "w") as fh:
            fh.write(f"Task: 1\nStatus: PASS\nSummary: s\nCheckpoint: {CHECKPOINT}\n")
        ctx = self.inbox_file("1-1.ctx.json")
        os.makedirs(os.path.dirname(ctx))
        with open(ctx, "w") as fh:
            json.dump({"python": sys.executable, "tg": TG, "db": self.db, "project": "demo", "task": task, "attempt": 1,
                       "by": "task-1-1", "asks_cap": 3, "scope": "src/", "inbox_dir": os.path.dirname(ctx),
                       "lock": os.path.join(self.dir, "task.lock")}, fh)
        self.assertEqual(self.ok("check-report", report, "--mailbox", ctx).stdout, "ok\n")
        steer = self.add_result(task, "SENT", "Steer: use v2\nKind: info\n", kind="steer", by="manager")["id"]
        self.tg("edit", str(task), "--meta", "mailbox=" + json.dumps({str(steer): {"kind": "steer", "attempt": 1}}))
        out = self.run_cmd("check-report", report, "--mailbox", ctx)
        self.assertEqual(out.returncode, 2)
        self.assertIn(f"steer #{steer} has no ack", out.stderr)
        self.assertEqual(self.ok("check-report", report).stdout, "ok\n")  # no --mailbox: what it always did
        self.add_result(task, "SEEN", f"Re: #{steer}\nAction: switch\n", kind="ack", by="task-1-1")
        self.assertEqual(self.ok("check-report", report, "--mailbox", ctx).stdout, "ok\n")
        os.remove(ctx)  # an unreadable context degrades to the plain check
        self.assertEqual(self.ok("check-report", report, "--mailbox", ctx).stdout, "ok\n")


UUID1 = "3fa9c1d2-0b7e-4c55-9a11-6d2f8e0b1c44"


class DeliveryTest(Base):
    """Asks, answers, steers and their delivery, for a worker whose Manager runs under the config folder c2 (the fake
    claude keeps one session list per CLAUDE_CONFIG_DIR). Every socket here is a fake server in a temp folder."""

    def setUp(self):
        super().setUp()
        self.c2 = os.path.join(self.dir, "claude-2")
        os.makedirs(self.c2)
        self.env["CLAUDE_CONFIG_DIR"] = self.c2
        self.env["FAKE_CLAUDE_STRICT_IDS"] = "1"  # stop of a session that the list does not have fails
        self.env["FAKE_CLAUDE_STOP_CLEARS_STATUS"] = "1"  # like the real CLI: after `claude stop` the row has no process
        self.write_config(sessions="max_parallel = 3\n")
        self.bells = []

    def tearDown(self):
        for bell in self.bells:
            bell.close()
        super().tearDown()

    # --- fixtures

    def agents(self, *rows):
        with open(os.path.join(self.c2, "agents.json"), "w") as fh:
            json.dump(list(rows), fh)

    def worker(self, attempt=1, status="idle", state="blocked", transcript=True, sid=UUID1, **row_extra):
        """A task whose attempt `attempt` runs under c2: its `sessions` entry (with the full session id), its row in
        c2's session list, and the transcript that --resume needs."""
        task = self.running_task(attempt=attempt, sessions=[{**self.entry(1, attempt), "sessionId": sid}])
        self.agents(self.row("task-1", attempt, status=status, state=state, sessionId=sid, **row_extra))
        if transcript:
            folder = os.path.join(self.c2, "projects", re.sub(r"[^A-Za-z0-9]", "-", self.task_wt(task)))
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, sid + ".jsonl"), "w") as fh:
                fh.write(transcript_text(1))
        return task

    def ask(self, task=1, attempt=1, body="Question: Which endpoint?\nOptions: v1, v2\nDefault: v2\nBlocking: yes\nWhy: both\n"):
        return self.add_result(task, "OPEN", body, kind="ask", attempt=attempt, by=f"task-{task}-{attempt}")["id"]

    def ack(self, row_id, task=1, attempt=1, action="doing it"):
        return self.add_result(task, "SEEN", f"Re: #{row_id}\nAction: {action}\n", kind="ack", attempt=attempt, by=f"task-{task}-{attempt}")

    def text_file(self, text, name="a.md"):
        path = os.path.join(self.dir, name)
        with open(path, "w") as fh:
            fh.write(text)
        return path

    def bell(self):
        bell = Doorbell()
        self.bells.append(bell)
        return bell

    def checkin(self, bell, task=1, attempt=1, session_id=UUID1, at=None):
        """What the SessionStart hook writes: where the session listens."""
        os.makedirs(self.inbox_file("x").rsplit("/", 1)[0], exist_ok=True)
        with open(self.inbox_file(f"{task}-{attempt}.addr"), "w") as fh:
            json.dump({"socket": bell.path, "session_id": session_id, "at": time.time() if at is None else at}, fh)

    def old(self, minutes):
        return (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def mailbox_meta(self, task=1):
        return self.meta(task).get("mailbox") or {}

    def set_mailbox(self, task, table):
        self.tg("edit", str(task), "--meta", "mailbox=" + json.dumps(table))

    def calls_in(self, command, directory):
        """The logged claude calls of `command` made under one CLAUDE_CONFIG_DIR: [(argv, cwd)]."""
        with open(self.log + ".dirs") as fh:
            found = [json.loads(line) for line in fh if line.strip()]
        return [(c["argv"], c["cwd"]) for c in found if c["argv"] and c["argv"][0] == command and c["dir"] == directory]

    def doorbell(self, row_id, kind, task=1, attempt=1):
        return (f"agentic-team: task {task} attempt {attempt} has message #{row_id} ({kind}). Run: "
                f'"{sys.executable}" "{self.MAILBOX_PY}" --ctx "{self.inbox_file(f"{task}-{attempt}.ctx.json")}" inbox')

    def stopped_ids(self):
        path = os.path.join(self.root, ".agentic-team", "stopped-sessions")
        if not os.path.isfile(path):
            return []
        with open(path) as fh:
            return fh.read().split()

    def resumes(self):
        return [c for c in self.calls("--bg") if "--resume" in c]

    # --- T3: a waiting worker is not dead and not stuck

    # --- T4, T6: answer

    def test_t4_answer_from_a_decision_copies_its_notes_and_marks_the_source(self):
        task = self.worker()
        ask = self.ask()
        decision = self.tg("add", "Which endpoint?", "--type", "decision", "--meta", f"ask={ask}", "decider=operator",
                           "--notes", "Use v1: the client is pinned.")["id"]
        out = self.run_cmd("answer", str(task), "--ask", str(ask), "--decision", str(decision))
        self.assertEqual(out.returncode, 2)  # not done yet
        self.assertIn("is not a decision that is done", out.stderr)
        self.tg("done", str(decision))
        self.assertEqual(self.run_cmd("answer", str(task), "--decision", str(self.add_task("Other"))).returncode, 2)
        events = self.events("answer", str(task), "--decision", str(decision))
        answer = [r for r in self.results(task) if r["kind"] == "answer"][0]
        self.assertEqual((answer["author"], answer["status"], answer["attempt"]), ("manager", "ANSWERED", 1))
        self.assertEqual(answer["body"], f"Re: #{ask}\nAnswer: Use v1: the client is pinned.\nSource: decision #{decision}\n")
        self.assertIn(f"#{answer['id']} answers ask #{ask} (decision #{decision})", self.one(events, "answered")["detail"])
        self.assertEqual(list(self.mailbox_meta(task)), [str(answer["id"])])

    def test_t4_a_decision_made_for_another_ask_is_refused(self):
        task = self.worker()
        self.ask()
        decision = self.tg("add", "Q", "--type", "decision", "--meta", "ask=999", "--notes", "x")["id"]
        self.tg("done", str(decision))
        out = self.run_cmd("answer", str(task), "--decision", str(decision))
        self.assertEqual(out.returncode, 2)
        self.assertIn("was not made for ask", out.stderr)
        self.assertEqual([r for r in self.results(task) if r["kind"] == "answer"], [])

    # --- T5: due

    def test_t5_an_ask_past_its_due_time_prints_ask_due_with_the_default_hint_and_files_nothing(self):
        task = self.worker()
        ask = self.ask(body="Question: q\nOptions: a, b\nDefault: b\nBlocking: yes\n")
        self.assertEqual(self.named(self.events("record"), "ask-due"), [])
        with sqlite3.connect(self.db) as conn:  # the ask was filed 90 minutes ago
            conn.execute("UPDATE results SET at=? WHERE id=?", (self.old(90), ask))
        before = self.results(task)
        due = self.one(self.events("record"), "ask-due")
        self.assertEqual(due["detail"], f"#{ask} has had no answer for 60 minutes")
        self.assertEqual(due["next"], f"run.py answer {task} --ask {ask} --default (the worker's Default: b)")
        self.assertEqual(self.results(task), before)  # run.py never decides
        self.assertEqual(self.calls("stop"), [])

    # --- T7: steer

    # --- T8: the socket

    def busy_worker_with_socket(self, **extra):
        """A busy worker with a process, a check-in file for its session, and a fake socket."""
        task = self.worker(status="busy", state="working", pid=4242, startedAt=(time.time() - 60) * 1000, **extra)
        bell = self.bell()
        self.checkin(bell)
        return task, bell

    def test_t8_a_steer_is_posted_to_the_socket_of_a_busy_worker_without_a_restart(self):
        task, bell = self.busy_worker_with_socket()
        events = self.events("steer", str(task), "--file", self.text_file("use v2"), "--kind", "redirect")
        (row,) = [r for r in self.results(task) if r["kind"] == "steer"]
        self.assertEqual((row["author"], row["status"], row["body"]), ("manager", "SENT", "Steer: use v2\nKind: redirect\n"))
        self.assertEqual(bell.wait_for(1), [{"type": "user", "message": {"role": "user", "content": self.doorbell(row["id"], "steer")}}])
        self.assertIn("posted to its socket; the worker's ack proves delivery", self.one(events, "steered")["detail"])
        self.assertEqual((self.calls("stop"), self.resumes()), ([], []))
        entry = self.mailbox_meta(task)[str(row["id"])]
        self.assertEqual((entry["via"], entry["kind"], entry["attempt"]), ("socket", "steer", 1))

    def test_t8_an_answer_wakes_an_idle_worker_through_its_socket(self):
        task = self.worker(status="idle", state="blocked", pid=4242, startedAt=(time.time() - 60) * 1000)
        bell = self.bell()
        self.checkin(bell)
        self.ask()
        self.ok("answer", str(task), "--file", self.text_file("v2"))
        (answer,) = [r for r in self.results(task) if r["kind"] == "answer"]
        self.assertEqual(bell.wait_for(1)[0]["message"]["content"], self.doorbell(answer["id"], "answer"))
        self.assertEqual((self.calls("stop"), self.resumes()), ([], []))
        self.assertEqual(self.named(self.events("record"), "asking"), [])  # answered: the ask is settled

    def test_t8_a_checkin_for_another_session_or_older_than_the_row_is_not_used(self):
        cases = {"another session": dict(session_id="some-other-uuid"), "older than the row's start": dict(at=time.time() - 3600)}
        for name, kwargs in cases.items():
            with self.subTest(name):
                self.fresh()
                task = self.worker(status="idle", pid=4242, startedAt=(time.time() - 60) * 1000)
                bell = self.bell()
                self.checkin(bell, **kwargs)
                self.ask()
                events = self.events("answer", str(task), "--file", self.text_file("v2"))
                time.sleep(0.2)
                self.assertEqual(bell.lines, [])  # never posted to a socket whose session was not matched
                fallback = self.one(events, "deliver-fallback")
                self.assertIn("the socket post did not work (the check-in file is stale or for another session)", fallback["detail"])
                self.assertEqual(len(self.resumes()), 1)  # the fallback: stop plus resume
                self.assertEqual(self.mailbox_meta(task)[str(self.results(task)[-1]["id"])]["via"], "resume")

    def test_t8_a_refused_or_missing_socket_falls_back_to_resume(self):
        for name, break_it, reason in (("refused", lambda bell: bell.refuse(), "Connection refused"),
                                       ("gone", lambda bell: bell.close(), "No such file or directory")):
            with self.subTest(name):
                self.fresh()
                task, bell = self.busy_worker_with_socket()
                self.agents(self.row("task-1", status="idle", state="blocked", sessionId=UUID1, pid=4242,
                                        startedAt=(time.time() - 60) * 1000))
                break_it(bell)
                self.ask()
                events = self.events("answer", str(task), "--file", self.text_file("v2"))
                detail = self.one(events, "deliver-fallback")["detail"]
                self.assertIn("the socket post did not work", detail)
                self.assertIn(reason, detail)
                self.assertEqual(len(self.resumes()), 1)
                self.assertEqual(len(self.calls("stop")), 1)

    def test_t8_a_stale_checkin_file_of_an_earlier_attempt_is_never_used(self):
        task = self.worker(attempt=2, status="idle", pid=4242, startedAt=(time.time() - 60) * 1000)
        bell = self.bell()
        self.checkin(bell, attempt=1)  # attempt 1 left its address; attempt 2 has not checked in
        self.ask(attempt=2)
        self.ok("answer", str(task), "--file", self.text_file("v2"))
        time.sleep(0.2)
        self.assertEqual(bell.lines, [])
        self.assertEqual(len(self.resumes()), 1)
        # even the same session id in attempt 1's file does not count for attempt 2: the file is named by attempt
        self.assertTrue(os.path.exists(self.inbox_file("1-1.addr")))

    def posted(self, minutes, **row):
        """An answer that was posted to the socket `minutes` ago and has no ack; the worker's row is `row`. (task, bell, key)"""
        task, bell = self.busy_worker_with_socket()
        self.agents(self.row("task-1", sessionId=UUID1, pid=4242, startedAt=(time.time() - 60) * 1000, **row))
        self.ask()
        self.ok("answer", str(task), "--file", self.text_file("v2"))
        self.assertEqual(len(bell.wait_for(1)), 1)
        self.late(task, minutes)
        return task, bell, list(self.mailbox_meta(task))[0]

    def late(self, task, minutes):
        """Every delivery of the task happened `minutes` ago."""
        self.set_mailbox(task, {k: {**e, "at": self.old(minutes), "filed": self.old(minutes)} for k, e in self.mailbox_meta(task).items()})

    def test_t8b_a_post_with_no_ack_is_delivered_once_more_by_a_resume(self):
        task, bell, key = self.posted(5, status="idle", state="blocked")
        self.assertEqual(self.mailbox_meta(task)[key]["via"], "socket")
        events = self.events("record")  # still waiting for the ack
        self.assertEqual((self.named(events, "deliver-fallback"), self.resumes()), ([], []))
        self.late(task, 30)
        events = self.events("record")
        self.assertIn("no ack 10 minutes after the socket post; resuming the session", self.one(events, "deliver-fallback")["detail"])
        self.assertEqual((len(self.calls("stop")), len(self.resumes())), (1, 1))
        self.assertEqual(self.mailbox_meta(task)[key]["via"], "resume")
        self.assertEqual(len(bell.lines), 1)  # not posted a second time

    def test_t8b_a_busy_worker_with_an_unacked_post_is_not_stopped_until_it_is_idle_or_interrupted(self):
        task, bell, key = self.posted(30, status="busy", state="working")
        for _ in range(2):
            pending = self.one(self.events("record"), "steer-pending")
            self.assertIn("was posted and has no ack after 10 minutes", pending["detail"])
            self.assertEqual(pending["next"], f"run.py steer {task} --file <same text> --interrupt, to stop and resume the worker")
        self.assertEqual((self.calls("stop"), self.resumes(), len(bell.lines)), ([], [], 1))
        self.assertEqual(self.mailbox_meta(task)[key]["via"], "socket")
        self.agents(self.row("task-1", status="idle", state="blocked", sessionId=UUID1, pid=4242, startedAt=(time.time() - 60) * 1000))
        self.events("record")  # its turn ended
        self.assertEqual((len(self.resumes()), len(bell.lines)), (1, 1))
        self.assertEqual(self.mailbox_meta(task)[key]["via"], "resume")

    def test_t8b_a_stop_that_does_not_end_the_process_keeps_the_post_state(self):
        task, bell, key = self.posted(30, status="idle", state="blocked")
        env = {k: v for k, v in self.env.items() if k != "FAKE_CLAUDE_STOP_CLEARS_STATUS"}  # the row keeps its pid
        self.events("record", env=env)
        self.assertEqual((self.mailbox_meta(task)[key]["via"], self.resumes()), ("socket", []))
        self.events("record")  # the next record tries the resume again, and never a second post
        self.assertEqual((self.mailbox_meta(task)[key]["via"], len(self.resumes()), len(bell.lines)), ("resume", 1, 1))

    def test_t8b_one_resume_delivers_every_open_row_of_the_attempt(self):
        task, bell = self.busy_worker_with_socket()
        for text in ("one", "two"):
            self.ok("steer", str(task), "--file", self.text_file(text))
        self.assertEqual(len(bell.wait_for(2)), 2)
        self.late(task, 30)
        self.agents(self.row("task-1", status="idle", state="blocked", sessionId=UUID1, pid=4242, startedAt=(time.time() - 60) * 1000))
        events = self.events("record")
        self.assertEqual(self.named(events, "steer-pending"), [])
        self.assertEqual(len(self.resumes()), 1)
        self.assertEqual([e["via"] for e in self.mailbox_meta(task).values()], ["resume", "resume"])

    def test_an_entry_of_an_older_version_is_delivered_once(self):
        old = {"tries": 3, "hook": True, "socket_failed": True}
        for via, posts, resumes in (("pending", 1, 0), ("socket", 0, 1), ("resume", 0, 0)):
            with self.subTest(via):
                self.fresh()
                shape = {"status": "busy", "state": "working"} if via == "resume" else {"status": "idle", "state": "blocked"}
                task = self.worker(**shape, pid=4242, startedAt=(time.time() - 60) * 1000)
                bell = self.bell()
                self.checkin(bell)
                steer = self.add_result(task, "SENT", "Steer: x\nKind: info\n", kind="steer", by="manager")["id"]
                self.set_mailbox(task, {str(steer): {"kind": "steer", "attempt": 1, "via": via, "filed": self.old(30), "at": self.old(30), **old}})
                for _ in range(2):
                    self.events("record")
                bell.wait_for(posts)
                self.assertEqual((len(bell.lines), len(self.resumes())), (posts, resumes))
                self.assertIn(f"#{steer} steer SENT by manager [", self.one(self.events("inbox", str(task)), "message")["detail"])
                self.ack(steer)
                self.one(self.events("record"), "steer-seen")

    def test_a_manager_on_another_account_carries_the_thread_and_leaves_the_session_alone(self):
        for how in ("a pending steer", "a posted steer", "an answer"):
            with self.subTest(how):
                self.fresh()
                task = self.worker(status="busy", state="working", pid=4242, startedAt=(time.time() - 60) * 1000)
                bell = self.bell()
                self.checkin(bell)
                ask = self.ask()
                if how != "an answer":
                    steer = self.add_result(task, "SENT", "Steer: use v2\nKind: redirect\n", kind="steer", by="manager")["id"]
                    self.set_mailbox(task, {str(steer): {"kind": "steer", "attempt": 1, "via": "socket" if "posted" in how else "pending",
                                                         "filed": self.old(30), "at": self.old(30)}})
                other = os.path.join(self.dir, "claude-other")  # no transcript of the session
                os.makedirs(other, exist_ok=True)
                env = dict(self.env, CLAUDE_CONFIG_DIR=other)
                self.agents()  # `claude agents` lists the sessions of the Manager's own account only
                events = self.events("record", env=env) if how != "an answer" else self.events(
                    "answer", str(task), "--file", self.text_file("use v2"), env=env)
                self.one(events, "died")
                self.assertEqual([r["status"] for r in self.results(task) if r["kind"] == "task"], ["DIED"])
                self.assertEqual((bell.lines, self.resumes(), self.calls("stop")), ([], [], []))
                self.ok("launch", str(task), env=env)
                brief = self.calls("--bg")[-1][-1]
                self.assertIn("### Open thread of attempt 1", brief)
                self.assertIn(f"Ask #{ask} (", brief)
                self.assertIn("use v2", brief)
                self.assertEqual(self.resumes(), [])

    # --- T8c: a failed resume is the only DIED

    # --- T9, T10: stop plus resume

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root writes a read-only file")
    def test_t9_a_read_only_exclude_leaves_the_process_running_and_the_message_pending(self):
        task = self.worker(status="idle", state="blocked", pid=4242)
        self.ask()
        exclude = os.path.join(self.root, ".git", "info", "exclude")
        os.makedirs(os.path.dirname(exclude), exist_ok=True)
        with open(exclude, "a"):
            pass
        os.chmod(exclude, 0o444)
        self.addCleanup(lambda: os.path.exists(exclude) and os.chmod(exclude, 0o644))
        events = self.events("answer", str(task), "--file", self.text_file("v2"))
        self.assertTrue(any(f"cannot write {exclude}" in e["detail"] for e in self.named(events, "deliver-fallback")))
        self.assertEqual(self.calls_in("stop", self.c2), [])
        self.assertEqual(self.resumes(), [])
        (answer,) = [r for r in self.results(task) if r["kind"] == "answer"]
        self.assertEqual(self.mailbox_meta(task)[str(answer["id"])]["via"], "pending")

    def test_t9_a_stop_that_leaves_the_process_alive_is_not_resumed(self):
        task = self.worker(status="idle", state="blocked", pid=4242)
        self.ask()
        env = {k: v for k, v in self.env.items() if k != "FAKE_CLAUDE_STOP_CLEARS_STATUS"}  # the row keeps its pid
        events = self.events("answer", str(task), "--file", self.text_file("v2"), env=env)
        self.assertEqual(len([e for e in self.named(events, "deliver-fallback") if "did not exit after claude stop" in e["detail"]]), 1)
        self.assertEqual(self.resumes(), [])
        self.assertEqual(list(self.mailbox_meta(task).values())[0]["via"], "pending")

    # --- T11, T12: a busy worker with no address, acks

    def test_t11_a_pending_message_is_posted_once_the_worker_checks_in(self):
        for name, refused in (("no address", False), ("a refused post", True)):
            with self.subTest(name):
                self.fresh()
                task = self.worker(status="busy", state="working", pid=4242, startedAt=(time.time() - 60) * 1000)
                if refused:
                    gone = self.bell()
                    self.checkin(gone)
                    gone.refuse()
                self.ok("steer", str(task), "--file", self.text_file("use v2"))
                (row,) = [r for r in self.results(task) if r["kind"] == "steer"]
                self.assertEqual(self.mailbox_meta(task)[str(row["id"])]["via"], "pending")
                bell = self.bell()
                self.checkin(bell)
                for _ in range(2):
                    self.events("record")
                self.assertEqual(bell.wait_for(1), [{"type": "user", "message": {"role": "user", "content": self.doorbell(row["id"], "steer")}}])
                self.assertEqual(self.mailbox_meta(task)[str(row["id"])]["via"], "socket")
                self.assertEqual((self.calls("stop"), self.resumes()), ([], []))

    def test_t11_an_interrupt_posts_nothing_and_resumes_a_busy_worker(self):
        task, bell = self.busy_worker_with_socket()
        events = self.events("steer", str(task), "--file", self.text_file("stop that"), "--interrupt")
        self.assertIn("the session was resumed with the doorbell", self.one(events, "steered")["detail"])
        self.assertEqual((bell.lines, len(self.calls("stop")), len(self.resumes())), ([], 1, 1))

    # --- T13: carried

    def test_t13_a_settled_thread_is_not_pasted_and_an_answered_unacked_ask_is(self):
        task = self.worker(status=None, state="done")
        ask = self.ask()
        self.ok("answer", str(task), "--file", self.text_file("v2"))
        (answer,) = [r for r in self.results(task) if r["kind"] == "answer"]
        self.add_result(task, "ISSUES", "Task: 1\nStatus: ISSUES\nCheckpoint: x\n")
        self.agents(self.finished("task-1"))
        text = self.section(self.brief(task), "CONTEXT")
        self.assertIn(f"Ask #{ask} (answered, not acked):", text)
        self.assertIn(f"Answer #{answer['id']} by manager:\nRe: #{ask}", text)
        self.ack(answer["id"])
        self.assertNotIn("Open thread", self.section(self.brief(task), "CONTEXT"))

    # --- the fixes of the model check (agentic-team/model/mailbox)

    def test_fix03_a_pending_row_of_an_ended_attempt_is_carried_and_never_rung_into_a_later_attempt(self):
        import run as runmod
        task = self.worker(attempt=2, status="busy", state="working", pid=4242, startedAt=(time.time() - 60) * 1000)
        bell = self.bell()
        self.checkin(bell, attempt=2)
        old = self.add_result(task, "SENT", "Steer: for attempt 1\nKind: info\n", kind="steer", attempt=1, by="manager")
        self.set_mailbox(task, {str(old["id"]): {"kind": "steer", "attempt": 1, "via": "pending", "filed": self.old(30)}})
        with unittest.mock.patch.dict(os.environ, self.env):
            run = runmod.Run(types.SimpleNamespace(root=self.root, json=True, tg=TG, run_dir=None))
            self.assertEqual(runmod.deliver(run, run.show(task), old), "carried")
            run.board.flush()
        time.sleep(0.2)
        self.assertEqual((bell.lines, self.resumes(), self.calls("stop")), ([], [], []))
        self.assertTrue(self.mailbox_meta(task)[str(old["id"])]["carried"])

    def test_fix10_every_command_that_changes_a_task_waits_for_its_lock(self):
        task = self.worker(status="busy", state="working", pid=4242)
        text = self.text_file("x")
        commands = {"launch": [], "adopt": ["--branch", "none", "--head", "abcdef1"], "verify": [], "close": [], "merged": [],
                    "stop": [], "abandon": ["died", "--why", "tested"], "answer": ["--file", text], "steer": ["--file", text]}
        self.assertEqual(set(commands), set(("launch", "adopt", "verify", "close", "merged", "stop", "abandon", "answer", "steer")))
        for command, args in commands.items():
            with self.subTest(command):
                holder = self.hold_lock("task-1.lock")
                try:
                    start = time.monotonic()
                    self.run_cmd(command, str(task), *args)  # whatever it decides, it first waits for the lock
                    self.assertGreater(time.monotonic() - start, 0.6, command)
                finally:
                    self.release(holder)
        self.assertEqual(len([r for r in self.results(task) if r["kind"] == "steer"]), 0)  # none of them filed a steer: answer and steer refused or came after

    def test_fix10_the_lock_is_re_entrant_and_record_waits_for_it(self):
        task = self.worker(status="busy", state="working", pid=4242)
        self.ok("steer", str(task), "--file", self.text_file("x"))  # steer holds the lock and delivers inside it
        self.assertEqual(len([r for r in self.results(task) if r["kind"] == "steer"]), 1)
        holder = self.hold_lock("task-1.lock")
        try:
            start = time.monotonic()
            self.ok("record")  # deliver inside record runs inside record's lock
            self.assertGreater(time.monotonic() - start, 0.6)
        finally:
            self.release(holder)
        self.assertTrue(os.path.isfile(os.path.join(self.root, ".agentic-team", "locks", "task-1.lock")))

    def test_r4_6_a_lock_held_past_the_wait_skips_that_task_in_record_and_goes_on(self):
        first = self.running_task()
        second = self.add_task("Second", start=True, attempt=1)
        self.record_sessions(second, {**self.entry(second, 1), "worktree": f"task-{second}", "id": f"sess-task-{second}-1"})
        self.agents(self.row("task-1"), self.row(f"task-{second}"))
        holder = self.hold_lock("task-1.lock", 4)
        try:
            events = self.events("record", env=dict(self.env, AGENTIC_TEAM_LOCK_SECONDS="1"))  # exit 0
        finally:
            self.release(holder)
        locked = self.one(events, "locked")
        self.assertEqual((locked["task"], locked["detail"]), (first, "held by another run.py; record skips it this time"))
        self.assertEqual([e["task"] for e in self.named(events, "running")], [second])  # the others are drained
        self.assertIn("slots", [e["event"] for e in events])

    def test_r4_7_record_skips_a_task_that_is_no_longer_in_progress_after_the_wait(self):
        first = self.running_task()
        self.agents(self.row("task-1"))
        holder = self.hold_lock("task-1.lock", 3)  # a close holds the task
        proc = subprocess.Popen([sys.executable, RUN, "--root", self.root, "--tg", TG, "--json", "record"],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=self.dir,
                                env=dict(self.env, AGENTIC_TEAM_LOCK_SECONDS="60"))
        time.sleep(1)
        self.tg("done", str(first))  # the close finishes the task while record waits
        self.release(holder)
        out, err = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 0, err)
        events = json.loads(out)
        self.assertEqual([e["event"] for e in events if e["task"] == first], [])  # no `running`, no `died`: it is not in progress

    def test_b3b_record_reads_the_rows_and_the_meta_of_a_task_again_after_the_wait(self):
        for what in ("rows", "meta"):
            with self.subTest(what):
                self.fresh()
                first = self.running_task()
                self.agents(self.row("task-1"))
                holder = self.hold_lock("task-1.lock", 3)
                proc = subprocess.Popen([sys.executable, RUN, "--root", self.root, "--tg", TG, "--json", "record"],
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=self.dir,
                                        env=dict(self.env, AGENTIC_TEAM_LOCK_SECONDS="60"))
                time.sleep(1)
                if what == "rows":  # the worker filed its report while record waited
                    self.add_result(first, "PASS", f"Task: 1\nStatus: PASS\nHead: {self.git('rev-parse', 'HEAD')}\n")
                else:  # the operator abandoned the task meanwhile
                    self.tg("edit", str(first), "--meta", "abandoned=\"died\"")
                self.release(holder)
                out, err = proc.communicate(timeout=60)
                self.assertEqual(proc.returncode, 0, err)
                names = [e["event"] for e in json.loads(out) if e["task"] == first]
                self.assertEqual(names, ["arrived"] if what == "rows" else [])  # not `running`: the snapshot was old

    def test_r4_8_the_stopped_sessions_file_has_its_own_lock(self):
        task = self.worker(status="busy", state="working", pid=4242)
        holder = self.hold_lock("stopped-sessions.lock")  # another task's command is rewriting the file
        try:
            start = time.monotonic()
            self.ok("stop", str(task))  # appends the stopped id once the file is free
            self.assertGreater(time.monotonic() - start, 0.6)
        finally:
            self.release(holder)
        self.assertEqual(self.stopped_ids(), ["sess-task-1-1"])

    # --- fix round 2: the resume on the real CLI, and the review findings

    def checkin_ctx(self, task=1, attempt=1):
        """The context file that the saved SessionStart hook reads (the worker() fixture does not run a launch)."""
        os.makedirs(os.path.dirname(self.inbox_file("x")), exist_ok=True)
        with open(self.inbox_file(f"{task}-{attempt}.ctx.json"), "w") as fh:
            json.dump({"python": sys.executable, "tg": TG, "db": self.db, "project": "demo", "task": task, "attempt": attempt,
                       "by": f"task-{task}-{attempt}", "asks_cap": 3, "scope": "src/", "inbox_dir": os.path.dirname(self.inbox_file("x")),
                       "lock": os.path.join(self.dir, "task.lock")}, fh)

    def test_a3_the_old_socket_address_goes_before_the_resume_and_the_hook_of_the_copy_writes_a_new_one(self):
        task = self.worker(status=None, state="done", startedAt=(time.time() - 600) * 1000)
        self.checkin_ctx()
        old, new = self.bell(), Doorbell(pid=4300)
        self.bells.append(new)
        self.checkin(old)  # the old process's address, not older than the row's start
        self.ask()
        env = dict(self.env, FAKE_CLAUDE_WAKE_SOCKET=new.path)
        self.ok("answer", str(task), "--file", self.text_file("v2"), env=env)
        with open(self.inbox_file("1-1.addr")) as fh:
            addr = json.load(fh)
        self.assertEqual((addr["socket"], addr["session_id"]), (new.path, "copy-" + UUID1))  # written by the SessionStart of the copy
        # without the hook (a CLI that did not run it) the old address is simply gone: nothing is posted to it
        self.fresh()
        task = self.worker(status=None, state="done")
        self.checkin(old)
        self.ask()
        self.ok("answer", str(task), "--file", self.text_file("v2"))
        self.assertFalse(os.path.exists(self.inbox_file("1-1.addr")))
        time.sleep(0.2)
        self.assertEqual(old.lines, [])

    def test_b2_a_settled_ask_of_an_earlier_attempt_is_not_pasted_as_open(self):
        task = self.worker(status=None, state="done")
        ask = self.ask()
        self.ok("answer", str(task), "--file", self.text_file("v2"))
        (answer,) = [r for r in self.results(task) if r["kind"] == "answer"]
        self.ack(answer["id"])
        self.add_result(task, "ISSUES", "Task: 1\nStatus: ISSUES\nCheckpoint: x\n", attempt=1)
        self.agents(self.finished("task-1", 1))
        self.ok("launch", str(task))  # attempt 2: the entries of attempt 1 are pruned from the meta
        self.assertNotIn("mailbox", self.meta(task))
        self.add_result(task, "ISSUES", "Task: 1\nStatus: ISSUES\nCheckpoint: x\n", attempt=2)
        self.agents(self.finished("task-1", 1), self.finished("task-1", 2))
        brief = self.brief(task, "--no-premise", "unrelated")  # attempt 3
        self.assertIn("Attempt 3.", brief)
        self.assertNotIn("Open thread", brief)
        self.assertNotIn(f"Ask #{ask}", brief)
        # abandon drops the table too; the thread of the last attempt is read from the rows
        self.ok("launch", str(task), "--no-premise", "unrelated")
        self.add_result(task, "ISSUES", "Task: 1\nStatus: ISSUES\nCheckpoint: x\n", attempt=3)
        self.agents(*[self.finished("task-1", n) for n in (1, 2, 3)])
        self.ok("abandon", str(task), "died", "--why", "tested")
        self.assertNotIn("mailbox", self.meta(task))
        self.assertNotIn("Open thread", self.brief(task, "--attempt", "4", "--no-premise", "unrelated"))

    def test_b4_the_salvage_refusal_names_the_findings_an_ack_leaves_out(self):
        task = self.worker(status="busy", state="working", pid=4242)
        self.ok("steer", str(task), "--file", self.text_file("x"), "--interrupt")
        (steer,) = [r for r in self.results(task) if r["kind"] == "steer"]
        with sqlite3.connect(self.db) as conn:  # the shape of the one steer that run.py revise files
            conn.execute("UPDATE results SET body=? WHERE id=?", ("Steer: 2 blocking findings of verify #9\nKind: finding\n"
                         "Revision: 1 (verify #9)\nF1: blocking: a\nF2: blocking: b\n", steer["id"]))
        self.add_result(task, "SEEN", f"Re: #{steer['id']}\nAction: one line per finding: F1\nF1: fix a\n", kind="ack",
                        by="task-1-1")
        report = os.path.join(self.wt_path("task-1"), ".agentic-team", "report-task-1-1.md")
        os.makedirs(os.path.dirname(report), exist_ok=True)
        with open(report, "w") as fh:
            fh.write(f"Task: 1\nStatus: PASS\nCheckpoint: {CHECKPOINT}\n")
        self.agents(self.row("task-1", status=None, state="done", sessionId=UUID1))
        events = self.events("record")
        self.assertEqual(self.named(events, "salvaged"), [])
        self.assertIn(f"a report was found, but steer #{steer['id']} has no ack that names each of its findings "
                      "(missing: F2;", self.results(task)[-1]["body"])

    def test_b4_a_report_is_not_salvaged_while_a_steer_has_no_ack(self):
        task = self.worker(status="busy", state="working", pid=4242)
        self.ok("steer", str(task), "--file", self.text_file("x"), "--interrupt")  # resumed: delivered, not acked
        (steer,) = [r for r in self.results(task) if r["kind"] == "steer"]
        report = os.path.join(self.wt_path("task-1"), ".agentic-team", "report-task-1-1.md")
        os.makedirs(os.path.dirname(report), exist_ok=True)
        with open(report, "w") as fh:
            fh.write(f"Task: 1\nStatus: PASS\nCheckpoint: {CHECKPOINT}\n")
        self.agents(self.row("task-1", status=None, state="done", sessionId=UUID1))  # it ended with a report file
        events = self.events("record")
        self.assertEqual(self.named(events, "salvaged"), [])
        died = self.one(events, "died")
        self.assertEqual([(r["status"], r["author"]) for r in self.results(task) if r["kind"] == "task"], [("DIED", "manager")])
        self.assertIn(f"a report was found, but steer #{steer['id']} has no ack", self.results(task)[-1]["body"])
        self.assertTrue(self.mailbox_meta(task)[str(steer["id"])]["carried"])
        self.assertIn("run.py launch", died["next"])
        # with the steer acked, the same report is salvaged as before
        self.fresh()
        task = self.worker(status="busy", state="working", pid=4242)
        self.ok("steer", str(task), "--file", self.text_file("x"), "--interrupt")
        (steer,) = [r for r in self.results(task) if r["kind"] == "steer"]
        self.ack(steer["id"])
        report = os.path.join(self.wt_path("task-1"), ".agentic-team", "report-task-1-1.md")
        os.makedirs(os.path.dirname(report), exist_ok=True)
        with open(report, "w") as fh:
            fh.write(f"Task: 1\nStatus: PASS\nCheckpoint: {CHECKPOINT}\n")
        self.agents(self.row("task-1", status=None, state="done", sessionId=UUID1))
        self.one(self.events("record"), "salvaged")

    def test_b5_an_address_from_before_the_last_start_is_never_posted_to(self):
        task = self.worker(status="busy", state="working", pid=4300, startedAt=time.time() * 1000)  # a wake changes the row's start
        other = Doorbell(pid=4242)  # the old process's path, now of another process
        self.bells.append(other)
        self.checkin(other, at=time.time() - 60)
        events = self.events("steer", str(task), "--file", self.text_file("use v2"))
        time.sleep(0.2)
        self.assertEqual(other.lines, [])
        self.assertIn("the check-in file is stale", self.one(events, "deliver-fallback")["detail"])

    def test_r4_3_steer_and_answer_never_stop_or_resume_a_worker_that_waits_on_a_prompt(self):
        task = self.worker(status="waiting", state="working", pid=4242, waitingFor="Bash permission", startedAt=(time.time() - 60) * 1000)
        bell = self.bell()
        self.checkin(bell)
        ask = self.ask()
        for command, args in (("steer", ["--file", self.text_file("a")]), ("steer", ["--file", self.text_file("b"), "--interrupt"]),
                              ("answer", ["--ask", str(ask), "--file", self.text_file("c")])):
            events = self.events(command, str(task), *args)
            fallback = self.one(events, "deliver-fallback")
            self.assertIn("the worker waits on a permission prompt", fallback["detail"])
            self.assertEqual(fallback["next"], "claude attach sess-task-1-1")
        time.sleep(0.2)
        self.assertEqual((bell.lines, self.resumes(), self.calls("stop")), ([], [], []))
        entries = self.mailbox_meta(task)
        self.assertEqual({e["via"] for e in entries.values()}, {"pending"})

    def test_b7_only_record_launch_and_notify_to_note_the_managers_socket(self):
        path = os.path.join(self.root, ".agentic-team", "manager.addr")
        env = dict(self.env, CLAUDE_CODE_MESSAGING_SOCKET="/tmp/at-test-manager.sock")
        task = self.worker(status="busy", state="working", pid=4242)
        text = self.text_file("x")
        self.ok("status", env=env)
        self.ok("inbox", str(task), env=env)
        self.ok("steer", str(task), "--file", text, "--by", "operator", env=env)  # from an operator's own Claude session
        self.assertFalse(os.path.exists(path))
        self.ok("record", env=env)
        with open(path) as fh:
            self.assertEqual(json.load(fh)["socket"], "/tmp/at-test-manager.sock")
        os.remove(path)
        self.ok("notify-to", "m", env=env)
        self.assertTrue(os.path.exists(path))
        os.remove(path)
        self.ok("launch", str(self.add_task("Second")), env=env)
        self.assertTrue(os.path.exists(path))

    # --- fix round 3

    def test_r3_2_a_missing_address_skips_the_socket_for_that_try_only(self):
        task = self.worker(status="idle", state="blocked", pid=4242, startedAt=(time.time() - 60) * 1000)
        ask = self.ask()
        events = self.events("answer", str(task), "--file", self.text_file("v2"))  # no check-in file yet
        self.assertIn("no check-in file", self.one(events, "deliver-fallback")["detail"])
        (answer,) = [r for r in self.results(task) if r["kind"] == "answer"]
        bell = self.bell()
        self.checkin(bell)  # a fresh check-in appears
        self.agents(self.row("task-1", status="busy", state="working", sessionId=UUID1, pid=4242, startedAt=(time.time() - 60) * 1000))
        self.ack(answer["id"])
        self.ok("steer", str(task), "--file", self.text_file("now"))  # a new row: it posts to the socket
        self.assertEqual(len(bell.wait_for(1)), 1)
        self.assertEqual(len(self.resumes()), 1)  # only the first answer was resumed
        self.assertTrue(ask)

    def test_r3_5_stop_accepts_a_parked_or_failed_session_that_holds_an_open_thread(self):
        for state in ("done", "failed"):
            with self.subTest(state):
                self.fresh()
                task = self.worker(status=None, state=state)
                ask = self.ask()
                events = self.events("stop", str(task))
                self.assertEqual(self.calls("stop"), [])  # nothing to kill
                self.assertIn("counts toward the cap", self.one(events, "stopped")["detail"])
                self.assertEqual([r["status"] for r in self.results(task) if r["kind"] == "task"], ["STOPPED"])
                self.assertTrue(self.mailbox_meta(task)[str(ask)]["carried"])
        self.fresh()  # with no open thread a finished row still has nothing to stop
        task = self.worker(status=None, state="done")
        self.assertEqual(self.run_cmd("stop", str(task)).returncode, 2)

    # --- fix round 4

    def test_r4_1_a_listed_row_is_still_carried_after_the_prune_and_after_an_abandon(self):
        task = self.worker(status="busy", state="working", pid=4242)
        self.ok("steer", str(task), "--file", self.text_file("use v2"))
        (steer,) = [r for r in self.results(task) if r["kind"] == "steer"]
        self.assertEqual(self.meta(task)["mailbox_ids"], {"1": [steer["id"]]})
        self.add_result(task, "ISSUES", "Task: 1\nStatus: ISSUES\nCheckpoint: x\n")
        self.agents(self.finished("task-1", 1))
        self.ok("abandon", str(task), "died", "--why", "tested")  # drops the delivery state; the listed ids stay
        self.assertNotIn("mailbox", self.meta(task))
        self.assertEqual(self.meta(task)["mailbox_ids"], {"1": [steer["id"]]})
        self.ok("launch", str(task), "--attempt", "2")
        self.assertIn(f"Steer #{steer['id']} by manager (not acked):\nSteer: use v2", self.calls("--bg")[-1][-1])
        self.assertEqual(self.meta(task)["mailbox_ids"], {"1": [steer["id"]]})  # a launch never prunes it

    def test_r4_2_a_removed_job_with_an_open_ask_holds_and_is_resumed_with_the_launch_flags(self):
        task = self.worker(status=None, state="done")
        ask = self.ask()
        self.agents()  # `claude rm`: the row is gone, the transcript stays
        events = self.events("record")
        self.one(events, "asked")
        self.assertEqual(self.named(events, "died"), [])  # the conversation exists: not dead
        self.assertEqual([r["status"] for r in self.results(task) if r["kind"] == "task"], [])
        env = dict(self.env, FAKE_CLAUDE_REMOVED_ID="sess-task-1-1")
        events = self.events("answer", str(task), "--file", self.text_file("v2"), env=env)
        (answer,) = [r for r in self.results(task) if r["kind"] == "answer"]
        (argv, cwd) = [(a, c) for a, c in self.calls_in("--bg", self.c2) if "--resume" in a][0]
        self.assertEqual(argv, ["--bg", "--resume", UUID1, "--agent", "agentic-team:worker", "--model", "sonnet", "--effort", "high",
                                "--permission-mode", "auto", "--name", "task-1-1", "--settings", self.worker_settings(1, 1),
                                self.doorbell(answer["id"], "answer")])  # the flags a launch passes, but no --worktree
        self.assertEqual(os.path.realpath(cwd), os.path.realpath(self.wt_path("task-1")))
        self.assertIn("the session was resumed with the doorbell", self.one(events, "answered")["detail"])
        self.assertEqual([e["id"] for e in self.meta(task)["sessions"]], ["sess-task-1-1"])  # the same id: no copy entry
        self.assertEqual(self.mailbox_meta(task)[str(answer["id"])]["via"], "resume")
        self.assertEqual(self.one(self.events("record"), "running")["session"], "sess-task-1-1")  # the row is listed again
        self.ack(answer["id"])
        self.assertEqual(self.one(self.events("record"), "answer-seen")["task"], task)
        self.assertTrue(ask)

    def test_r4_2_stop_accepts_the_recorded_session_of_a_removed_job_that_holds_a_thread(self):
        task = self.worker(status=None, state="done")
        ask = self.ask()
        self.agents()
        events = self.events("stop", str(task))
        self.assertEqual(self.calls("stop"), [])  # nothing to kill
        self.assertIn("counts toward the cap", self.one(events, "stopped")["detail"])
        self.assertEqual([r["status"] for r in self.results(task) if r["kind"] == "task"], ["STOPPED"])
        self.assertTrue(self.mailbox_meta(task)[str(ask)]["carried"])

    def test_r4_2_abandon_of_a_parked_asker_ends_the_attempt_so_launch_with_attempt_works(self):
        task = self.worker(status=None, state="done")
        ask = self.ask()
        self.agents()  # and its job is removed too
        self.ok("abandon", str(task), "died", "--why", "tested")
        self.assertEqual([(r["status"], r["author"]) for r in self.results(task) if r["kind"] == "task"], [("ABANDONED", "manager")])
        self.ok("launch", str(task), "--attempt", "2")
        self.assertIn(f"Ask #{ask} (OPEN):", self.calls("--bg")[-1][-1])

    def test_r4_4_a_worker_resumed_in_this_command_holds_while_the_cli_row_lags(self):
        task = self.worker(status=None, state="stopped")  # the measured shape: no status, no pid
        self.ask()
        self.ok("answer", str(task), "--file", self.text_file("v2"), env=dict(self.env, FAKE_CLAUDE_RESUME_FAIL="Credit balance is too low"))
        self.assertEqual(len(self.resumes()), 1)  # that resume failed softly: the answer is pending
        events = self.events("record", env=dict(self.env, FAKE_CLAUDE_RESUME_LAGS="1"))  # the next `agents` read lacks the copy
        self.assertEqual(len(self.resumes()), 2)
        self.assertEqual(self.named(events, "died"), [])
        self.assertEqual([r["status"] for r in self.results(task) if r["kind"] == "task"], [])
        self.assertEqual(self.one(self.events("record"), "running")["session"], "sess-copy")  # the row is listed

    def test_r4_stopped_shape_state_stopped_no_status_no_pid(self):
        """The row that `claude stop` leaves, as measured: state stopped, no status, no pid. A parked asker is held, an
        answer resumes it, and stop and abandon accept it."""
        task = self.worker(status=None, state="stopped")
        ask = self.ask()
        events = self.events("record")
        self.one(events, "asked")
        self.assertEqual(self.named(events, "died"), [])
        self.ok("answer", str(task), "--file", self.text_file("v2"))
        self.assertEqual(self.calls("stop"), [])
        self.assertEqual(len(self.resumes()), 1)
        self.fresh()
        task = self.worker(status=None, state="stopped")
        self.ask()
        self.assertIn("counts toward the cap", self.one(self.events("stop", str(task)), "stopped")["detail"])
        self.fresh()
        task = self.worker(status=None, state="stopped")
        self.ask()
        self.ok("abandon", str(task), "died", "--why", "tested")
        self.assertEqual([r["status"] for r in self.results(task) if r["kind"] == "task"], ["ABANDONED"])
        self.assertTrue(ask)

    # --- T15: wait reads Taskgraph on its own, shorter interval

    def test_t15_wait_wakes_within_one_tg_interval_on_a_new_ask_row(self):
        task = self.worker(status="idle", state="blocked", pid=4242)
        log = os.path.join(self.dir, "wait.log")
        proc = subprocess.Popen([sys.executable, RUN, "--root", self.root, "--tg", TG, "--json", "wait", "--interval", "600",
                                 "--tg-interval", "0.2", "--timeout", "60"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, cwd=self.dir, env=dict(self.env, FAKE_CLAUDE_LOG=log))
        end = time.time() + 30
        while not os.path.isfile(log) and time.time() < end:  # its starting state is read once it has listed the sessions
            time.sleep(0.05)
        self.assertTrue(os.path.isfile(log))
        started = time.time()
        ask = self.ask()
        out, err = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 0, err)
        self.assertLess(time.time() - started, 10)  # --interval is 600: only the Taskgraph read can have seen it
        (event,) = json.loads(out)
        self.assertEqual((event["event"], event["task"], event["detail"]), ("changed", task, f"new result #{ask}: ask OPEN"))
        with open(log) as fh:
            self.assertEqual(sum(1 for line in fh if line.startswith('["agents"')), 1)  # listed once; never again

    def test_t15_the_tg_interval_comes_from_the_config_and_must_be_positive(self):
        self.running_task()
        self.agents(self.row("task-1"))
        out = self.run_cmd("wait", "--tg-interval", "0", "--timeout", "1")
        self.assertEqual(out.returncode, 2)
        self.assertIn("--tg-interval", out.stderr)

    # --- run state: launch, cleanup, abandon

    # --- the Manager's view

    def test_inbox_shows_the_thread_and_the_delivery_state(self):
        self.assertEqual(self.one(self.events("inbox", str(self.running_task())), "inbox")["detail"], "no messages")
        self.fresh()
        task = self.worker(status=None, state="done")
        ask = self.ask()
        self.ok("answer", str(task), "--file", self.text_file("v2"))
        (answer,) = [r for r in self.results(task) if r["kind"] == "answer"]
        lines = [e["detail"] for e in self.named(self.events("inbox", str(task)), "message")]
        self.assertEqual(lines, [f"#{ask} ask OPEN by task-1-1: Which endpoint?",
                                 f"#{answer['id']} answer ANSWERED by manager [resume]: re #{ask}: v2"])
        self.ack(answer["id"], action="use v2")
        lines = [e["detail"] for e in self.named(self.events("inbox", str(task)), "message")]
        self.assertTrue(lines[1].endswith("[acked]: re #%d: v2" % ask), lines)
        self.assertEqual(lines[2], f"#{self.results(task)[-1]['id']} ack SEEN by task-1-1: re #{answer['id']}: use v2")
        before = (self.results(task), self.meta(task))
        self.events("inbox", str(task))
        self.assertEqual((self.results(task), self.meta(task)), before)  # read only

    # --- 0.17.0: a rowless resume keeps the tier that launch stored

    def rowless_resume(self, *launch_flags, role_files=(), hooks="", **meta):
        """Launch on c2, lose the job (`claude rm`; the transcript stays), answer an ask: the resume passes the launch flags.
        Returns the argv of that resume. The judgement tier is opus at max effort, so the effort shows which tier ran."""
        self.write_config('[models]\njudgement = { model = "opus", effort = "max" }\n' + hooks,
                          sessions="max_parallel = 3\n")
        for name, tier in role_files:
            folder = os.path.join(self.root, ".claude", "agentic-team", "roles")
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, name + ".md"), "w") as fh:
                fh.write(f"---\nfits: x\ntier: {tier}\n---\n\n## Method\n\nDo it.\n")
        task = self.add_task(**meta)
        self.ok("launch", str(task), *launch_flags)
        for name, _ in role_files:  # the role file is gone before the resume
            os.remove(os.path.join(self.root, ".claude", "agentic-team", "roles", name + ".md"))
        entries = self.meta(task)["sessions"]
        entries[0]["sessionId"] = UUID1
        self.record_sessions(task, *entries)
        folder = os.path.join(self.c2, "projects", re.sub(r"[^A-Za-z0-9]", "-", self.task_wt(task)))
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, UUID1 + ".jsonl"), "w") as fh:
            fh.write(transcript_text(1))
        self.agents()
        self.ask(task)
        self.events("record")
        env = dict(self.env, FAKE_CLAUDE_REMOVED_ID="sess-task-1-1")
        self.events("answer", str(task), "--file", self.text_file("v2"), env=env)
        (argv,) = [a for a, _ in self.calls_in("--bg", self.c2) if "--resume" in a]
        return argv

    def test_r17_a_task_with_no_role_or_tier_resumes_as_before(self):
        argv = self.rowless_resume()
        self.assertEqual((argv[argv.index("--model") + 1], argv[argv.index("--effort") + 1]), ("sonnet", "high"))

    # --- 0.29.0: worker hooks

    HOOKS_ON = "[hooks]\nenabled = true\n"

    def settings_of(self, argv):
        return json.loads(argv[argv.index("--settings") + 1])

    def test_h2_hooks_on_a_launch_passes_the_worker_hooks_and_writes_their_config(self):
        self.write_config(self.HOOKS_ON + 'commands = ["make test*"]\npassthrough_chars = 500\n')
        self.ok("launch", str(self.add_task()))
        settings = self.settings_of(self.calls("--bg")[0])
        hooks_dir = os.path.join(os.path.dirname(HERE), "scripts", "hooks")
        cfg_file = os.path.join(self.root, ".agentic-team", "hooks", "task-1-1.json")
        (pre,) = settings["hooks"]["PreToolUse"]
        self.assertEqual(pre["matcher"], "Bash")
        self.assertEqual(pre["hooks"][0]["command"], sys.executable)
        self.assertEqual(pre["hooks"][0]["args"], ["-S", os.path.join(hooks_dir, "layered.py"), "pre", "--config", cfg_file])
        (precompact,) = settings["hooks"]["PreCompact"]
        self.assertEqual(precompact["hooks"][0]["args"], ["-S", os.path.join(hooks_dir, "compact.py"), "--config", cfg_file])
        self.assertEqual([e.get("matcher") for e in settings["hooks"]["SessionStart"]], ["startup|resume|fork", "compact"])
        self.assertEqual(settings["hooks"]["SessionStart"][1]["hooks"][0]["args"][1], os.path.join(hooks_dir, "compact.py"))
        for entry in (pre, precompact, settings["hooks"]["SessionStart"][1]):
            self.assertTrue(os.path.isfile(entry["hooks"][0]["args"][1]))
        with open(cfg_file) as fh:
            cfg = json.load(fh)
        self.assertEqual((cfg["task"], cfg["attempt"], cfg["commands"], cfg["passthrough_chars"], cfg["layered"],
                          cfg["compact_pins"], cfg["summarize_fallback"]), (1, 1, ["make test*"], 500, True, True, False))
        self.assertEqual(cfg["brief"], os.path.join(self.root, ".agentic-team", "briefs", "task-1-1.md"))
        self.assertEqual(cfg["ctx"], os.path.join(self.root, ".agentic-team", "inbox", "1-1.ctx.json"))
        self.assertEqual(cfg["saved_dir"], os.path.join(self.wt_path("task-1"), ".agentic-team-scratch", "hook-output"))
        self.assertTrue(os.path.isfile(cfg["brief"]))

    def test_h3_each_hook_has_its_own_switch(self):
        self.write_config(self.HOOKS_ON + "layered = false\n")
        self.ok("launch", str(self.add_task()))
        self.assertEqual(set(self.settings_of(self.calls("--bg")[0])["hooks"]), {"SessionStart", "PreCompact"})
        self.fresh()
        self.write_config(self.HOOKS_ON + "compact_pins = false\n")
        self.ok("launch", str(self.add_task()))
        settings = self.settings_of(self.calls("--bg")[0])
        self.assertEqual(set(settings["hooks"]), {"SessionStart", "PreToolUse"})
        self.assertEqual(len(settings["hooks"]["SessionStart"]), 1)

def transcript_text(tokens):
    return transcript(tokens)



class LostCacheTest(Base):
    """#123: on the Taskgraph GitHub backend `sessions` and `session` stay in this machine's cache. A task in progress
    whose cache lost them (a new machine, a cleared ~/.taskgraph) is rebuilt from `claude agents`, and never read as dead
    without a row or a result."""

    def setUp(self):
        super().setUp()
        self.gh_env, self.gh_tg = self.github_store()

    def gh(self, *args):
        return self.events(*args, env=self.gh_env, tg=self.gh_tg)

    def gh_run(self, *args):
        return self.run_cmd(*args, env=self.gh_env, tg=self.gh_tg)

    def lost_task(self):
        """A task in progress at attempt 1 whose `sessions` and `session` meta are gone, with its worktree."""
        task = self.add_task(start=True, attempt=1)
        self.task_wt(task)
        return task

    def test_a_live_row_in_the_task_folder_rebuilds_sessions_and_the_worker_runs_on(self):
        task = self.lost_task()
        self.agents(self.row("task-1", name="task-1-1", sessionId=UUID1))
        events = self.gh("record")
        self.assertIn("rebuilt it from 1 `claude agents` row(s) (sess-task-1-1)", self.one(events, "sessions-restored")["detail"])
        self.assertEqual(self.one(events, "running")["session"], "sess-task-1-1")
        meta = self.meta(task)
        self.assertEqual(meta["sessions"], [{"id": "sess-task-1-1", "kind": "task", "attempt": 1, "name": "task-1-1",
                                             "worktree": "task-1", "sessionId": UUID1}])
        self.assertEqual(meta["session"], "task-1-1")
        again = self.gh("record")
        self.assertEqual(self.named(again, "sessions-restored"), [])
        self.one(again, "running")

    def test_a_parked_worker_stopped_at_the_root_is_tied_by_its_name_and_not_filed_died(self):
        task = self.lost_task()
        other = os.path.join(self.dir, "other-repo")  # the same session name in another repository counts for nothing
        self.agents({"id": "sess-a", "name": "task-1-1", "cwd": self.root, "state": "stopped", "sessionId": UUID1},
                    {"id": "sess-b", "name": "task-1-1", "cwd": other, "state": "stopped"})
        ask = self.add_result(task, "OPEN", "Question: Which endpoint?\nDefault: v2\nBlocking: yes\nWhy: both\n",
                              kind="ask", by="task-1-1")["id"]
        events = self.gh("record")
        self.one(events, "sessions-restored")
        self.assertIn(f"#{ask} by task-1-1", self.one(events, "asked")["detail"])
        self.assertEqual(self.named(events, "died"), [])
        self.assertEqual([r["status"] for r in self.results(task)], ["OPEN"])
        self.assertEqual(self.meta(task)["sessions"], [{"id": "sess-a", "kind": "task", "attempt": 1, "name": "task-1-1",
                                                        "worktree": "task-1", "sessionId": UUID1}])

    def test_no_row_and_no_result_is_not_read_as_dead_and_launch_is_refused_with_the_way_out(self):
        task = self.lost_task()
        self.agents()
        events = self.gh("record")
        lost = self.one(events, "sessions-lost")
        self.assertIn("its worker may run on another machine", lost["detail"])
        self.assertIn("tg edit 1 --meta sessions='[]' and run.py record", lost["next"])
        for name in ("died", "sessions-restored"):
            self.assertEqual(self.named(events, name), [])
        self.assertEqual(self.results(task), [])
        self.assertNotIn("sessions", self.meta(task))
        out = self.gh_run("launch", str(task))
        self.assertEqual(out.returncode, 2)
        self.assertIn("its worker may run on another machine", out.stderr)
        self.assertEqual(self.calls("--bg"), [])
        self.tg("edit", str(task), "--meta", "sessions=[]")  # the operator's call: the worker is gone
        self.one(self.gh("record"), "died")

    def test_an_attempt_with_a_result_gets_an_empty_list_and_its_commands_work(self):
        task = self.lost_task()
        self.pass_report(task)
        self.agents()
        out = self.gh_run("verify", str(task), "--dry-run")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.meta(task)["sessions"], [])
        self.assertNotIn("session", self.meta(task))


class PhaseTest(Base):
    """0.19.0 (#97): a closed task is done only once its change is merged, and the `phase` meta says where a task is.
    The test names follow the cases of the design review."""

    def passed(self, row=None):
        """A running task whose worker passed, local mode. Returns (task, worktree, head)."""
        task = self.running_task()
        wt, head = self.pass_report(task)
        self.agents(row or self.finished("task-1"))
        return task, wt, head

    def closed_local(self):
        """Closed with no MERGE order: it waits for the merge."""
        task, wt, head = self.passed()
        self.ok("close", str(task), "--verdict", "test-verified", "--ran", "make test")
        return task, wt, head

    def closed_pr(self, later=False):
        """Closed in pr mode with an open request (state UNKNOWN). Returns (task, head, dependent task or None)."""
        task, wt, head = self.pr_task()
        dependent = self.add_task("Next", depends=(task,)) if later else None
        self.fake_host(head=head, merge_state="UNKNOWN")
        self.ok("close", str(task), "--verdict", "test-verified", "--ran", "make test")
        return task, head, dependent

    def ready_ids(self):
        return [t["id"] for t in self.tg("ready")]

    def assert_merged(self, task, by):
        meta = self.meta(task)
        self.assertEqual((self.status_of(task), meta["phase"], meta["merged_by"]), ("done", "merged", by))
        self.assertTrue(meta["merged_at"])

    # 3
    def test_merged_command_marks_done(self):
        task, wt, head = self.closed_local()
        self.assert_awaiting(task)
        self.assertEqual(self.one(self.events("merged", str(task)), "merged")["detail"], "recorded merged_by=operator")
        self.assert_merged(task, "operator")
        done_at = self.tg("show", str(task))["done_at"]
        again = self.events("merged", str(task), "--by", "manager")
        self.assertIn("already recorded", self.one(again, "merged")["detail"])
        self.assertNotIn("marked it done", self.one(again, "merged")["detail"])
        self.assert_merged(task, "operator")
        self.assertEqual(self.tg("show", str(task))["done_at"], done_at)
        out = self.run_cmd("merged", str(self.running_task()))
        self.assertEqual(out.returncode, 2)
        self.assertIn("is not a closed task", out.stderr)

    def test_h1_a_crash_after_the_host_merge_records_the_merger_not_the_operator(self):
        task, head, _ = self.closed_pr()
        self.orders("# Standing orders\n\n1. MERGE: verified branches into main\n")
        self.fake_host(head=head, merge_state="CLEAN")
        out = self.run_cmd("record", env=dict(self.env, FAKE_HOST_KILLS_CALLER_AFTER="pr merge"))
        self.assertEqual(out.returncode, -signal.SIGKILL, out.stderr)
        self.assertEqual(self.meta(task)["merge_requested"], {"head": head, "by": "manager"})
        self.assertNotIn("merged_at", self.meta(task))
        self.fake_host(head=head, state="MERGED", merge_state="UNKNOWN", merge_commit="c" * 40)
        events = self.events("record")
        self.assertIn("recorded merged_by=manager", self.one(events, "merged")["detail"])
        self.assert_merged(task, "manager")
        self.assertNotIn("merge_requested", self.meta(task))

    def test_h1_only_the_host_s_own_words_are_a_refusal(self):
        import request_rules
        url = "https://api.github.com/graphql"
        for text in (f'Post "{url}": read tcp 10.0.0.2:51544->140.82.112.6:443: read: connection reset by peer',
                     f"Post {url}: net/http: TLS handshake timeout", "dial tcp 140.82.112.6:443: i/o timeout",
                     "Put https://gitlab.example/api/v4/projects/1/merge_requests/412/merge: unexpected EOF",
                     "HTTP 502: Bad Gateway", "GraphQL: Something went wrong while executing your query"):
            self.assertIsNone(request_rules.MERGE_REFUSED.search(text), text)
        for text in ("GraphQL: Pull Request is not mergeable (mergePullRequest)", "HTTP 403: Resource not accessible by integration",
                     "gh failed: GraphQL: Head branch was modified. Review and try the merge again.", "merge: 409 SHA does not match"):
            self.assertIsNotNone(request_rules.MERGE_REFUSED.search(text), text)

    # 8
    def test_failed_verdict_stays_unclosed(self):
        task, wt, head = self.passed()
        self.ok("close", str(task), "--verdict", "verify-failed")
        meta = self.meta(task)
        self.assertEqual((self.status_of(task), meta["phase"], meta["verdict_ref"]), ("in_progress", "verdict_failed", head))
        self.assertIn("verdict verify-failed", self.one(self.events("record"), "unclosed")["detail"])
        sections = self.status_sections()
        self.assertIn(f"#{task} ", sections["Verdict recorded, not closed"])
        self.assertIn("None.", sections["Closed, awaiting merge"])
        self.assertEqual(self.run_cmd("merged", str(task)).returncode, 2)

    # 9
    def test_launch_on_awaiting_merge_refused(self):
        task, wt, head = self.closed_local()
        for args in (("launch", str(task)), ("launch", str(task), "--attempt", "2"), ("verify", str(task))):
            out = self.run_cmd(*args)
            self.assertEqual(out.returncode, 2, args)
            self.assertIn(f"#{task} is closed and waits for the merge of its change", out.stderr)
        self.assertEqual(self.calls("--bg"), [])
        self.assert_awaiting(task)
        self.assertEqual(self.meta(task)["verdict_ref"], head)

    def test_adopt_on_awaiting_merge_refused(self):
        task, wt, head = self.closed_local()
        tip = self.feature_branch("feat")
        out = self.run_cmd("adopt", str(task), "--branch", "feat", "--head", tip[:10])
        self.assertEqual(out.returncode, 2)
        self.assertIn(f"#{task} is closed and waits for the merge of its change", out.stderr)
        self.assertEqual(self.meta(task)["attempt"], 1)

    # 10
    def test_launch_stacked_base_on_awaiting_dep_allowed(self):
        dep, wt, head = self.closed_local()
        task = self.add_task("Use it", "Why: needs it.\n- [ ] used", depends=(dep,))
        out = self.run_cmd("launch", str(task))
        self.assertEqual(out.returncode, 2)
        self.assertIn(f"#{task} depends on #{dep}, whose branch worktree-task-{dep} is not merged", out.stderr)
        self.assertIn("pass --base <its branch>", out.stderr)
        self.assertEqual(self.run_cmd("launch", str(task), "--base", "main").returncode, 2)
        self.one(self.events("launch", str(task), "--base", f"worktree-task-{dep}"), "launched")
        self.assertEqual((self.meta(task)["base"], self.meta(task)["phase"]), (head, "running"))
        self.assert_awaiting(dep)

    # 11
    def test_wait_watches_awaiting_merge_request(self):
        task, head, _ = self.closed_pr()
        self.agents()
        (event,) = self.events("wait", "--timeout", "1", "--interval", "0.2")
        self.assertEqual(event["event"], "timeout")

    def test_status_brief_shows_only_the_work_not_yet_closed_and_the_open_decisions(self):
        task, wt, head = self.closed_local()
        self.tg("add", "Which cache?", "--type", "decision", "--meta", "decider=operator")
        out = self.ok("status", "--brief", "--since", "2000-01-01").stdout
        sections = self.status_sections("--brief", "--since", "2000-01-01")
        self.assertEqual(list(sections), ["In flight", "Waiting for verification or triage", "Verdict recorded, not closed",
                                          "Failed or abandoned", "Closed, awaiting merge", "Open decisions"])
        self.assertIn(f"#{task} ", sections["Closed, awaiting merge"])
        self.assertIn("Which cache?", sections["Open decisions"])
        self.assertNotIn("Overall:", out)  # the report is not computed

    def manager_session_file(self):
        return os.path.join(self.root, ".agentic-team", "manager-session")

    def with_session(self, session=None):
        env = {k: v for k, v in self.env.items() if k != "CLAUDE_CODE_SESSION_ID"}
        if session:
            env["CLAUDE_CODE_SESSION_ID"] = session
        return env

    def test_record_and_notify_to_write_the_manager_session_id_only_when_it_is_set(self):
        path = self.manager_session_file()
        self.ok("record", env=self.with_session())
        self.assertFalse(os.path.exists(path))
        self.ok("record", env=self.with_session("sess-aaa"))
        with open(path) as fh:
            self.assertEqual(fh.read(), "sess-aaa\n")
        self.ok("record", env=self.with_session())  # no variable: the file stays
        with open(path) as fh:
            self.assertEqual(fh.read(), "sess-aaa\n")
        self.ok("notify-to", "mgr", env=self.with_session("sess-bbb"))  # a new Manager session replaces the id
        with open(path) as fh:
            self.assertEqual(fh.read(), "sess-bbb\n")
        before = os.stat(path).st_mtime_ns
        self.ok("record", env=self.with_session("sess-bbb"))  # the same id: the file is not rewritten
        self.assertEqual(os.stat(path).st_mtime_ns, before)

    def test_a_record_from_another_session_does_not_take_the_manager_session(self):
        path = self.manager_session_file()
        self.ok("notify-to", "mgr", env=self.with_session("sess-manager"))
        self.ok("record", env=self.with_session("sess-operator"))  # an operator's record in a second Claude session
        with open(path) as fh:
            self.assertEqual(fh.read(), "sess-manager\n")
        self.ok("notify-to", env=self.with_session("sess-operator"))  # printing the name replaces nothing
        with open(path) as fh:
            self.assertEqual(fh.read(), "sess-manager\n")
        self.ok("notify-to", "mgr2", env=self.with_session("sess-new"))
        with open(path) as fh:
            self.assertEqual(fh.read(), "sess-new\n")
        self.ok("record", "--manager", env=self.with_session("sess-restarted"))  # a new Manager's pickup step
        with open(path) as fh:
            self.assertEqual(fh.read(), "sess-restarted\n")
        with open(path, "w") as fh:
            fh.write("\n")
        self.ok("record", env=self.with_session("sess-x"))  # an empty file counts as none
        with open(path) as fh:
            self.assertEqual(fh.read(), "sess-x\n")

    # 14
    def test_pr_closed_unmerged_stays_in_progress_and_abandonable(self):
        task, head, later = self.closed_pr(later=True)
        self.fake_host(head=head, state="CLOSED")
        self.assertEqual(self.one(self.events("record"), "pr-closed")["task"], task)
        self.assert_awaiting(task)
        self.assertNotIn(later, self.ready_ids())
        abandoned = self.one(self.events("abandon", str(task), "failed", "--why", "tested"), "abandoned")
        self.assertIn(f"request {self.label()} stays open and record no longer follows it", abandoned["detail"])
        meta = self.meta(task)
        self.assertEqual((self.status_of(task), meta["phase"], meta["abandoned"]), ("in_progress", "abandoned", "failed"))
        self.assertEqual([e for e in self.events("record") if e["task"] == task], [])
        self.assertEqual(self.run_cmd("merged", str(task)).returncode, 2)

    def test_pr_blocked_and_the_closed_refusal_name_abandon_then_launch(self):
        task, head, _ = self.closed_pr()
        self.fake_host(head=head, merge_state="BLOCKED", checks=("pass", "fail"))
        blocked = self.one(self.events("record"), "pr-blocked")
        self.assertEqual(blocked["next"], f"run.py record later; if a required check failed, to redo it, "
                                          f"run.py abandon {task} <died|tool-error|stuck|failed|scope-wrong|superseded|operator> --why \"<one line>\", then run.py launch {task} --attempt 2")
        self.assertNotIn("fix task", blocked["next"])
        out = self.run_cmd("launch", str(task))
        self.assertEqual(out.returncode, 2)
        self.assertIn(f"to redo it, run.py abandon {task} <died|tool-error|stuck|failed|scope-wrong|superseded|operator> --why \"<one line>\", then run.py launch {task} --attempt 2", out.stderr)
        self.ok("abandon", str(task), "failed", "--why", "tested")  # the hint's commands work: abandon, then the next attempt
        self.ok("launch", str(task), "--attempt", "2", "--dry-run")

    def test_pr_blocked_on_a_task_closed_by_0_18_0_says_a_fix_is_a_new_task(self):
        import run as runner
        self.assertEqual(runner.redo_text({"id": 4, "status": "done", "meta": {"attempt": 1}}),
                         "#4 is done (closed by 0.18.0), so a fix is a new task")

    def test_abandon_a_local_task_that_waits_for_its_merge(self):
        task, wt, head = self.closed_local()
        abandoned = self.one(self.events("abandon", str(task), "failed", "--why", "tested"), "abandoned")
        self.assertIn(f"branch worktree-task-1 at {head[:7]} is not merged and stays", abandoned["detail"])
        self.assertEqual(self.git("rev-parse", "worktree-task-1"), head)

    # 16
    def test_crash_between_merged_at_and_done_healed(self):
        for phase in ("merged", "awaiting_merge"):  # mark_merged writes both; a hand edit may write merged_at alone
            with self.subTest(phase):
                self.fresh()
                task = self.add_task(start=True, attempt=1, sessions="[]", verdict="test-verified", verdict_ref=SHA_A,
                                     phase=phase, merged_at='"2026-11-13 10:00 UTC"', merged_by="manager")
                events = [e for e in self.events("record") if e["task"] == task]
                self.assertEqual([e["event"] for e in events], ["merged"])
                self.assertIn("but the task was not done; marked it done", events[0]["detail"])
                self.assert_merged(task, "manager")
                self.assertEqual(self.meta(task)["merged_at"], "2026-11-13 10:00 UTC")

    def test_phase_mismatch_reported_by_record(self):
        closed = self.add_task(start=True, attempt=1, sessions="[]", verdict="test-verified", verdict_ref=SHA_A, phase="running")
        self.add_result(closed, "PASS", "Task: 1\n")
        events = self.events("record")
        found = {e["task"]: e for e in self.named(events, "phase-mismatch")}
        self.assertEqual(sorted(found), [closed])
        self.assertIn("stored phase running, but the fields say awaiting_merge (status in_progress", found[closed]["detail"])
        self.assertEqual(found[closed]["next"], f"check #{closed}, then tg edit {closed} --meta phase=<the right phase>")
        self.assertEqual([e["event"] for e in events if e["task"] == closed], ["phase-mismatch"])
        self.assertEqual(self.meta(closed)["phase"], "running")
        self.tg("edit", str(closed), "--meta", "phase=awaiting_merge")
        events = self.events("record")
        self.assertEqual([e["event"] for e in events if e["task"] == closed], ["unmerged"])

    def test_a_done_merged_task_with_a_flight_phase_is_derived_as_merged(self):
        task = self.add_task(attempt=1, verdict_ref=SHA_A, verdict="test-verified", sessions="[]", phase="verifying",
                             merged_at='"2026-11-13 10:00 UTC"', merged_by="operator")
        self.tg("done", str(task))
        events = self.events("record")
        self.assertEqual([e for e in events if e["task"] == task], [])
        self.assertEqual(self.meta(task)["phase"], "merged")  # the wrong stored value is corrected once

    # review of PR #105, finding 2: the first record after the upgrade
    def test_the_first_record_writes_no_phase_for_finished_tasks(self):
        log = os.path.join(self.dir, "tg-calls.jsonl")
        wrapper = os.path.join(self.dir, "logging-tg.py")
        with open(wrapper, "w") as fh:
            fh.write("import io, json, os, runpy, sys\n"
                     f"sys.path.insert(0, {os.path.dirname(TG)!r})\n"
                     f"with open({log!r}, 'a') as fh:\n"
                     "    fh.write(json.dumps(sys.argv[1:]) + '\\n')\n"
                     "    if 'apply' in sys.argv:\n"
                     "        text = sys.stdin.read()\n"
                     "        sys.stdin = io.StringIO(text)\n"
                     "        for op in json.loads(text)['ops']:\n"
                     "            fh.write(json.dumps([op['op'], str(op['id'])]) + '\\n')\n"
                     f"sys.argv[0] = {TG!r}\n"
                     f"runpy.run_path({TG!r}, run_name='__main__')\n")
        finished = []
        for i in range(12):
            merged = i % 2 == 0
            task = self.add_task(attempt=1, verdict="test-verified" if merged else "artifact-verified", sessions="[]",
                                 verdict_ref=SHA_A if merged else '"abc123  out.txt"',
                                 **({"merged_at": '"2026-10-26 10:00 UTC"', "merged_by": "operator"} if merged else {}))
            self.tg("done", str(task))
            finished.append(task)
        wt = self.worktree(f"task-{len(finished) + 1}")
        waiting = self.add_task(attempt=1, verdict_ref=self.wt_commit(wt), verdict="test-verified", sessions="[]")
        self.tg("done", str(waiting))  # done by 0.18.0, not merged: record follows it, so it gets its phase
        events = self.events("record", tg=wrapper)
        self.assertEqual(self.named(events, "phase-mismatch"), [])
        with open(log) as fh:
            calls = [json.loads(line) for line in fh]
        edits = [c for c in calls if "edit" in c]
        edited = {int(c[c.index("edit") + 1]) for c in edits}
        self.assertEqual(edited & set(finished), set())
        self.assertEqual(edited - set(self.orders_decisions()), {waiting})
        self.assertEqual([self.meta(t).get("phase") for t in finished], [None] * len(finished))
        self.assertEqual(self.meta(waiting)["phase"], "awaiting_merge")
        import run as runner
        for t in finished:
            self.assertEqual(runner.task_phase(self.tg("show", str(t))), "merged")  # derived when read

    # review of PR #102
    def test_verify_again_after_a_failed_verdict_reports_the_new_verdict(self):
        task, wt, head = self.passed()
        self.ok("close", str(task), "--verdict", "check-only")
        self.assertEqual(self.meta(task)["phase"], "verdict_failed")
        self.ok("verify", str(task), "--again")
        self.assertEqual(self.meta(task)["phase"], "verifying")
        self.add_result(task, "PASS", "Status: PASS\nVerdict: test-verified\n", kind="verify", by="verify-1-1")
        self.agents(self.finished("task-1"), self.finished("verify-1-1"))
        events = self.events("record")
        self.assertEqual(self.named(events, "phase-mismatch"), [])
        self.assertIn("Verdict test-verified by verify-1-1", self.one(events, "verified")["detail"])
        self.assertEqual(self.meta(task)["phase"], "verifying")
        self.one(self.events("close", str(task)), "closed")
        self.assert_awaiting(task)

    def test_stop_after_a_failed_verdict_is_no_phase_mismatch(self):
        task, wt, head = self.passed(row=self.row("task-1"))
        self.ok("close", str(task), "--verdict", "verify-failed")
        self.one(self.events("stop", str(task)), "stopped")
        self.assertEqual(self.meta(task)["phase"], "stopped")
        events = self.events("record")
        self.assertEqual(self.named(events, "phase-mismatch"), [])
        self.assertEqual(self.one(events, "stopping")["task"], task)  # record still acts on the task

    def test_non_git_close_that_dies_in_the_stop_is_finished_by_record(self):
        task = self.running_task()
        later = self.add_task("Next", depends=(task,))
        self.add_result(task, "PASS", "Task: 1\nStatus: PASS\nFiles: sums.txt\n")
        self.agents(self.row("task-1"))  # a live worker: close stops it, and dies in `claude stop`
        out = self.run_cmd("close", str(task), "--verdict", "artifact-verified", "--ref", "abc123  out.txt",
                           env=dict(self.env, FAKE_CLAUDE_STOP_KILLS_CALLER="1"))
        self.assertEqual(out.returncode, -signal.SIGKILL)
        self.assertEqual((self.status_of(task), self.meta(task)["phase"]), ("in_progress", "merged"))
        events = self.events("record")
        self.assertEqual(self.named(events, "phase-mismatch"), [])
        self.assertIn("with nothing to merge, but the task was not done; marked it done", self.one(events, "merged")["detail"])
        self.assertEqual((self.status_of(task), self.meta(task)["phase"]), ("done", "merged"))
        self.assertEqual(self.one(events, "ready")["detail"], f"#{later}")

    def test_phase_backfill_reads_the_verify_kind_of_the_config(self):
        self.write_config('[verify]\nkind = "schema"\n')
        old = self.running_task(sessions=[], verdict="test-verified", verdict_ref=SHA_A)  # no phase, no stored kind
        self.add_result(old, "PASS", f"Task: {old}\n")
        new = self.running_task(sessions=[], verdict="test-verified", verdict_ref=SHA_A, phase="verdict_failed")
        self.add_result(new, "PASS", f"Task: {new}\n")
        events = self.events("record")
        self.assertEqual(self.named(events, "phase-mismatch"), [])
        self.assertEqual(self.named(events, "unmerged"), [])
        self.assertEqual(sorted(e["task"] for e in self.named(events, "unclosed")), [old, new])
        self.assertEqual((self.meta(old)["phase"], self.meta(new)["phase"]), ("verdict_failed", "verdict_failed"))

    def test_adopt_with_an_awaiting_dependency_needs_its_commit(self):
        dep, wt, head = self.closed_local()
        task = self.add_task("Use it", "Why: needs it.\n- [ ] used", depends=(dep,))
        tip = self.feature_branch("feat")
        out = self.run_cmd("adopt", str(task), "--branch", "feat", "--head", tip[:10])
        self.assertEqual(out.returncode, 2)
        self.assertIn(f"#{task} depends on #{dep}, whose branch worktree-task-{dep} is not merged", out.stderr)
        self.assertIn("or adopt a branch built on it", out.stderr)
        self.assertEqual(self.status_of(task), "open")
        self.git("branch", "stacked", f"worktree-task-{dep}")
        self.one(self.events("adopt", str(task), "--branch", "stacked", "--head", head[:10]), "adopted")
        self.assertEqual(self.meta(task)["phase"], "reported")
        self.assert_awaiting(dep)

    def test_record_skips_a_closed_task_merged_while_it_waited_for_the_lock(self):
        task, wt, head = self.closed_local()
        self.git("merge", "-q", "--no-ff", "-m", "by hand", "worktree-task-1")  # the old snapshot would record this merge
        holder = self.hold_lock(f"task-{task}.lock", 3)  # `merged` holds the task
        proc = subprocess.Popen([sys.executable, RUN, "--root", self.root, "--tg", TG, "--json", "record"],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=self.dir,
                                env=dict(self.env, AGENTIC_TEAM_LOCK_SECONDS="60"))
        time.sleep(1)
        self.tg("edit", str(task), "--meta", 'merged_at="2026-11-13 10:00 UTC"', "merged_by=manager", "phase=merged")
        self.tg("done", str(task))
        done_at = self.tg("show", str(task))["done_at"]
        self.release(holder)
        out, err = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 0, err)
        self.assertEqual([e["event"] for e in json.loads(out) if e["task"] == task], [])
        meta = self.meta(task)
        self.assertEqual((meta["merged_at"], meta["merged_by"]), ("2026-11-13 10:00 UTC", "manager"))
        self.assertEqual(self.tg("show", str(task))["done_at"], done_at)

    # the merge gate (#100)
    def gate(self, task):
        """The merge gate as (label, ref), or None."""
        found = (self.meta(task).get("gates") or {}).get("merge")
        return (found["label"], found["ref"]) if found else None

    def request_url(self, number=1):
        return (f"https://github.com/o/r/pull/{number}" if self.host == "github"
                else f"https://gitlab.example.com/g/p/-/merge_requests/{number}")

    def test_gate_close_in_pr_mode_sets_the_request_gate(self):
        task, head, _ = self.closed_pr()
        self.assertEqual(self.gate(task), (self.label(), self.request_url()))
        self.assertEqual([t["id"] for t in self.tg("ls", "--gated")], [task])

    def test_gate_publish_after_a_failed_one_updates_the_same_gate(self):
        task, wt, head = self.pr_task()
        self.fake_host(head=head, merge_state="UNKNOWN", extra={"pr create": {"stdout": "", "stderr": "HTTP 502\n", "exit": 1}})
        self.assertNotEqual(self.run_cmd("close", str(task), "--verdict", "test-verified", "--ran", "make test").returncode, 0)
        self.assert_awaiting(task)
        self.assertEqual(self.gate(task), ("merge of worktree-task-1", None))  # no request yet
        since = self.meta(task)["gates"]["merge"]["since"]
        self.fake_host(head=head, merge_state="UNKNOWN")
        self.one(self.events("close", str(task)), "published")
        self.assertEqual(self.gate(task), ("PR #1", self.request_url()))
        self.assertEqual((list(self.meta(task)["gates"]), self.meta(task)["gates"]["merge"]["since"]), (["merge"], since))

    def test_gate_cleared_on_every_merge_path(self):
        def host_merged():
            task, head, _ = self.closed_pr()
            self.assertIsNotNone(self.gate(task))
            self.fake_host(head=head, state="MERGED", merge_commit="c" * 40)
            self.one(self.events("record"), "merged")
            return task

        def manager_merges_the_request():
            task, head, _ = self.closed_pr()
            self.assertIsNotNone(self.gate(task))
            self.orders("MERGE: verified branches into main\n")
            self.fake_host(head=head, merge_state="CLEAN", then={"state": "MERGED", "merge_commit": "c" * 40})
            self.one(self.events("record"), "merged")
            return task

        def manager_merges_the_branch():
            task, wt, head = self.closed_local()
            self.assertIsNotNone(self.gate(task))
            self.orders("MERGE: verified branches into main\n")
            self.one(self.events("close", str(task)), "merged")
            return task

        def record_finds_the_commit_in_head():
            task, wt, head = self.closed_local()
            self.assertIsNotNone(self.gate(task))
            self.git("merge", "-q", "--no-ff", "-m", "by hand", "worktree-task-1")
            self.one(self.events("record"), "merged")
            return task

        def merged_command():
            task, wt, head = self.closed_local()
            self.assertIsNotNone(self.gate(task))
            self.one(self.events("merged", str(task)), "merged")
            return task

        def no_change():
            base = self.git("rev-parse", "HEAD")
            task = self.running_task(base=json.dumps(base))
            self.pass_report(task, head=base)
            self.agents(self.finished("task-1"))
            self.tg("gate", str(task), "merge", "--label", "merge of worktree-task-1")  # as a close that stopped after the gate
            self.one(self.events("close", str(task), "--verdict", "test-verified"), "no-change")
            return task

        for path in (host_merged, manager_merges_the_request, manager_merges_the_branch, record_finds_the_commit_in_head,
                     merged_command, no_change):
            with self.subTest(path.__name__):
                self.fresh()
                task = path()
                self.assertEqual((self.status_of(task), self.meta(task)["phase"], self.gate(task)), ("done", "merged", None))
                self.assertEqual([t["id"] for t in self.tg("ls", "--gated")], [])

    def test_gate_crash_between_clear_and_done_heals(self):
        # the command stopped before the clear, or between the clear and `tg done`; done: the host closed the issue first
        for gated, done in ((True, False), (False, False), (True, True)):
            with self.subTest(gated=gated, done=done):
                self.fresh()
                task = self.add_task(start=True, attempt=1, sessions="[]", verdict="test-verified", verdict_ref=SHA_A,
                                     phase="merged", merged_at='"2026-11-14 10:00 UTC"', merged_by="manager")
                if gated:
                    self.tg("gate", str(task), "merge", "--label", "PR #1", "--ref", "https://github.com/o/r/pull/1")
                if done:
                    self.tg("done", str(task))
                events = [e for e in self.events("record") if e["task"] == task]
                self.assertEqual([e["event"] for e in events], ["merged"])
                self.assertIn("cleared it" if done else "marked it done", events[0]["detail"])
                self.assert_merged(task, "manager")
                self.assertIsNone(self.gate(task))
                self.assertEqual([e["event"] for e in self.events("record") if e["task"] == task], [])

    def tg_shim(self):
        """A tg.py that logs each write and runs the real one. Returns its path and a function that lists the logged
        [command, id] of every write: a `tg apply` batch logs one entry for each operation, in order."""
        path, log = os.path.join(self.dir, "tg-shim.py"), os.path.join(self.dir, "tg-calls.jsonl")
        with open(path, "w") as fh:
            fh.write("import json, subprocess, sys\n"
                     "cmd = sys.argv[sys.argv.index('--json') + 1:]\n"
                     "data = sys.stdin.read() if cmd[:1] == ['apply'] else None\n"
                     f"with open({log!r}, 'a') as fh:\n"
                     "    for op in (json.loads(data)['ops'] if data else [{'op': cmd[0], 'id': (cmd[1:2] or [None])[0]}]):\n"
                     "        fh.write(json.dumps([op['op'], str(op.get('id'))]) + '\\n')\n"
                     f"sys.exit(subprocess.run([sys.executable, {TG!r}, *sys.argv[1:]], input=data, text=True).returncode)\n")
        if os.path.exists(log):
            os.remove(log)

        def calls():
            if not os.path.exists(log):
                return []
            with open(log) as fh:
                return [json.loads(line)[:2] for line in fh]
        return path, calls

    def test_gate_the_host_closes_first_then_record_clears_the_gate_and_runs_tg_done(self):
        # run.py's order on the GitHub backend: the host closed the issue, then gate --clear, then tg done, which removes
        # the tg:in-progress label the close left (Taskgraph's test_the_host_closes_the_issue_before_the_gate_clear_and_done)
        task, head, _ = self.closed_pr()
        self.tg("done", str(task))
        self.fake_host(head=head, state="MERGED", merge_commit="c" * 40)
        tg, calls = self.tg_shim()
        self.one(self.events("record", tg=tg), "merged")
        self.assertEqual([c for c in calls() if c[0] in ("gate", "done")], [["gate", str(task)], ["done", str(task)]])
        self.assert_merged(task, "operator")
        self.assertIsNone(self.gate(task))

    def test_gate_finish_runs_no_tg_gate_for_a_task_without_one(self):
        task, wt, head = self.closed_local()
        self.tg("gate", str(task), "merge", "--clear")
        tg, calls = self.tg_shim()
        self.one(self.events("merged", str(task), tg=tg), "merged")
        self.assertEqual([c for c in calls() if c[0] in ("gate", "done")], [["done", str(task)]])
        self.assert_merged(task, "operator")

    def test_gate_backfill_of_a_gateless_waiting_task_happens_once(self):
        task, wt, head = self.closed_local()
        self.tg("gate", str(task), "merge", "--clear")  # as 0.18.0 or a close before the gate left it
        self.assertEqual([e["event"] for e in self.events("record") if e["task"] == task], ["unmerged"])
        self.assertEqual(self.gate(task), ("merge of worktree-task-1", None))
        node = self.tg("show", str(task))
        self.assertEqual([e["event"] for e in self.events("record") if e["task"] == task], ["unmerged"])
        self.assertEqual(self.tg("show", str(task))["updated_at"], node["updated_at"])  # the second record writes nothing
        self.assertEqual(self.meta(task)["gates"], node["meta"]["gates"])

class BriefSizeTest(Base):
    """agentic-team 0.20.0 (issue #104): a carried report in a brief has no `Ran:` log, an upstream report is a summary, and
    the carried reports have a per-report cap and a total cap in UTF-8 bytes."""

    def body(self, task, files="out.txt", ran=3, extra="", evidence="- criterion: `make test` printed OK", issues="None"):
        ran_lines = "\n".join(f"- RANLINE{i}: `make step{i}` printed ok" for i in range(ran))
        return (f"Task: {task}\nStatus: PASS\nBranch: worktree-task-{task}\nHead: {SHA_A}\n"
                f"Ran:\n{ran_lines}\nEvidence:\n{evidence}\nFiles: {files}\nIssues: {issues}\n"
                f"Follow-ups: none\n{extra}Checkpoint: {CHECKPOINT}\n")

    def context(self, task):
        return self.section(self.brief(task), "CONTEXT")

    CUT = ("[cut]", "[full]")

    def test_i104_the_report_caps_are_validated_by_config_check(self):
        self.assertEqual(config.load(self.root)["brief"], {"carried_report_bytes": 3000, "carried_total_bytes": 12000})
        for bad, text in (("carried_report_bytes = 0", "brief.carried_report_bytes must be a positive integer"),
                          ("carried_total_bytes = -5", "brief.carried_total_bytes must be a positive integer"),
                          ('carried_report_bytes = "big"', "brief.carried_report_bytes must be a positive integer"),
                          ("carried_total_bytes = 100", "carried_total_bytes must be at least brief.carried_report_bytes"),
                          ("carried_bytes = 5", "unknown key brief.carried_bytes")):
            self.write_config(f"[brief]\n{bad}\n")
            self.assertIn(text, " ".join(config.problems(config.load(self.root))), bad)
        self.write_config("[brief]\ncarried_report_bytes = 500\ncarried_total_bytes = 500\n")
        self.assertEqual(config.problems(config.load(self.root)), [])


    # review of PR #105, finding 4: the fix round after a verify-failed verdict
    def test_the_fix_round_carries_the_verifiers_issues_and_findings_never_cut(self):
        self.write_config("[brief]\ncarried_report_bytes = 300\n")
        task = self.add_task("Fix it", "Why: x.\n- [ ] works", attempt=1)
        self.add_result(task, "PASS", self.body(task), attempt=1)  # the worker says PASS, Issues: None
        self.add_result(task, "ISSUES", "Status: ISSUES\nVerdict: test-verified\nIssues: blocking: an older run\n",
                        kind="verify", attempt=1, by="verify-1-1")
        issues = "\n".join(f"- blocking: VISSUE-{i} " + "v" * 40 for i in range(20))
        findings = "\n".join(f"- VFINDING-{i} " + "w" * 40 for i in range(20))
        latest = self.add_result(task, "ISSUES", f"Task: {task}\nStatus: ISSUES\nVerdict: verify-failed\nRan:\n- VRAN `make`\n"
                                 f"Issues:\n{issues}\nFindings:\n{findings}\nFollow-ups: none\n",
                                 kind="verify", attempt=1, by="verify-1-2")
        self.add_result(task, "DIED", "manager saw no session", attempt=2, by="manager")
        self.worktree(f"task-{task}")
        context = self.context(task)
        self.assertIn("### Previous attempt", context)
        verifier = context[context.index("### Verifier report on the previous attempt"):]
        self.assertIn(f"result #{latest['id']}, ISSUES, attempt 1", verifier)
        self.assertIn("Verdict: verify-failed", verifier)
        self.assertIn("VISSUE-19 " + "v" * 40, verifier)  # over the 300-byte cap, and still whole
        self.assertIn("VFINDING-19 " + "w" * 40, verifier)
        self.assertNotIn("an older run", context)  # only the latest verifier report of that attempt
        self.assertNotIn("VRAN", context)
        self.assertIn(f"result ls {task} --kind verify --attempt 1`]", verifier)

class RoundTest(Base):
    """run.py round (#119): a new attempt of a task that waits for its merge, on the same branch and request."""

    def advance_main(self, name="moved.txt", text="x\n"):
        """Commit on origin's main from a clone of its own, as another merged request does. Returns the new head."""
        clone = os.path.join(self.dir, "clone")
        if not os.path.isdir(clone):
            subprocess.run(["git", "clone", "-q", self.origin, clone], check=True)
            for key, value in (("user.name", "t"), ("user.email", "t@example.com"), ("commit.gpgsign", "false")):
                self.git("config", key, value, cwd=clone)
        else:
            self.git("pull", "-q", "origin", "main", cwd=clone)
        head = self.commit_file(name, text, cwd=clone)
        self.git("push", "-q", "origin", "HEAD:main", cwd=clone)
        return head

    def waiting(self, conflict=True, **meta):
        """A task closed and published in pr mode (its request open), whose target then moved: with a change to the
        task's own file when `conflict`, else to another file. Returns (task, worktree, verified head, target head)."""
        self.commit_file("f.txt", "one\n")
        task, wt, head = self.pr_task(files=("f.txt", "theirs\n"), **meta)
        if meta.get("attempt", 1) != 1:
            self.pass_report(task, attempt=meta["attempt"], wt=wt, head=head)
        self.fake_host(head=head, merge_state="UNKNOWN")
        self.ok("close", str(task), "--verdict", "test-verified", "--ran", "make test")
        self.assert_awaiting(task)
        onto = self.advance_main("f.txt", "ours\n") if conflict else self.advance_main("other.txt", "x\n")
        self.fake_host(head=head, merge_state="DIRTY")
        return task, wt, head, onto

    def resolve(self, wt, onto, text="ours\ntheirs\n"):
        """What the round's worker does: the branch onto the target, with the conflict resolved into `text`."""
        if subprocess.run(["git", "-C", self.root, "cat-file", "-e", onto]).returncode:
            self.git("fetch", "-q", "origin", "main")
        self.git("reset", "-q", "--hard", onto, cwd=wt)
        return self.commit_file("f.txt", text, cwd=wt, message="resolve f.txt")

    def started(self, task=1):
        return self.one(self.events("round", str(task), "rebase"), "round-started")

    def refused(self, *args, code=2):
        out = self.run_cmd(*args)
        self.assertEqual(out.returncode, code, out.stdout + out.stderr)
        return out.stderr

    def crash_round(self, task):
        """`round` dies right after `claude --bg` started the session (its row is in the list)."""
        row = self.row("task-1", 2, startedAt="at-spawn")
        out = self.run_cmd("round", str(task), "rebase", env=dict(self.env, FAKE_CLAUDE_BG_ROW=json.dumps(row),
                                                                  FAKE_CLAUDE_BG_KILLS_CALLER="1"))
        self.assertEqual(out.returncode, -signal.SIGKILL, out.stderr)
        with open(self.env["FAKE_CLAUDE_AGENTS"]) as fh:
            return json.load(fh)[0]  # the row as the fake stamped it

    def test_a_round_that_died_after_the_spawn_is_recorded_by_record_and_by_a_rerun(self):
        for command in ("record", "round"):
            with self.subTest(command):
                self.fresh()
                task, wt, head, onto = self.waiting()
                row = self.crash_round(task)
                self.agents(row)
                before = len(self.calls("--bg"))
                events = self.events("record") if command == "record" else self.events("round", str(task), "rebase")
                self.assertIn("adopted session sess-task-1-2", self.one(events, "round-started")["detail"])
                meta = self.meta(task)
                self.assertEqual((meta["attempt"], meta["round"], meta["phase"], "launching" in meta), (2, "rebase", "running", False))
                self.assertEqual((len(self.calls("--bg")), self.calls("stop")), (before, []))

    def test_a_round_that_died_and_whose_worker_reported_keeps_its_attempt(self):
        task, wt, head, onto = self.waiting()
        self.crash_round(task)
        self.add_result(task, "PASS", f"Status: PASS\nBranch: worktree-task-1\nHead: {head}\n", attempt=2, by="task-1-2")
        self.agents(self.finished("task-1", 2))
        before = len(self.calls("--bg"))
        self.ok("record")
        self.assertEqual((self.meta(task)["attempt"], len(self.calls("--bg"))), (2, before))

    def test_119_round_starts_on_a_conflicting_request(self):
        task, wt, head, onto = self.waiting()
        before = self.meta(task)
        event = self.started(task)
        self.assertEqual((event["task"], event["attempt"]), (task, 2))
        self.assertIn(f"rebase round 1 of 3 of {self.label()}", event["detail"])
        self.assertIn(f"at {head[:7]}, onto {onto[:7]}", event["detail"])
        meta = self.meta(task)
        self.assertEqual({k: meta.get(k) for k in ("phase", "attempt", "round", "round_from", "round_verdict", "round_onto",
                                                    "rounds")},
                         {"phase": "running", "attempt": 2, "round": "rebase", "round_from": head,
                          "round_verdict": "test-verified", "round_onto": onto, "rounds": 1})
        self.assertNotIn("verdict", meta)
        self.assertNotIn("verdict_ref", meta)
        for key in ("pr", "pr_branch", "pushed", "base", "gates"):
            self.assertEqual(meta.get(key), before.get(key), key)
        entry = meta["sessions"][-1]
        self.assertEqual((entry["round"], entry["role"], entry["attempt"], entry["verify_kind"]), ("rebase", "rebase", 2, "code"))
        self.assertEqual(len(self.create_calls()), 1)  # the close's; the round opens no request
        with open(os.path.join(self.root, ".agentic-team", "briefs", "task-1-2.md")) as fh:
            brief = fh.read()
        self.assertIn(f"Your worktree is at `{head}` on branch `worktree-task-1`: the head that passed.", brief)
        self.assertIn("ROLE names the one command that moves the branch in this round", brief)
        self.assertIn(f"Run `git rebase {onto}`.", self.section(brief, "ROLE"))
        self.assertIn("Files that both sides changed: `f.txt`.", self.section(brief, "ROLE"))
        self.assertIn("Do not push.", brief)
        self.assertIn("### The verified attempt (result #1, PASS, attempt 1)", brief)
        self.assertIn(f"This change passed with verdict test-verified at `{head}`.", brief)
        self.assertNotIn("{{ROUND_", brief)
        self.assertNotIn("--proof", brief)  # a round has no Proof field and no proof folder
        self.assertNotIn("valid `Proof:` line", brief)
        self.assertNotIn("Put the files for `Proof:`", brief)
        self.assertIn("task-1-2 (rebase round)", self.status_sections()["In flight"])

    def test_139_a_failing_check_makes_a_rebase_round_though_git_finds_no_conflict(self):
        task, wt, head, onto = self.waiting(conflict=False)
        self.fake_host(head=head, merge_state="UNKNOWN")
        self.write_config(f'[merge]\nmode = "pr"\nhost = "{self.host}"\nafter_rebase = \'test -f other.txt\'\n')
        self.assertIn("with no conflict; run.py record follows the request", self.refused("round", str(task), "rebase"))
        self.write_config(f'[merge]\nmode = "pr"\nhost = "{self.host}"\nafter_rebase = \'test ! -f other.txt\'\n')
        event = self.started(task)
        self.assertIn("rebase round 1 of 3", event["detail"])
        self.assertEqual(self.git("worktree", "list").count("after-rebase"), 0)
        self.assertFalse(os.path.exists(os.path.join(self.root, ".claude", "worktrees", f"after-rebase-{task}")))

    def test_139_record_checks_a_round_once_and_a_check_that_cannot_run_starts_no_round(self):
        task, wt, head, onto = self.waiting(conflict=False)
        self.fake_host(head=head, merge_state="UNKNOWN")
        folder = os.path.join(self.root, ".claude", "worktrees")
        self.write_config(f'[merge]\nmode = "pr"\nhost = "{self.host}"\nafter_rebase = \'test ! -f other.txt\'\n')
        os.makedirs(folder, exist_ok=True)
        os.chmod(folder, 0o500)
        self.addCleanup(self.open_folder, folder)
        self.assertIn("cannot tell whether a rebase round is needed: after_rebase could not run",
                      self.refused("round", str(task), "rebase"))
        os.chmod(folder, 0o755)
        self.started(task)
        log = os.path.join(self.dir, "check.log")
        self.write_config(f'[merge]\nmode = "pr"\nhost = "{self.host}"\nafter_rebase = \'echo x >> {log}; test ! -f other.txt\'\n')
        self.agents(self.row("task-1", 2))
        self.fake_host(head=head, merge_state="CLEAN")
        for _ in range(2):
            self.assertEqual(self.named(self.events("record"), "round-not-needed"), [])
        with open(log) as fh:
            self.assertEqual(len(fh.readlines()), 1)
        self.write_config(f'[merge]\nmode = "pr"\nhost = "{self.host}"\nafter_rebase = \'test -f other.txt\'\n')
        os.chmod(folder, 0o500)
        line = self.one(self.events("record"), "pr-pending")
        self.assertIn("the rebase round: after_rebase could not run", line["detail"])
        self.assertEqual(self.named(self.events("record"), "round-not-needed"), [])

    def test_139_a_round_result_that_fails_the_check_is_not_pushed(self):
        task, wt, head, onto = self.waiting()
        self.started(task)
        new = self.resolve(wt, onto)
        self.pass_report(task, attempt=2, wt=wt, head=new)
        self.agents(self.finished("task-1", 2))
        self.one(self.events("record"), "arrived")
        self.add_result(task, "PASS", "Status: PASS\nVerdict: artifact-verified\n", kind="verify", attempt=2, by="verify-1-2")
        self.write_config(f'[merge]\nmode = "pr"\nhost = "{self.host}"\nafter_rebase = \'test ! -f f.txt\'\n')
        self.fake_host(head=head, merge_state="DIRTY")
        conflict = self.one(self.events("close", str(task)), "conflict")
        self.assertIn(f"after_rebase failed on {new[:7]}, a rebase of {head[:7]}", conflict["detail"])
        self.assertEqual((self.meta(task)["pushed"], self.remote_sha()), (head, head))
        self.write_config(f'[merge]\nmode = "pr"\nhost = "{self.host}"\nafter_rebase = \'test -f f.txt\'\n')
        events = self.events("close", str(task))  # resumed close: the check passes now, and the head is pushed
        self.assertEqual(self.one(events, "pushed")["detail"], f"{new[:7]} to origin/task-1")

    def test_119_round_refusals(self):
        task, wt, head, onto = self.waiting()
        before = self.meta(task)
        self.orders("STOP: hold\n")
        self.assertIn("start no round", self.refused("round", str(task), "rebase", code=3))
        self.orders("# Standing orders\n")
        self.assertIn("name the kind: run.py round 1 <rebase>, or --cancel", self.refused("round", str(task)))
        self.assertIn("drop rebase", self.refused("round", str(task), "rebase", "--cancel"))
        self.tg("edit", str(task), "--meta", "rounds=3")
        self.assertIn("has had 3 rounds, the cap ([rounds] cap = 3)", self.refused("round", str(task), "rebase"))
        self.tg("edit", str(task), "--unset-meta", "rounds")
        for state, want in (({"state": "MERGED"}, "is merged; run.py record records it"),
                            ({"state": "CLOSED"}, "is closed without a merge; reopen it"),
                            ({"head": "e" * 40, "merge_state": "DIRTY"}, "someone else pushed")):
            self.fake_host(**{"head": head, **state})
            self.assertIn(want, self.refused("round", str(task), "rebase"))
        self.fake_host(head=head, merge_state="DIRTY")
        self.agents(self.row("task-1", 1))
        self.assertIn("has a live session", self.refused("round", str(task), "rebase"))
        self.agents()
        with open(os.path.join(wt, "junk.txt"), "w") as fh:
            fh.write("x\n")
        self.assertIn("has uncommitted changes (junk.txt)", self.refused("round", str(task), "rebase"))
        os.remove(os.path.join(wt, "junk.txt"))
        running = self.running_task()
        self.assertIn(f"#{running} does not wait for its merge", self.refused("round", str(running), "rebase"))
        done = self.add_task("Done one")
        self.tg("done", str(done))
        self.assertIn(f"#{done} is done", self.refused("round", str(done), "rebase"))
        self.assertEqual(self.meta(task), before)
        self.assertEqual([c for c in self.calls("--bg")], [])
        self.started(task)
        self.assertIn("is already in a rebase round (attempt 2); run.py round 1 --cancel ends it",
                      self.refused("round", str(task), "rebase"))
        self.ok("abandon", str(task), "died", "--why", "tested")
        self.assertIn("is not in a round (abandoned: died)", self.refused("round", str(task), "--cancel"))
        self.assertIn("is abandoned (died)", self.refused("round", str(task), "rebase"))

    def test_119_a_host_rebase_conflict_names_round(self):
        task, wt, head, onto = self.waiting()
        self.fake_host(head=head, merge_state="BEHIND",
                       extra={"pr update-branch": {"stderr": "X Cannot update PR branch due to conflicts\n", "exit": 1}})
        conflict = self.one(self.events("close", str(task)), "conflict")
        self.assertTrue(conflict["next"].startswith("run.py round 1 rebase (a new attempt on the same request), or run.py add "
                                                    '"Rebase worktree-task-1 onto main for PR #1"'), conflict["next"])

    def local_waiting(self):
        """A task closed in local mode with no MERGE: line, so it waits; then main changes the task's file."""
        self.commit_file("f.txt", "one\n")
        task = self.running_task(base=json.dumps(self.git("rev-parse", "HEAD")))
        wt = self.task_wt(task)
        wt, head = self.pass_report(task, wt=wt, head=self.wt_commit(wt, "f.txt", "theirs\n"))
        self.agents(self.finished(f"task-{task}"))
        self.ok("close", str(task), "--verdict", "test-verified", "--ran", "make test")
        self.assert_awaiting(task)
        onto = self.commit_file("f.txt", "ours\n")
        return task, wt, head, onto

    def test_119_record_sees_a_local_conflict_and_a_local_round_merges(self):
        task, wt, head, onto = self.local_waiting()
        events = self.events("record")
        self.assertEqual(self.named(events, "unmerged"), [])
        conflict = self.one(events, "conflict")
        self.assertIn(f"branch worktree-task-1 at {head[:7]}: it conflicts with main at {onto[:7]} (git merge-tree)",
                      conflict["detail"])
        self.assertTrue(conflict["next"].startswith('run.py round 1 rebase (a new attempt on the same request), or run.py add '
                                                    '"Resolve merge of worktree-task-1 into main"'), conflict["next"])
        self.assertIn(f"onto {onto[:7]}", self.started(task)["detail"])
        new = self.resolve(wt, onto)
        self.pass_report(task, attempt=2, wt=wt, head=new)
        self.agents(self.finished("task-1", 2))
        self.assertEqual(self.one(self.events("record"), "arrived")["next"], "run.py verify 1")
        self.add_result(task, "PASS", "Status: PASS\nVerdict: artifact-verified\n", kind="verify", attempt=2, by="verify-1-2")
        self.orders("MERGE: verified branches into main\n")
        events = self.events("close", str(task))
        self.one(events, "merged")
        meta = self.meta(task)
        self.assertEqual((self.status_of(task), meta["phase"], meta["verdict"], meta["verdict_ref"]),
                         ("done", "merged", "artifact-verified", new))
        self.assertFalse(set(meta) & {"round", "round_from", "round_verdict", "round_onto"})
        self.assertEqual(meta["rounds"], 1)
        with open(os.path.join(self.root, "f.txt")) as fh:
            self.assertEqual(fh.read(), "ours\ntheirs\n")

    def test_119_cancel_returns_to_waiting_at_the_verified_head(self):
        task, wt, head, onto = self.waiting()
        self.started(task)
        extra = self.wt_commit(wt, "extra.txt", "x\n")
        self.git("fetch", "-q", "origin", "main")
        out = subprocess.run(["git", "-C", wt, "rebase", onto], capture_output=True, text=True)
        self.assertNotEqual(out.returncode, 0)  # a rebase stopped on its conflict
        self.agents(self.row("task-1", 2))
        events = self.events("round", str(task), "--cancel")
        cancelled = self.one(events, "round-cancelled")
        self.assertEqual(cancelled["next"], "run.py record")
        self.assertIn(f"worktree-task-1 is back at {head[:7]} with verdict test-verified", cancelled["detail"])
        self.assertIn(["stop", "sess-task-1-2"], self.calls("stop"))
        self.assertEqual(self.git("rev-parse", "refs/agentic-team/round/1-2"), extra)
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=wt), head)
        self.assertEqual(self.git("branch", "--show-current", cwd=wt), "worktree-task-1")
        self.assertEqual(self.git("status", "--porcelain", cwd=wt), "")
        meta = self.meta(task)
        self.assertEqual((meta["verdict"], meta["verdict_ref"], meta["phase"], meta["pushed"]),
                         ("test-verified", head, "awaiting_merge", head))
        self.assertFalse(set(meta) & {"round", "round_from", "round_verdict", "round_onto"})
        (row,) = [r for r in self.results(task) if r["kind"] == "verify" and r["attempt"] == 2]
        self.assertIn(f"Carried: {head} (rebase round cancelled; its head is kept in refs/agentic-team/round/1-2)", row["body"])
        self.one(self.events("record"), "conflict")  # record follows the request again

    def test_a_cancel_that_runs_again_files_one_carried_row(self):
        task, wt, head, onto = self.waiting()
        self.started(task)
        self.agents(self.finished("task-1", 2))
        before = self.meta(task)
        self.ok("round", str(task), "--cancel")
        # as if the command had died after it filed the row and before it wrote the task
        self.tg("edit", str(task), "--meta", *[f"{k}={json.dumps(before[k])}" for k in (
            "round", "round_from", "round_verdict", "round_onto", "phase", "attempt")])
        self.ok("round", str(task), "--cancel")
        self.assertEqual(len([r for r in self.results(task) if r["kind"] == "verify" and r["attempt"] == 2]), 1)

    def test_119_cancel_after_a_ci_push_pushes_the_verified_head_back(self):
        task, wt, head, onto = self.waiting()
        self.started(task)
        new = self.resolve(wt, onto)
        self.git("push", "-q", "-f", "origin", f"{new}:refs/heads/task-1")  # what a CI verify of the round does
        self.tg("edit", str(task), "--meta", f"pushed={new}")
        self.fake_host(head=new, merge_state="CLEAN")
        events = self.events("round", str(task), "--cancel")
        self.assertIn(f"{head[:7]} back to origin/task-1 (the round had pushed {new[:7]})", self.one(events, "pushed")["detail"])
        self.assertEqual(self.remote_sha(), head)
        self.assertEqual(self.meta(task)["pushed"], head)

    def test_119_cancel_pushes_the_verified_head_back_from_the_task_worktree(self):
        task, wt, head, onto = self.waiting()
        self.started(task)
        new = self.resolve(wt, onto)
        self.git("push", "-q", "-f", "origin", f"{new}:refs/heads/task-1")
        self.tg("edit", str(task), "--meta", f"pushed={new}")
        self.fake_host(head=new, merge_state="CLEAN")
        self.log_push_dirs()
        self.ok("round", str(task), "--cancel")
        self.assertEqual([os.path.realpath(d) for d in self.push_dirs()], [os.path.realpath(wt)])

    def test_119_cancel_takes_a_remote_that_already_holds_the_verified_head(self):
        task, wt, head, onto = self.waiting()
        self.started(task)
        new = self.resolve(wt, onto)
        self.tg("edit", str(task), "--meta", f"pushed={new}")  # the remote is at head, the meta says the round pushed
        self.fake_host(head=head, merge_state="CLEAN")
        self.fake_silent_push(1)
        events = self.events("round", str(task), "--cancel")
        self.assertEqual(self.one(events, "pushed")["detail"], f"{head[:7]} is already on origin/task-1")
        self.assertEqual(self.named(events, "push-refused") + self.named(events, "push-failed"), [])
        self.assertEqual(self.meta(task)["pushed"], head)

    def test_119_request_merged_during_the_round(self):
        for merged_head, carried in ((None, True), ("e" * 40, False)):
            if not carried:
                self.fresh()
            task, wt, head, onto = self.waiting()
            self.started(task)
            self.agents(self.row("task-1", 2))
            self.fake_host(head=merged_head or head, state="MERGED", merge_state="UNKNOWN", merge_commit="c" * 40)
            events = self.events("record")
            merged = self.one(events, "merged")
            self.assertIn(f"{self.label()} merged during the rebase round at {'c' * 40}", merged["detail"])
            self.assertIn(["stop", "sess-task-1-2"], self.calls("stop"))
            meta = self.meta(task)
            self.assertEqual((self.status_of(task), meta["phase"], meta["merged_by"], meta["pushed"]),
                             ("done", "merged", "operator", merged_head or head))
            self.assertFalse(set(meta) & {"round", "round_from", "round_verdict", "round_onto", "gates"})
            if carried:
                self.assertEqual((meta["verdict"], meta["verdict_ref"]), ("test-verified", head))
                self.assertIn("recorded merged_by=operator with that verdict", merged["detail"])
            else:
                self.assertNotIn("verdict", meta)
                self.assertIn(f"its head {'e' * 7} is not the verified {head[:7]}: recorded merged_by=operator, with no verdict",
                              merged["detail"])

    def test_119_round_not_needed(self):
        task, wt, head, onto = self.waiting(conflict=False)
        self.started(task)
        self.agents(self.row("task-1", 2))
        self.fake_host(head=head, merge_state="CLEAN")
        line = self.one(self.events("record"), "round-not-needed")
        self.assertIn(f"{head[:7]} merges into main at {onto[:7]} with no conflict", line["detail"])
        self.assertEqual(line["next"], f"run.py round 1 --cancel (the verified head {head[:7]} goes back as it is), "
                                       "or let the round finish")

    def test_119_a_failed_round_hints_cancel(self):
        task, wt, head, onto = self.waiting()
        self.started(task)
        cancel = f"run.py round 1 --cancel (the task waits again at {head[:7]})"
        self.add_result(task, "ISSUES", f"Task: 1\nStatus: ISSUES\nHead: {head}\nCheckpoint: {CHECKPOINT}\n", attempt=2)
        self.agents(self.finished("task-1", 2))
        self.assertEqual(self.one(self.events("record"), "arrived")["next"], cancel)
        self.add_result(task, "PASS", f"Task: 1\nStatus: PASS\nHead: {self.resolve(wt, onto)}\nCheckpoint: {CHECKPOINT}\n",
                        attempt=2)
        self.add_result(task, "ISSUES", "Status: ISSUES\nVerdict: verify-failed\nIssues:\n- blocking: f.txt lost ours\n",
                        kind="verify", attempt=2, by="verify-1-2")
        self.assertEqual(self.one(self.events("record"), "verified")["next"], "run run.py close 1")
        verdict = self.one(self.events("close", str(task)), "verdict")
        self.assertEqual(verdict["next"], cancel)
        self.assertEqual(self.one(self.events("record"), "unclosed")["next"], cancel)
        self.ok("round", str(task), "--cancel")
        self.assert_awaiting(task)

    def test_119_launch_and_adopt_refuse_a_round_and_launch_after_abandon_drops_it(self):
        task, wt, head, onto = self.waiting()
        self.started(task)
        for args in (("launch", str(task)), ("adopt", str(task), "--branch", "worktree-task-1", "--head", head[:7])):
            self.assertIn("is in a rebase round (attempt 2); run.py round 1 --cancel ends it", self.refused(*args))
        self.ok("abandon", str(task), "died", "--why", "tested")
        self.ok("launch", str(task), "--attempt", "3")
        meta = self.meta(task)
        self.assertFalse(set(meta) & {"round", "round_from", "round_verdict", "round_onto"})
        self.assertEqual((meta["rounds"], meta["attempt"], meta["phase"]), (1, 3, "running"))
        with open(os.path.join(self.root, ".agentic-team", "briefs", "task-1-3.md")) as fh:
            self.assertIn("Read the previous report under UPSTREAM and build on it", fh.read())

    def test_119_cancel_refuses_a_request_merged_after_a_ci_push(self):
        task, wt, head, onto = self.waiting()
        self.started(task)
        new = self.resolve(wt, onto)
        self.git("push", "-q", "-f", "origin", f"{new}:refs/heads/task-1")  # what a CI verify of the round does
        self.tg("edit", str(task), "--meta", f"pushed={new}")
        self.agents(self.row("task-1", 2))
        self.fake_host(head=new, state="MERGED", merge_state="UNKNOWN", merge_commit="c" * 40)
        before = self.meta(task)
        self.assertIn(f"{self.label()} is merged; run.py record records it", self.refused("round", str(task), "--cancel"))
        self.assertEqual(self.meta(task), before)
        self.assertEqual(self.calls("stop"), [])
        self.assertEqual(self.remote_sha(), new)
        merged = self.one(self.events("record"), "merged")
        self.assertIn(f"its head {new[:7]} is not the verified {head[:7]}: recorded merged_by=operator, with no verdict",
                      merged["detail"])
        meta = self.meta(task)
        self.assertEqual((meta["merged_by"], meta["pushed"]), ("operator", new))
        self.assertNotIn("verdict", meta)

    def test_119_close_with_another_ref_does_not_carry_the_verdict(self):
        task, wt, head, onto = self.waiting(conflict=False)
        self.started(task)
        self.git("fetch", "-q", "origin", "main")
        self.git("rebase", "-q", onto, cwd=wt)
        new = self.git("rev-parse", "HEAD", cwd=wt)
        self.pass_report(task, attempt=2, wt=wt, head=new)
        self.agents(self.finished("task-1", 2))
        extra = self.wt_commit(wt, "unverified.txt", "x\n")
        self.assertIn("has no verifier verdict", self.refused("close", str(task), "--ref", extra))
        meta = self.meta(task)
        self.assertNotIn("verdict", meta)
        self.assertEqual(meta["round_from"], head)
        self.assertEqual([r for r in self.results(task) if r["kind"] == "verify" and r["attempt"] == 2], [])
        self.ok("close", str(task), "--ref", extra, "--verdict", "test-verified", "--ran", "make test")
        (row,) = [r for r in self.results(task) if r["kind"] == "verify" and r["attempt"] == 2]
        self.assertNotIn("Carried:", row["body"])
        self.assertEqual(self.meta(task)["verdict_ref"], extra)

    def test_119_cancel_refuses_a_worktree_left_on_another_branch(self):
        task, wt, head, onto = self.waiting()
        self.started(task)
        self.git("fetch", "-q", "origin", "main")
        self.git("switch", "-q", "-c", "tmp", cwd=wt)
        self.assertNotEqual(subprocess.run(["git", "-C", wt, "merge", onto], capture_output=True).returncode, 0)
        self.agents(self.row("task-1", 2))
        before = self.meta(task)
        self.assertIn("is on tmp, not worktree-task-1", self.refused("round", str(task), "--cancel"))
        self.assertEqual((self.meta(task), self.calls("stop")), (before, []))
        self.git("merge", "--abort", cwd=wt)
        self.git("switch", "-q", "-c", "tmp2", cwd=wt)
        self.assertNotEqual(subprocess.run(["git", "-C", wt, "rebase", onto], capture_output=True).returncode, 0)
        self.assertIn("after git rebase --abort, .claude/worktrees/task-1 is on tmp2, not worktree-task-1",
                      self.refused("round", str(task), "--cancel"))
        meta = self.meta(task)
        self.assertEqual((meta["round_from"], meta["phase"]), (head, before["phase"]))
        self.assertNotIn("verdict", meta)
        self.assertFalse(self.git("for-each-ref", "refs/agentic-team/round/"))

    def test_119_the_closed_refusal_names_a_round_only_when_round_takes_it(self):
        task, wt, head, onto = self.waiting()
        self.assertIn("on a conflict: run.py round 1 rebase; to redo it", self.refused("launch", str(task)))
        self.tg("edit", str(task), "--meta", "rounds=3")
        self.assertIn("on a conflict: run.py round 1 rebase --attempt 2 to override the cap of 3 rounds; to redo it",
                      self.refused("launch", str(task)))

    def test_119_hints_inside_a_round_name_the_round_not_launch(self):
        task, wt, head, onto = self.waiting()
        self.started(task)
        redo = (f"run.py round 1 --cancel (the task waits again at {head[:7]}), then run.py round 1 rebase for a new "
                "round")
        self.add_result(task, "ISSUES", f"Task: 1\nStatus: ISSUES\nHead: {head}\nCheckpoint: {CHECKPOINT}\n", attempt=2)
        self.agents(self.finished("task-1", 2))
        err = self.refused("verify", str(task))
        self.assertIn(f"reported ISSUES, not PASS; {redo}", err)
        self.assertNotIn("launch", err)
        self.add_result(task, "PASS", f"Task: 1\nStatus: PASS\nHead: {self.resolve(wt, onto)}\nCheckpoint: {CHECKPOINT}\n",
                        attempt=2)
        self.add_result(task, "ISSUES", "Status: ISSUES\nVerdict: verify-failed\nIssues:\n- blocking: f.txt lost ours\n",
                        kind="verify", attempt=2, by="verify-1-2")
        err = self.refused("close", str(task), "--verdict", "test-verified", "--override-verifier", "flaky",
                           "--ran", "https://ci.example/run/1")
        self.assertIn(f"a verify-failed verdict needs a new round ({redo}), not an override", err)
        self.agents()
        self.add_result(task, "STOPPED", "Session: s\nWorktree: w\nBranch: b\nStopped: now\nReason: pause\nFiles: x\n",
                        attempt=2, by="manager")
        self.git("switch", "-q", "-c", "elsewhere", cwd=wt)
        stopped = self.one(self.events("record"), "stopped")
        self.assertIn("nothing committed", stopped["detail"])
        self.assertEqual(stopped["next"], "fix the branch (.claude/worktrees/task-1 is on elsewhere, not worktree-task-1; "
                                          "run git -C .claude/worktrees/task-1 switch worktree-task-1), then run.py round 1 "
                                          f"--cancel (the task waits again at {head[:7]})")


class FolderFixTest(Base):
    """#127, the two folder fixes: a verifier folder goes once its verdict is recorded, and a completed task's clean folder
    goes while the branch that holds its HEAD stays."""

    def failed_verdict(self):
        """A task whose worker passed and whose verifier, in its own folder at the worker's Head, said verify-failed."""
        task = self.running_task(sessions=[self.entry(1), self.entry(1, kind="verify")])
        wt, head = self.pass_report(task)
        self.worktree("verify-1-1", head)
        self.add_result(task, "ISSUES", "Status: ISSUES\nVerdict: verify-failed\nIssues:\n- blocking: a check fails\n",
                        kind="verify", by="verify-1-1")
        self.agents(self.finished("task-1"), self.finished("verify-1-1"))
        self.rows_only("sess-verify-1-1")
        return task, wt, head

    def rows_only(self, *sids):
        with open(self.rm_file, "w") as fh:
            json.dump({sid: {"row_only": True} for sid in sids}, fh)

    def test_verifier_folder_with_its_own_commit_is_kept_at_close(self):
        task, wt, head = self.failed_verdict()
        side = self.wt_commit(self.wt_path("verify-1-1"), "probe.txt")
        events = self.events("close", str(task))
        self.assertEqual([e["detail"] for e in self.named(events, "kept")],
                         [f"verify-1-1: HEAD {side[:7]} is not the Head: of a worker result of the task"])
        self.assertTrue(os.path.isdir(self.wt_path("verify-1-1")))
        self.assertEqual(self.calls("rm"), [])

    def test_verifier_folder_whose_branch_holds_a_commit_that_head_left_is_kept_at_close(self):
        task, wt, head = self.failed_verdict()
        folder = self.wt_path("verify-1-1")
        side = self.wt_commit(folder, "probe.txt")
        self.git("checkout", "-q", "--detach", head, cwd=folder)
        events = self.events("close", str(task))
        self.assertEqual([e["detail"] for e in self.named(events, "kept")],
                         [f"verify-1-1: commit {side[:7]} of branch worktree-verify-1-1 is not merged, and no other branch holds it"])
        self.assertEqual(self.git("rev-parse", "worktree-verify-1-1"), side)
        self.assertEqual(self.calls("rm"), [])

    def test_verifier_folder_that_a_process_or_a_lock_uses_is_kept_at_close_before_any_claude_rm(self):
        if not shutil.which("lsof"):
            self.skipTest("lsof is not installed")
        task, wt, head = self.failed_verdict()
        self.rows_only()  # here `claude rm` would delete the folder
        folder = self.wt_path("verify-1-1")
        child = subprocess.Popen(["sleep", "60"], cwd=folder)
        self.addCleanup(lambda: (child.kill(), child.wait()))
        events = self.events("close", str(task))
        self.assertEqual([e["detail"] for e in self.named(events, "kept")], [f"verify-1-1: process {child.pid} (sleep) uses it"])
        child.kill()
        child.wait()
        self.fresh()
        task, wt, head = self.failed_verdict()
        self.rows_only()
        self.git("worktree", "lock", "--reason", "keep me", self.wt_path("verify-1-1"))
        events = self.events("close", str(task))
        self.assertEqual([e["detail"] for e in self.named(events, "kept")], ["verify-1-1: locked (keep me)"])
        self.assertEqual(self.calls("rm"), [])
        self.assertTrue(os.path.isdir(self.wt_path("verify-1-1")))

    def test_verifier_folder_removed_at_the_next_launch_and_at_abandon(self):
        task, wt, head = self.failed_verdict()
        self.worktree("verify-1-1-2", head)  # a second verifier of the attempt, left by --again
        self.agents(self.finished("task-1"), self.finished("verify-1-1"), self.finished("verify-1-1-2"))
        self.rows_only("sess-verify-1-1", "sess-verify-1-1-2")
        events = self.events("launch", str(task))
        self.assertEqual(sorted(e["detail"] for e in self.named(events, "removed") if e["session"] is None),
                         [f"worktree verify-1-1 (at {head[:7]}, the Head of a worker result)",
                          f"worktree verify-1-1-2 (at {head[:7]}, the Head of a worker result)"])
        self.assertEqual([f for f in self.worktree_state()[2] if f.startswith("verify-")], [])
        self.fresh()
        task, wt, head = self.failed_verdict()
        events = self.events("abandon", str(task), "stuck", "--why", "tested")
        abandoned = self.one(events, "abandoned")
        self.assertNotIn("verify-1-1", abandoned["detail"])
        self.assertIn("task-1", abandoned["detail"])
        self.assertFalse(os.path.isdir(self.wt_path("verify-1-1")))

    def test_completed_task_detached_folder_that_no_branch_holds_is_kept(self):
        task = self.add_task(attempt=1, verdict_ref=SHA_A, merged_at="x", merged_by="operator",
                             sessions=json.dumps([self.entry(1)]))
        self.tg("done", str(task))
        wt = self.worktree("task-1")
        loose = self.wt_commit(wt)
        self.git("checkout", "-q", "--detach", loose, cwd=wt)
        self.git("branch", "-f", "worktree-task-1", "main")
        self.agents(self.finished("task-1"))
        self.rows_only("sess-task-1-1")
        events = self.events("merged", str(task))
        self.assertEqual([e["detail"] for e in self.named(events, "kept")],
                         [f"task-1: commit {loose[:7]} is not merged, and no branch holds it"])
        self.assertTrue(os.path.isdir(wt))


class BriefWiringTest(Base):
    """Each value of the project, the task and the attempt that a brief is written from reaches it. The text for each value is
    test_briefs.py."""

    CONFIG = """
        [constraints]
        forbidden = ["send nothing"]
        [brief]
        carried_report_bytes = 200
        carried_total_bytes = 800
        [scope]
        adjacent = ["own-lint"]
        [report]
        summary_lang = "zh"
        require_ran = { "code" = ["reuse:"] }
        checks = ["true"]
        check_timeout_seconds = 90
        [compat]
        external_users = true
        [autonomy]
        grant = "ship docs"
        always_pause = ["money"]
        [verify]
        revisions_per_attempt = 0
        [models.overrides]
        "deep audit" = { model = "opus" }
        """

    def role(self):
        folder = os.path.join(self.root, ".claude", "agentic-team", "roles")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "vars.md"), "w") as fh:
            fh.write("---\nfits: tests\n---\n\n## Method\n\nMethod of {{TASK_ID}}.\n\n## Review\n\nReview.\n")

    def test_a_worker_brief_gets_each_value_of_the_project_and_the_task(self):
        self.write_config(self.CONFIG, sessions='timezone_label = "SGT"\n')
        self.role()
        record = json.dumps({"workflow": "feature", "stages": [{"id": "build"}]})
        parent = self.add_task("Feature", workflow_record=record)
        upstream = self.add_task("Base work")
        self.tg("start", str(upstream))
        self.add_result(upstream, "PASS", "Status: PASS\nFiles: src/base.py\n")
        self.tg("done", str(upstream))
        task = self.add_task("Sweep domains", depends=(upstream,), role="vars", tier="deep audit", stage="build")
        self.tg("edit", str(task), "--parent", str(parent))
        issues = "".join(f"- blocking: finding {i:02d} {'x' * 40}\n" for i in range(12))
        self.add_result(task, "ISSUES", f"Status: ISSUES\nIssues:\n{issues}Checkpoint: c\n")
        self.tg("edit", str(task), "--meta", "attempt=1")
        text = self.brief(task, "--base", "main")
        self.assertTrue(text.startswith(f"# Task {task} — Sweep domains\n\nProject: demo\nTime zone: SGT\n"), text[:90])
        session = f"task-{task}-2"
        for want in (f"- Workflow: feature #{parent}, stage build (1 of 1)", "- send nothing", "`own-lint`: ",
                     "Write the `Summary:` line in Chinese.", "the documented public interface keeps the old form",
                     "- Standing grant: ship docs\n- Always pause for: money", f"Method of {task}.",
                     "start a non-fork Sonnet subagent", ' --require-ran "reuse:" --check="true" --check-timeout 90',
                     os.path.join(self.wt_path(f"task-{task}"), ".agentic-team", f"ask-{session}.md"),
                     "blocking: finding 00", "brief.carried_total_bytes` (800 bytes)"):
            self.assertIn(want, text)
        for absent in ("blocking: finding 11", "\nRevision. After your report", "no external users"):
            self.assertNotIn(absent, text)

    def test_a_worker_brief_of_a_project_with_the_defaults(self):
        task = self.add_task(tier="judgement")
        text = self.brief(task)
        self.assertIn("start a non-fork Sonnet subagent", text)
        self.assertIn("no external users", text)
        self.assertIn("\nRevision. After your report", text)
        self.assertFalse(os.path.exists(os.path.join(self.root, ".agentic-team", "proof")))  # a dry run writes nothing

    def test_the_required_ran_prefixes_are_those_of_the_verify_kind(self):
        self.write_config('[report]\nrequire_ran = { "code" = ["reuse:"], "design-doc" = ["self-check:"] }\n')
        text = self.brief(self.add_task(verify_kind="design-doc"))
        self.assertIn(' --require-ran "self-check:"', text)
        self.assertNotIn(' --require-ran "reuse:"', text)


class RevisionTest(Base):
    """#127, fix in place: a verifier's verify-failed verdict is fixed by the attempt's own worker session in its own
    worktree (run.py revise), and the same verifier session judges the new head."""

    W, V = "sid-worker-1", "sid-verifier-1"

    def setUp(self):
        super().setUp()
        self.env["FAKE_CLAUDE_STOP_CLEARS_STATUS"] = "1"  # as the real CLI: a stopped row loses its status and pid

    def transcript(self, folder, sid):
        path = os.path.join(self.home, ".claude", "projects", re.sub(r"[^A-Za-z0-9]", "-", self.wt_path(folder)))
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, f"{sid}.jsonl"), "w") as fh:
            fh.write(transcript(10))

    def kept(self, folder="task-1", worker=None, verifier=None, extra=()):
        """The rows of an idle worker and an idle verifier whose processes still run (kept for a revision)."""
        rows = [{"id": "sess-task-1-1", "name": "task-1-1", "cwd": self.wt_path("task-1"), "status": "idle",
                 "state": "done", "pid": 4242, "sessionId": self.W, **(worker or {})},
                {"id": "sess-verify-1-1", "name": "verify-1-1", "cwd": self.wt_path(folder), "status": "idle",
                 "state": "done", "pid": 4243, "sessionId": self.V, **(verifier or {})}]
        self.agents(*rows, *extra)
        return rows

    def assert_resumed(self, argv, sid, name):
        """A resume of session `sid` under `name`, with the model, permission mode and settings of a start."""
        self.assertEqual(argv[:5], ["--bg", "--resume", sid, "--agent", "agentic-team:worker"])
        options = {a: argv[i + 1] for i, a in enumerate(argv[:-1]) if a.startswith("--") and a != "--bg"}
        settings = self.verifier_settings() if name.startswith("verify") else self.worker_settings(1, 1)
        self.assertEqual((options["--name"], options["--permission-mode"], options["--settings"]), (name, "auto", settings))
        entry = next(e for e in self.meta(1)["sessions"] if sid.endswith(str(e.get("sessionId"))))
        self.assertEqual(options["--model"], entry["model"])
        self.assertNotIn("--worktree", argv)

    def issues(self, lines=("src/a.py:1: a check fails",), by="verify-1-1"):
        return (f"Task: 1\nStatus: ISSUES\nVerdict: verify-failed\nIssues:\n" + "".join(f"- blocking: {x}\n" for x in lines)
                + f"Checkpoint: {CHECKPOINT}\n")

    def failed(self, seat="task", lines=("src/a.py:1: a check fails",), config="", close=True, body=None, **meta):
        """Attempt 1 of task 1, launched by run.py, passed; its verifier (seat task: in task-1; own: in verify-1-1) said
        verify-failed with blocking `lines`; both sessions are kept. With `close` the verdict is recorded."""
        self.write_config(f'[verify]\nseat = "{seat}"\n' + config)
        revision = meta.pop("revision", None)
        task = self.add_task(**meta)
        self.ok("launch", str(task))
        if revision is not None:  # launch unsets it: the revisions this attempt has had
            self.tg("edit", str(task), "--meta", f"revision={revision}")
            for number in range(1, revision + 1):  # the revise rows that run.py revise filed before the meta
                self.add_result(task, "OPEN", f"Revision: {number}\nFrom: verify #1\nHead: abc\n", kind="revise", by="manager")
        wt, head = self.pass_report(task)
        folder = "task-1" if seat == "task" else "verify-1-1"
        if seat == "own":
            self.worktree("verify-1-1", head)
        entries = self.meta(task)["sessions"]
        entries[0]["sessionId"] = self.W
        entries.append({"id": "sess-verify-1-1", "kind": "verify", "attempt": 1, "name": "verify-1-1", "worktree": folder,
                        "model": "opus", "sessionId": self.V})
        self.record_sessions(task, *entries)
        self.transcript("task-1", self.W)
        self.transcript(folder, self.V)
        self.kept(folder)
        self.verify_row = self.add_result(task, "ISSUES", body or self.issues(lines), kind="verify", by="verify-1-1")["id"]
        events = self.events("close", str(task)) if close else None
        return task, wt, head, events

    def revised(self, **kw):
        task, wt, head, _ = self.failed(**kw)
        return task, wt, head, self.events("revise", str(task))

    def second_pass(self, task, wt, text="fixed\n"):
        """The woken worker acks its findings, commits a fix and files PASS again; its new row is idle afterwards."""
        head = self.commit_file("fix.txt", text, cwd=wt)
        self.add_result(task, "PASS", f"Task: 1\nStatus: PASS\nRevision: 1\nBranch: worktree-task-1\nHead: {head}\n"
                        f"Worktree: {wt}\nDeviations: finding F1: fixed\nCheckpoint: {CHECKPOINT}\n", by="task-1-1")
        rows = json.load(open(self.agents_file))
        for row in rows:
            if row["id"].startswith("sess-copy"):
                row.update(status="idle", state="done")
        self.agents(*rows)
        return head

    def refused(self, *args, code=2):
        out = self.run_cmd(*args)
        self.assertEqual(out.returncode, code, out.stdout + out.stderr)
        return out.stderr

    def test_a_revise_that_died_after_the_resume_starts_no_second_worker(self):
        task, wt, head, _ = self.failed()
        out = self.run_cmd("revise", str(task), env=dict(self.env, FAKE_CLAUDE_RESUME_KILLS_CALLER="1"))
        self.assertEqual(out.returncode, -signal.SIGKILL, out.stderr)
        started = len(self.calls("--bg"))
        self.ok("record")
        self.ok("record")
        self.assertEqual(len(self.calls("--bg")), started)
        self.assertEqual(self.results(task)[-1]["kind"], "steer")  # no DIED or BLOCKED row on the live worker

    def test_a_resumed_verifier_that_died_after_the_resume_is_recorded_once(self):
        for seat in ("own", "task"):
            with self.subTest(seat=seat):
                self.fresh()
                self.env["FAKE_CLAUDE_STOP_CLEARS_STATUS"] = "1"
                task, wt, head, _ = self.revised(seat=seat)
                self.second_pass(task, wt)
                self.ok("record")
                out = self.run_cmd("verify", str(task), env=dict(self.env, FAKE_CLAUDE_RESUME_KILLS_CALLER="1"))
                self.assertEqual(out.returncode, -signal.SIGKILL, out.stderr)
                started = len(self.calls("--bg"))
                self.ok("record")
                meta = self.meta(task)
                entry = meta["sessions"][-1]
                self.assertEqual((entry["id"], entry["kind"], entry["resumed_from"], "launching" in meta, meta["phase"]),
                                 ("sess-copy-2", "verify", "sess-verify-1-1", False, "verifying"))
                self.assertEqual(len(self.calls("--bg")), started)

    def test_a_resume_of_a_verifier_that_failed_is_not_recorded_as_a_verify(self):
        self.env["FAKE_CLAUDE_STOP_CLEARS_STATUS"] = "1"
        task, wt, head, _ = self.revised(seat="own")
        self.second_pass(task, wt)
        self.ok("record")
        entries = self.meta(task)["sessions"]
        out = self.run_cmd("verify", str(task), env=dict(self.env, FAKE_CLAUDE_RESUME_FAIL="No conversation found"))
        self.assertEqual(out.returncode, 1)
        self.assertIn("the last start failed", self.refused("verify", str(task), "--again"))
        self.ok("record")
        meta = self.meta(task)
        self.assertEqual((meta["sessions"], "launching" in meta), (entries, True))
        self.age_launching(task, 120)
        self.ok("verify", str(task), "--again")  # the rows the verifier filed before the resume say nothing about it
        self.assertEqual(self.meta(task)["sessions"][-1]["kind"], "verify")
        self.assertNotIn("resumed_from", self.meta(task)["sessions"][-1])

    # --- the hint and the cap

    def test_cap_zero_keeps_old_path(self):
        task, wt, head, events = self.failed(config="revisions_per_attempt = 0\n")
        self.assertEqual(self.one(events, "verdict")["next"], "fix round: run.py launch 1")
        self.assertIn("revisions are off", self.refused("revise", str(task)))
        self.assertEqual(self.calls("stop"), [])  # no kept session is stopped either: 0.23.0 behaviour

    def test_the_rows_of_a_revision_follow_the_list_order_not_the_id(self):
        import run as runner
        local = 10**15  # the Taskgraph GitHub backend's range for local result kinds
        rows = [{"id": 40, "kind": "task", "attempt": 1}, {"id": local + 1, "kind": "steer", "attempt": 1},
                {"id": 50, "kind": "revise", "attempt": 1, "author": "manager"}, {"id": local + 2, "kind": "ack", "attempt": 1},
                {"id": 60, "kind": "task", "attempt": 1}, {"id": 70, "kind": "task", "attempt": 2}]
        self.assertEqual([r["id"] for r in lifecycle.current_rows(rows, 1)], [local + 2, 60])
        self.assertEqual([r["id"] for r in lifecycle.current_rows(rows[:2], 1)], [40, local + 1])

    def test_the_rows_of_a_revision_by_number_follow_the_list_order_not_the_id(self):
        import run as runner
        local = 10**15  # a `revise` row of a project that keeps the kind local has an id in this range
        rows = [{"id": 10, "kind": "task", "attempt": 1}, {"id": 20, "kind": "verify", "attempt": 1, "status": "ISSUES"},
                {"id": local + 1, "kind": "revise", "attempt": 1, "author": "manager"},
                {"id": 30, "kind": "task", "attempt": 1}, {"id": 40, "kind": "verify", "attempt": 1, "status": "PASS"},
                {"id": 50, "kind": "task", "attempt": 2}]
        self.assertEqual([r["id"] for r in lifecycle.revision_rows(rows, 1, 0)], [10, 20])
        self.assertEqual([r["id"] for r in lifecycle.revision_rows(rows, 1, 1)], [30, 40])
        self.assertIsNone(lifecycle.revision_rows(rows, 1, 2))

    def test_a_task_in_a_revision_that_this_machine_has_no_revise_row_for_is_refused(self):
        task, wt, head, events = self.revised()
        self.assertEqual(self.meta(task)["revision"], 1)
        self.ok("status")
        self.tg("edit", str(task), "--meta", "revision=2")
        err = self.refused("verify", str(task))
        self.assertIn("is in revision 2, but this machine has 1 `revise` row(s)", err)
        self.assertIn("results.local", err)

    def test_record_takes_no_action_on_a_task_in_a_revision_this_machine_has_no_revise_row_for(self):
        task, wt, head, events = self.revised()
        self.tg("edit", str(task), "--meta", "revision=2")
        before = [r["id"] for r in self.results(task)]
        events = self.events("record")
        gap = self.one(events, "revision-gap")
        self.assertEqual(gap["task"], task)
        self.assertIn("revision 2, but this machine has 1 `revise` row(s)", gap["detail"])
        self.assertIn("results.local", gap["next"])
        self.assertEqual([e["event"] for e in events if e["task"] == task], ["revision-gap"])
        self.assertEqual([r["id"] for r in self.results(task)], before)  # no salvage, no DIED
        self.assertEqual(self.meta(task)["revision"], 2)

    def categorised(self, category="test"):
        return (f"Task: 1\nStatus: ISSUES\nVerdict: verify-failed\nIssues: blocking[{category}]: src/a.py:1: a check fails\n"
                f"Checkpoint: {CHECKPOINT}\n")

    def failed_twice(self):
        task, wt, head, _ = self.failed(close=False, body=self.categorised())
        second = self.add_result(task, "ISSUES", self.categorised(), kind="verify", by="verify-1-1")["id"]
        self.events("close", str(task))
        return task, second

    def test_revise_refuses_after_two_failures_on_one_category_until_a_premise_is_given(self):
        task, second = self.failed_twice()
        events = self.events("record")
        self.assertIn("blocking[test] failed twice", self.one(events, "premise-hint")["detail"])
        self.assertEqual(self.one(events, "premise-hint")["next"], f'run.py revise {task} --premise "<one sentence>"')
        err = self.refused("revise", str(task))
        self.assertIn("open premise-hint (blocking[test] failed twice", err)
        self.assertEqual([c for c in self.calls("--bg") if "--resume" in c], [])  # nothing was woken
        self.assertEqual([r for r in self.results(task) if r["kind"] == "revise"], [])
        self.assertEqual(self.meta(task)["phase"], "verdict_failed")

    def test_revise_refused_for_unlabelled_issues(self):
        task, wt, head, _ = self.failed(close=False)
        self.add_result(task, "ISSUES", "Task: 1\nStatus: ISSUES\nVerdict: verify-failed\nIssues:\n- the docs are wrong\n"
                        f"Checkpoint: {CHECKPOINT}\n", kind="verify", by="verify-1-1")
        self.tg("edit", str(task), "--meta", "verdict=verify-failed", "phase=verdict_failed")
        self.assertIn("blocking", self.refused("revise", str(task)))
        self.assertEqual([r for r in self.results(task) if r["kind"] in ("revise", "steer")], [])

    def test_revise_refused_for_ci_verdict(self):
        task, wt, head, _ = self.failed()
        self.tg("edit", str(task), "--meta", "verify_mode=ci:test")
        self.assertIn("verify_mode", self.run_cmd("revise", str(task)).stderr)
        self.assertEqual([r for r in self.results(task) if r["kind"] == "revise"], [])

    def test_revise_refused_over_cap(self):
        task, wt, head, events = self.failed(revision=2)
        self.assertEqual(self.one(events, "verdict")["next"], "fix round: run.py launch 1")
        self.assertIn("2 of 2 revisions", self.refused("revise", str(task)))

    def test_plan_key_revisions_overrides_cap(self):
        task, wt, head, events = self.failed(revisions=0)
        self.assertEqual(self.one(events, "verdict")["next"], "fix round: run.py launch 1")
        self.fresh()
        self.env["FAKE_CLAUDE_STOP_CLEARS_STATUS"] = "1"
        task, wt, head, events = self.failed(revisions=3, revision=2)
        self.assertEqual(self.one(events, "verdict")["next"], "revise: run.py revise 1")
        self.assertEqual(self.meta(task)["revision"], 2)
        self.ok("revise", str(task))
        self.assertEqual(self.meta(task)["revision"], 3)

    def test_revise_refused_when_worker_gone(self):
        def gone_transcript():
            shutil.rmtree(os.path.join(self.home, ".claude", "projects", re.sub(r"[^A-Za-z0-9]", "-", self.wt_path("task-1"))))
            self.transcript("task-1", self.V)  # the verifier's stays

        def no_session_id():  # neither recorded nor listed by claude agents
            entries = self.meta(1)["sessions"]
            entries[0].pop("sessionId")
            self.record_sessions(1, *entries)
            rows = json.load(open(self.agents_file))
            rows[0].pop("sessionId")
            self.agents(*rows)

        cases = [(gone_transcript, "has no transcript"), (no_session_id, "no full session id"),
                 (lambda: self.kept(worker={"state": "failed"}), "is failed"),
                 (lambda: shutil.move(self.wt_path("task-1"), os.path.join(self.dir, "moved")), "is gone")]
        for index, (breaks, why) in enumerate(cases):
            if index:
                self.fresh()
                self.env["FAKE_CLAUDE_STOP_CLEARS_STATUS"] = "1"
            task, wt, head, _ = self.failed(close=False)
            breaks()
            verdict = self.one(self.events("close", str(task)), "verdict")
            self.assertEqual(verdict["next"], "fix round: run.py launch 1", why)
            self.assertIn(why, self.refused("revise", str(task)))

    def test_revise_refused_after_keep_time(self):
        task, wt, head, _ = self.failed()
        worker = [r for r in self.results(task) if r["kind"] == "task"][-1]["id"]
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE results SET at=? WHERE id=?", (RevisionTest.old(90), worker))
        events = self.events("record")
        self.assertEqual(self.one(events, "unclosed")["next"], "fix round: run.py launch 1")
        stopped = self.named(events, "kept-session-stopped")
        self.assertEqual(sorted(e["session"] for e in stopped), ["sess-task-1-1", "sess-verify-1-1"])
        self.assertIn("was stopped", self.refused("revise", str(task)))

    def test_revise_refused_when_verifier_gone(self):
        task, wt, head, _ = self.failed()
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE results SET at=? WHERE id=?", (RevisionTest.old(61), self.verify_row))
        self.assertIn("verifier's row", self.refused("revise", str(task)))
        self.assertEqual(self.one(self.events("record"), "unclosed")["next"], "fix round: run.py launch 1")

    def test_revise_refused_full_cap(self):
        task, wt, head, _ = self.failed(config="")
        self.write_config('[verify]\nseat = "task"\n', sessions="max_parallel = 1\n")
        other = self.add_task(start=True, attempt=1, sessions=json.dumps([self.entry(2)]))
        rows = json.load(open(self.agents_file)) + [self.row(f"task-{other}")]
        self.agents(*rows)
        self.assertIn("cap full", self.refused("revise", str(task)))
        self.assertEqual(self.meta(task)["phase"], "verdict_failed")
        self.assertEqual(self.meta(task)["verdict"], "verify-failed")

    # --- messages in a revision

    def test_steer_cli_refuses_kind_finding(self):
        task, wt, head, _ = self.revised()
        path = os.path.join(self.dir, "steer.txt")
        with open(path, "w") as fh:
            fh.write("look at b\n")
        self.assertIn("run.py revise", self.refused("steer", str(task), "--file", path, "--kind", "finding"))

    def test_report_refused_until_every_finding_acked(self):
        task, wt, head, _ = self.revised(lines=("src/a.py:1: one", "src/b.py:2: two"))
        ctx = self.inbox_file(f"{task}-1.ctx.json")
        report = os.path.join(self.dir, "report.md")
        with open(report, "w") as fh:
            fh.write(f"Task: 1\nStatus: PASS\nRevision: 1\nCheckpoint: {CHECKPOINT}\n")

        def mailbox(*args):
            return subprocess.run([sys.executable, self.MAILBOX_PY, "--ctx", ctx, *args], capture_output=True, text=True,
                                  env=self.env)

        (steer,) = [r["id"] for r in self.results(task) if r["kind"] == "steer"]
        self.assertEqual(mailbox("report", "--status", "PASS", "--body-file", report).returncode, 2)
        self.assertIn("missing F2", mailbox("ack", str(steer), "--action", "F1: fix a").stderr)
        self.add_result(task, "SEEN", f"Re: #{steer}\nAction: one line per finding: F1\nF1: fix a\n", kind="ack",
                        by="task-1-1")  # filed past the ack command: it names F1 only
        out = mailbox("report", "--status", "PASS", "--body-file", report)
        self.assertEqual(out.returncode, 2)
        self.assertIn(f"steer #{steer} has no ack that names each of its findings (missing: F2;", out.stderr)
        check = self.run_cmd("check-report", report, "--mailbox", ctx)
        self.assertEqual(check.returncode, 2)
        self.assertIn("(missing: F2;", check.stderr)
        out = mailbox("ack", str(steer), "--action", "F1: fix a", "--action", "F2: fix b")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("one line per finding: F1, F2; F1: fix a; F2: fix b", self.one(self.events("record"), "steer-seen")["detail"])
        self.assertEqual(mailbox("report", "--status", "PASS", "--body-file", report).returncode, 0, out.stderr)

    # --- the second PASS and the verifier's resume

    def test_a_revision_brief_gets_each_value_of_the_project_and_the_attempt(self):
        os.makedirs(os.path.join(self.root, "tests"))
        self.commit_file(os.path.join("tests", "test_a.py"), "one\ntwo\n")
        lines = [f"src/a.py:{i}: a check fails {'x' * 40}" for i in range(6)]
        config = ('[brief]\ncarried_report_bytes = 150\ncarried_total_bytes = 200\n[report]\nsummary_lang = "zh"\n'
                  "[merge_rules]\nenabled = true\n")
        task, wt, head, _ = self.failed(lines=lines, config=config)
        self.accept_orders()
        self.ok("revise", str(task))
        self.commit_file(os.path.join("tests", "test_a.py"), "one\n", cwd=wt)
        new = self.second_pass(task, wt)
        self.ok("verify", str(task))
        rows = self.results(task)
        run_dir = os.path.join(self.root, ".agentic-team")
        with open(os.path.join(run_dir, "briefs", f"task-{task}-1-verify-r1.md")) as fh:
            text = fh.read()
        self.assertEqual(text, briefs.render_revision(briefs.RevisionFacts(
            task=self.tg("show", str(task)), attempt=1, revision=1, name="verify-1-1", folder="task-1", old=head, new=new,
            worker=[r for r in rows if r["kind"] == "task"][-1], findings=[r for r in rows if r["kind"] == "verify"][-1],
            project="demo", python=sys.executable, tg_path=TG, db=self.db, run_dir=run_dir, check_script=RUN,
            mailbox_script=self.MAILBOX_PY,
            report_file=os.path.join(self.wt_path("task-1"), ".agentic-team", "report-verify-1-1.md"), carried_report_bytes=150,
            carried_total_bytes=200, edited_tests=("tests/test_a.py",), ci=None, summary_lang="zh")))

    def test_140_a_revision_verify_moves_the_ci_ref_to_the_new_head(self):
        self.host = "github"
        self.git("push", "-q", "origin", "main")
        task, wt, head, _ = self.failed(config='[merge]\nmode = "pr"\nhost = "github"\nbase = "main"\n')
        self.git("push", "-q", "-f", "origin", f"{head}:refs/heads/ci-{task}-1")  # verify --ci-ref of revision 0
        self.tg("edit", str(task), "--meta", "ci_refs=" + json.dumps([{"ref": f"ci-{task}-1", "head": head, "attempt": 1}]))
        self.ok("revise", str(task))
        new = self.second_pass(task, wt)
        events = self.events("verify", str(task))  # no --ci-ref: the attempt has a CI ref already
        self.assertEqual(self.one(events, "ci-ref")["detail"],
                         f"{new[:7]} on origin/ci-{task}-1; not the request's branch; a passing close or abandon deletes it")
        self.assertEqual(self.remote_sha(f"ci-{task}-1"), new)
        self.assertEqual(self.meta(task)["ci_refs"], [{"ref": f"ci-{task}-1", "head": new, "attempt": 1}])
        with open(os.path.join(self.root, ".agentic-team", "briefs", f"task-{task}-1-verify-r1.md")) as fh:
            text = " ".join(fh.read().split())
        self.assertIn(f"CI ref: run.py pushed the head `{new}` to the scratch branch `ci-{task}-1`", text)
        self.assertIn(f"gh run list --branch ci-{task}-1 --commit {new}", text)
        self.assertNotIn(f"--commit {head}", text)
        self.assertIn(f"A CI run counts only for the commit it ran on: a run of the old head, or of any commit but `{new}`, "
                      "proves nothing about the new head.", text)

    def test_verify_new_session_when_verifier_died_after_revise(self):
        task, wt, head, _ = self.revised()
        self.second_pass(task, wt)
        rows = json.load(open(self.agents_file))
        for row in rows:
            if row["id"] == "sess-verify-1-1":
                row.update(state="failed")
                row.pop("pid")
        self.agents(*rows)
        events = self.events("verify", str(task))
        started = [c for c in self.calls("--bg") if "--resume" not in c][-1]
        self.assertEqual(started[started.index("--worktree") + 1], "task-1")  # the same seat
        self.assertEqual(started[started.index("--name") + 1], "verify-1-1-2")
        self.assertIn("cannot be resumed", self.one(events, "verifying")["detail"])
        self.assertEqual(self.meta(task)["sessions"][-1]["revision"], 1)

    # --- the verifier's seat

    def ready(self, seat="task"):
        self.write_config(f'[verify]\nseat = "{seat}"\n')
        task = self.add_task()
        self.ok("launch", str(task))
        wt, head = self.pass_report(task)
        self.agents({"id": "sess-task-1-1", "name": "task-1-1", "cwd": wt, "status": "idle", "state": "done", "pid": 4242})
        return task, wt, head

    # --- the verifier's base checkout (a git worktree that run.py adds before the session starts)

    def base_ready(self, seat="task"):
        """A task with a PASS report whose verify base is the commit before the worker's: (task, base sha, head)."""
        task, wt, head = self.ready(seat)
        base = self.git("rev-parse", "HEAD")
        self.tg("edit", str(task), "--meta", "base=" + json.dumps(base))
        return task, base, head

    def scratch_base(self, name="verify-1-1"):
        return os.path.join(self.root, ".agentic-team", "scratch", name, "base")

    def listed(self, path):
        return [line for line in self.git("worktree", "list", "--porcelain").splitlines() if line == f"worktree {os.path.realpath(path)}"]

    def test_a_base_that_cannot_be_added_falls_back_to_the_archive_text_and_says_why(self):
        task, base, head = self.base_ready()
        with open(os.path.join(self.root, ".agentic-team", "scratch"), "w") as fh:  # a file where the folder must go
            fh.write("x")
        events = self.events("verify", str(task))
        fallback = self.one(events, "base-fallback")
        self.assertIn(f"could not check the base {base[:7]} out at {self.scratch_base()}", fallback["detail"])
        self.assertIn("git archive", fallback["detail"])
        self.assertNotIn("base worktree", self.one(events, "verifying")["detail"])
        with open(os.path.join(self.root, ".agentic-team", "briefs", "task-1-1-verify.md")) as fh:
            text = fh.read()
        self.assertIn(f"`git archive {base} | tar -x -C {self.scratch_base()}` in the next", text)
        self.assertIn("`run` could not check the base out for you (", text)
        argv = self.calls("--bg")[-1]  # the verify still started
        self.assertEqual(argv[argv.index("--name") + 1], "verify-1-1")

    def test_verifier_leftovers_stashed_before_revise(self):
        self.commit_file("snap.txt", "one\n")
        task, wt, head, _ = self.failed()
        with open(os.path.join(wt, "snap.txt"), "w") as fh:
            fh.write("two\n")  # the verifier's test run updated a snapshot
        self.touch(wt, "gen.txt")
        events = self.events("revise", str(task))
        line = self.one(events, "verifier-leftovers")["detail"]
        self.assertIn('"agentic-team: verifier leftovers #1 attempt 1 revision 0"', line)
        self.assertEqual(self.git("status", "--porcelain", cwd=wt), "")
        self.assertIn("agentic-team: verifier leftovers #1 attempt 1 revision 0", self.git("stash", "list", cwd=wt))
        self.git("stash", "pop", "-q", cwd=wt)  # nothing was deleted
        self.assertEqual(open(os.path.join(wt, "snap.txt")).read(), "two\n")
        self.assertTrue(os.path.isfile(os.path.join(wt, "gen.txt")))
        stash = self.calls("--bg")
        self.assertTrue(any("--resume" in c for c in stash))

    def test_verifier_identity_by_session_name(self):
        task, wt, head = self.ready()
        self.ok("verify", str(task))
        self.agents({"id": "sess-task-1-1", "name": "task-1-1", "cwd": wt, "status": "idle", "state": "done"},
                    {"id": "sess-verify-1-1", "name": "renamed by the CLI", "cwd": wt, "status": "idle", "state": "done"})
        events = self.events("record")
        self.assertEqual(self.one(events, "no-verdict")["session"], "sess-verify-1-1")  # lost_verifier, verifier_rank
        self.add_result(task, "PASS", "Task: 1\nStatus: PASS\nVerdict: artifact-verified\n" f"Checkpoint: {CHECKPOINT}\n",
                        kind="verify", by="verify-1-1")
        events = self.events("record")
        self.assertIn("Verdict artifact-verified by verify-1-1", self.one(events, "verified")["detail"])  # verifier_filed
        status = self.ok("status").stdout
        self.assertNotIn("no result", status)

    def test_unrecorded_verifier_in_task_folder_not_read_as_worker(self):
        task, wt, head = self.ready()
        self.add_result(task, "ISSUES", self.issues(), kind="verify", by="verify-1-1")
        self.ok("close", str(task))
        self.agents({"id": "sess-task-1-1", "name": "task-1-1", "cwd": wt, "status": "idle", "state": "done"},
                    {"id": "sess-x", "name": "verify-1-1", "cwd": wt, "status": "idle", "state": "blocked"})
        events = self.events("launch", str(task))
        self.one(events, "launched")
        self.assertIn(["stop", "sess-x"], self.calls("stop"))  # an idle verifier with its verdict filed, not a live worker

    # --- the end of the kept sessions

    def test_launch_after_failed_revision_stops_kept_sessions(self):
        task, wt, head, _ = self.failed(config="revisions_per_attempt = 1\n", revision=1)
        events = self.events("launch", str(task))
        self.one(events, "launched")
        self.assertEqual(sorted(e["session"] for e in self.named(events, "kept-session-stopped")),
                         ["sess-task-1-1", "sess-verify-1-1"])
        brief = self.calls("--bg")[-1][-1]
        self.assertIn("Verifier report on the previous attempt", brief)
        self.assertIn("blocking: src/a.py:1: a check fails", brief)
        self.assertNotIn("revision", self.meta(task))

    def test_cleanup_removes_every_row_of_a_resume_chain(self):
        task, wt, head, _ = self.revised()
        self.second_pass(task, wt)
        self.ok("verify", str(task))
        rows = json.load(open(self.agents_file))
        for row in rows:
            row.update(status="idle", state="done")
            row.pop("pid", None)
        self.agents(*rows)
        self.add_result(task, "PASS", f"Task: 1\nStatus: PASS\nVerdict: artifact-verified\nCheckpoint: {CHECKPOINT}\n",
                        kind="verify", by="verify-1-1")
        self.orders("MERGE: verified branches into main\n")
        self.one(self.events("close", str(task)), "merged")
        removed = {c[1] for c in self.calls("rm")}
        self.assertEqual(removed, {"sess-task-1-1", "sess-verify-1-1", "sess-copy", "sess-copy-2"})

    # --- the review of 0.24.0

    def test_revise_moves_old_report_aside_and_record_salvages_no_stale_pass(self):
        task, wt, head, _ = self.failed()
        report = os.path.join(wt, ".agentic-team", "report-task-1-1.md")
        os.makedirs(os.path.dirname(report), exist_ok=True)
        old = f"Task: 1\nStatus: PASS\nHead: {head}\nCheckpoint: {CHECKPOINT}\n"
        with open(report, "w") as fh:
            fh.write(old)
        time.sleep(1.1)  # the revise row is filed after the report was written
        self.ok("revise", str(task))
        self.assertFalse(os.path.exists(report))
        self.assertEqual(open(report[:-3] + ".r0.md").read(), old)
        rows = json.load(open(self.agents_file))
        for row in rows:
            if row["id"] == "sess-copy":
                row.update(status="idle", state="done")
                row.pop("pid")
        self.agents(*rows)
        events = self.events("record")
        self.assertEqual(self.named(events, "salvaged"), [])
        self.one(events, "died")

    def test_revise_waits_for_verifier_turn(self):
        task, wt, head, _ = self.failed(close=False)
        self.kept(verifier={"status": "busy", "state": "working"})
        self.assertEqual(self.one(self.events("close", str(task)), "verdict")["next"], "revise: run.py revise 1")
        out = self.refused("revise", str(task))
        self.assertIn("run.py: the verifier session sess-verify-1-1 (verify-1-1, busy/working) is still working in the "
                      "attempt; run run.py record, and revise once its turn is over", out)
        self.assertEqual(self.named(self.events("record"), "kept-session-stopped"), [])

    def test_stop_order_releases_no_kept_session(self):
        task, wt, head, _ = self.failed()
        self.orders("STOP: a pause\n")
        self.assertEqual(self.named(self.events("record"), "kept-session-stopped"), [])
        self.assertEqual(self.calls("stop"), [])

    def test_seat_own_resume_moves_verifier_branch(self):
        task, wt, head, _ = self.revised(seat="own")
        new = self.second_pass(task, wt)
        self.ok("verify", str(task))
        self.assertEqual(self.git("rev-parse", "worktree-verify-1-1"), new)

    def test_replacement_stops_the_old_kept_verifier(self):
        task, wt, head, _ = self.revised()
        self.second_pass(task, wt)
        entries = self.meta(task)["sessions"]
        entries[1]["sessionId"] = "sid-gone"  # its transcript is gone: it cannot be resumed
        self.record_sessions(task, *entries)
        events = self.events("verify", str(task))
        self.assertEqual([e["session"] for e in self.named(events, "kept-session-stopped")], ["sess-verify-1-1"])
        self.assertIn("cannot be resumed", self.one(events, "verifying")["detail"])

    def test_resumed_session_id_filled_later(self):
        task, wt, head, _ = self.revised()
        self.second_pass(task, wt)
        entries = self.meta(task)["sessions"]
        entries[-1].pop("sessionId")  # claude agents did not list the resumed row yet
        self.record_sessions(task, *entries)
        self.ok("verify", str(task))
        chain = [e for e in self.meta(task)["sessions"] if e["id"] == "sess-copy"]
        self.assertEqual(chain[0].get("sessionId"), "copy-" + self.W)

    def test_verify_start_without_printed_id_records_the_new_row(self):
        task, wt, head = self.ready()
        row = {"id": "sess-v-new", "name": "a name the CLI chose", "cwd": wt, "status": "busy", "state": "working",
               "pid": 4600, "startedAt": int(time.time() * 1000) + 5000}
        env = dict(self.env, FAKE_CLAUDE_BG_SAID="", FAKE_CLAUDE_BG_ROW=json.dumps(row))
        self.ok("verify", str(task), env=env)
        entry = self.meta(task)["sessions"][-1]
        self.assertEqual((entry["id"], entry["kind"], entry["worktree"]), ("sess-v-new", "verify", "task-1"))

    # --- the vmt trials

    # --- #137: a resumed session that ended its turn reads idle/working

    def set_row(self, sid, **fields):
        rows = json.load(open(self.agents_file))
        for row in rows:
            if row["id"] == sid:
                row.update(fields)
        self.agents(*rows)

    def test_137_second_revision_resumes_idle_working_sessions(self):
        task, wt, head, _ = self.failed()
        self.one(self.events("revise", str(task)), "revised")
        self.second_pass(task, wt, text="fix 1\n")
        self.set_row("sess-copy", status="idle", state="working")
        self.ok("verify", str(task))
        for entry in self.meta(task)["sessions"]:
            if entry.get("sessionId"):
                self.transcript("task-1", entry["sessionId"])
        self.set_row("sess-copy-2", status="idle", state="working")
        self.add_result(task, "ISSUES", self.issues(("src/a.py:1: still wrong",)), kind="verify", by="verify-1-1")
        self.assertEqual(self.one(self.events("close", str(task)), "verdict")["next"], "revise: run.py revise 1")
        self.one(self.events("revise", str(task)), "revised")
        resume = [c for c in self.calls("--bg") if "--resume" in c][-1]
        self.assert_resumed(resume, "copy-" + self.W, "task-1-1-r2")
        self.second_pass(task, wt, text="fix 2\n")
        self.set_row("sess-copy-2", status="idle", state="working")
        self.ok("verify", str(task))
        resume = [c for c in self.calls("--bg") if "--resume" in c][-1]
        self.assert_resumed(resume, "copy-" + self.V, "verify-1-1-r2")

    def test_137_close_stashes_leftovers_of_an_idle_working_verifier(self):
        task, wt, head, _ = self.revised()
        self.second_pass(task, wt)
        self.ok("verify", str(task))
        self.set_row("sess-copy-2", status="idle", state="working")
        self.add_result(task, "ISSUES", self.issues(("src/a.py:2: still wrong",)), kind="verify", by="verify-1-1")
        self.touch(wt, "gen.txt")
        events = self.events("close", str(task))
        self.one(events, "verifier-leftovers")
        self.assertEqual(self.git("status", "--porcelain", cwd=wt), "")

    def test_137_revisions_off_an_idle_working_worker_keeps_its_slot(self):
        self.write_config('[verify]\nseat = "task"\nrevisions_per_attempt = 0\n')
        task = self.add_task()
        self.ok("launch", str(task))
        wt, head = self.pass_report(task)
        self.agents({"id": "sess-task-1-1", "name": "task-1-1", "cwd": wt, "status": "idle", "state": "working", "pid": 4242})
        self.assertEqual(self.one(self.events("record"), "slots")["detail"], "1/2 live")

    @staticmethod
    def old(minutes):
        return (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


class Issue130Test(Base):
    """agentic-team 0.25.0 (issue #130): ask before ISSUES or BLOCKED, flakes are follow-ups, and the dependency-check
    agent."""

    def report(self, status, **fields):
        path = os.path.join(self.dir, "report.md")
        text = {"Task": "1", "Status": status, "Summary": "the change works", "Ran": "make test: ok", "Evidence": "a -> make test: ok", "Files": "None",
                "Issues": "the test fails" if status != "PASS" else "None", "Deviations": "None", "Follow-ups": "None",
                "Checkpoint": CHECKPOINT, **fields}
        with open(path, "w") as fh:
            fh.write("".join(f"{k}: {v}\n" for k, v in text.items() if v is not None))
        return path

    def check(self, path, *flags):
        out = self.run_cmd("check-report", path, *flags)
        return out.returncode, out.stdout, out.stderr

    def test_130_check_report_refuses_issues_or_blocked_with_no_valid_asked_line(self):
        for status in ("ISSUES", "BLOCKED"):
            with self.subTest(status=status, case="missing"):
                code, out, err = self.check(self.report(status))
                self.assertEqual((code, out), (2, ""))
                self.assertIn(f"run.py: {status} needs an `Asked:` line; add the line `Asked: #12, #15`", err)
                self.assertIn("`Asked: none: <one-line reason>`", err)
                self.assertIn("ask first", err)
                self.assertEqual(len(err.splitlines()), 1, err)

    def test_130_check_report_names_a_malformed_asked_line_and_the_line_to_add(self):
        for status in ("ISSUES", "BLOCKED"):
            for asked in ("12", "None", "none:", "12, 15", "I asked about it", "#12; none: x"):
                with self.subTest(status=status, asked=asked):
                    code, out, err = self.check(self.report(status, Asked=asked))
                    self.assertEqual((code, out), (2, ""))
                    self.assertIn(f"run.py: {status}: `Asked: {asked}` is not `#12, #15` or `none: <reason>`; "
                                  "add the line `Asked: #12, #15`", err)
                    self.assertEqual(len(err.splitlines()), 1, err)
            with self.subTest(status=status, asked="listed"):
                path = self.report(status, Checkpoint=None)
                with open(path, "a") as fh:
                    fh.write(f"- Asked: #12\nCheckpoint: {CHECKPOINT}\n")
                code, _, err = self.check(path)
                self.assertEqual(code, 2)
                self.assertIn(f"run.py: {status} needs an `Asked:` line at the start of a line, not `- Asked: #12`; "
                              "add the line `Asked: #12, #15`", err)

    def test_130_check_report_accepts_ask_ids_and_a_reason_for_none(self):
        for status in ("ISSUES", "BLOCKED"):
            for asked in ("#123, #125", "#7", "#3 #4", "#12 (answered: widen)", "#12, #15: both answered",
                          "none: the brief allows no asks",
                          "None: HEAD is not the commit that CONTEXT names"):
                with self.subTest(status=status, asked=asked):
                    self.assertEqual(self.check(self.report(status, Asked=asked)), (0, "ok\n", ""))
            self.assertEqual(self.check(self.report(status, Asked="#123, see the notes"))[0], 2)

    def test_130_pass_and_verifier_reports_need_no_asked_line(self):
        self.assertEqual(self.check(self.report("PASS")), (0, "ok\n", ""))
        issues = self.report("ISSUES", Issues="blocking: a red test", Verdict="verify-failed")
        self.assertEqual(self.check(issues, "--verifier"), (0, "ok\n", ""))
        self.assertEqual(self.check(issues)[0], 2)  # the same report from a worker
        blocked = self.report("BLOCKED", Issues="None", Verdict="verify-blocked")
        self.assertEqual(self.check(blocked, "--verifier"), (0, "ok\n", ""))
        self.assertEqual(self.check(blocked)[0], 2)

    def test_130_the_worker_inbox_prints_a_scope_widened_after_launch(self):
        task = self.add_task()
        self.ok("launch", str(task))
        ctx = self.inbox_file(f"{task}-1.ctx.json")
        inbox = [sys.executable, os.path.join(os.path.dirname(HERE), "scripts", "mailbox.py"), "--ctx", ctx, "inbox"]
        before = subprocess.run(inbox, capture_output=True, text=True, env=self.env)
        self.assertNotIn("SCOPE changed", before.stdout, before.stderr)
        self.tg("edit", str(task), "--meta", 'scope="src/ and docs/api.md"')
        after = subprocess.run(inbox, capture_output=True, text=True, env=self.env)
        self.assertIn("SCOPE changed since your brief. The current SCOPE is:\nsrc/ and docs/api.md", after.stdout,
                      after.stderr)

    def test_130_the_worker_instructions_have_the_asked_field_and_the_flake_label(self):
        with open(os.path.join(os.path.dirname(HERE), "agents", "worker.md"), encoding="utf-8") as fh:
            text = fh.read()
        block = re.search(r"```text\n(.*?)```", text, re.S).group(1)
        self.assertRegex(block, r"(?m)^Issues: .*\nAsked: ")
        self.assertIn("`flake`", text)
        flat = re.sub(r"\s+", " ", text)
        self.assertIn("a pass on rerun is not a flake. Find the cause. If you cannot show that the failure also happens "
                      "on the base commit, report `ISSUES` with both runs, or ask", flat)
        self.assertIn("every VERIFY command passed (for a flake: its rerun passed)", flat)
        self.assertIn("a flake is a `flake:` follow-up, not a `blocking:` finding", flat)
        self.assertIn("write `Asked: none: <that rule>`", flat)
        with open(os.path.join(os.path.dirname(HERE), "templates", "roles", "rebase.md"), encoding="utf-8") as fh:
            self.assertIn("then ask the Manager with the conflicting hunks", fh.read())

    def test_130_the_dependency_check_agent_ships_read_only(self):
        base = os.path.dirname(HERE)
        with open(os.path.join(base, "agents", "dependency-check.md"), encoding="utf-8") as fh:
            front = fh.read().split("---\n")[1]
        fields = dict(line.split(": ", 1) for line in front.strip().splitlines())
        self.assertEqual(fields["name"], "dependency-check")
        self.assertIn(fields["model"], ("haiku", "sonnet"))
        self.assertEqual({t.strip() for t in fields["tools"].split(",")}, {"Read", "Grep", "Glob", "Bash"})
        with open(os.path.join(base, ".claude-plugin", "plugin.json"), encoding="utf-8") as fh:
            self.assertIn("./agents/dependency-check.md", json.load(fh)["agents"])
        with open(os.path.join(base, "playbooks", "run.md"), encoding="utf-8") as fh:
            self.assertIn("agentic-team:dependency-check", fh.read())

    def test_131_the_pr_manager_agent_ships_on_haiku(self):
        base = os.path.dirname(HERE)
        with open(os.path.join(base, "agents", "pr-manager.md"), encoding="utf-8") as fh:
            front = fh.read().split("---\n")[1]
        fields = dict(line.split(": ", 1) for line in front.strip().splitlines())
        self.assertEqual(fields["name"], "pr-manager")
        self.assertEqual(fields["model"], "haiku")
        with open(os.path.join(base, ".claude-plugin", "plugin.json"), encoding="utf-8") as fh:
            self.assertIn("./agents/pr-manager.md", json.load(fh)["agents"])

class AddTest(Base):
    """agentic-team 0.28.1: `run.py add` settles the dependencies of a new task when it creates the task."""

    def tasks(self):
        return {t["id"]: t for t in self.tg("ls", "--status", "open", "in_progress")}

    def deps(self, tid):
        return [d["id"] for d in self.tg("show", str(tid))["depends_on"]]

    def refused(self, *args):
        out = self.run_cmd(*args)
        self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
        return out.stderr

    def refused_add(self, *args):
        out = self.run_cmd("--json", "add", *args)
        self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
        return json.loads(out.stdout), out.stderr

    def added(self, *args):
        events = self.events("add", *args)
        return self.one(events, "added")["task"], events

    def test_refuses_a_task_with_no_dependencies_and_lists_the_candidates(self):
        near = self.add_task("Rework the parser module", scope="src/app/parser/core/; docs/")
        events, err = self.refused_add("Fix the parser", "--meta", "scope=src/app/parser/core/lexer.py; not docs/")
        self.assertEqual(len(self.tasks()), 1)
        self.assertIn("--independent", err)
        (candidate,) = events
        self.assertEqual((candidate["event"], candidate["task"]), ("candidate", near))
        self.assertIn("Rework the parser module [open]: SCOPE overlap: src/app/parser/core", candidate["detail"])
        self.assertNotIn("linked", candidate["detail"])
        text = self.run_cmd("add", "Fix the parser", "--meta", "scope=src/app/parser/core/lexer.py")
        self.assertEqual(text.returncode, 2)
        self.assertTrue(text.stdout.startswith(f"candidate #{near}: Rework the parser module"), text.stdout)

    def test_depends_and_blocks_create_the_edges(self):
        first, later = self.add_task("First", scope="a/"), self.add_task("Later", scope="b/")
        new, events = self.added("Middle", "--depends", str(first), "--blocks", str(later))
        self.assertEqual(self.deps(new), [first])
        self.assertEqual(self.deps(later), [new])
        self.assertEqual(self.one(events, "added")["detail"], f"Middle (depends on #{first}; blocks #{later})")
        again, _ = self.added("Two ids", "--depends", str(first), str(later))
        self.assertEqual(sorted(self.deps(again)), [first, later])

    def test_independent_records_the_reason_in_meta(self):
        new, _ = self.added("Standalone", "--independent", "touches no other task")
        self.assertEqual(self.meta(new)["independent"], "touches no other task")
        self.assertEqual(self.deps(new), [])
        self.assertIn("--independent takes the reason", self.refused("add", "x", "--independent", " "))
        self.assertIn("not both", self.refused("add", "x", "--independent", "r", "--depends", "1"))

    def test_candidates_by_scope_issue_and_title(self):
        by_scope = self.add_task("Unrelated words here", scope="pkg/core/api/v1/")
        by_dir_prefix = self.add_task("Another one entirely", scope="pkg/sub/deep.py; not x/")
        by_issue = self.add_task("Plain", notes="See gh issue view 42 and #7", scope="other/")
        by_title = self.add_task("Rework billing invoice export", scope="billing/")
        far = self.add_task("Nothing alike", scope="zzz/")
        new, events = self.added("Cache the billing invoice export", "--notes", "Closes #42", "--meta", "scope=pkg/core/api/v1/a.py pkg/sub/deep.py; not zzz/",
                                 "--independent", "checked")
        found = {e["task"]: e["detail"] for e in self.named(events, "candidate")}
        self.assertEqual(set(found), {by_scope, by_dir_prefix, by_issue, by_title})
        self.assertIn("SCOPE overlap: pkg/core/api/v1", found[by_scope])
        self.assertIn("SCOPE overlap: pkg/sub/deep.py", found[by_dir_prefix])
        self.assertIn("same #42 reference", found[by_issue])
        self.assertIn("title words: billing, export, invoice", found[by_title])
        self.assertNotIn(far, found)
        order = [e["task"] for e in self.named(events, "candidate")]
        self.assertEqual(order[-2:], [by_issue, by_title])
        self.assertTrue(set(order[:2]) == {by_scope, by_dir_prefix})

    def test_a_candidate_that_is_not_linked_is_shown_as_such(self):
        linked, missed = self.add_task("One", scope="src/"), self.add_task("Two", scope="src/a/")
        _, events = self.added("Three", "--meta", "scope=src/a/b.py", "--depends", str(linked))
        found = {e["task"]: e["detail"] for e in self.named(events, "candidate")}
        self.assertTrue(found[linked].endswith("; linked"), found)
        self.assertTrue(found[missed].endswith("; not linked"), found)

    def test_a_decision_needs_blocks_and_no_independent_or_candidates(self):
        waiting = self.add_task("Waits", scope="src/")
        err = self.refused("add", "Which way?", "--type", "decision", "--meta", "decider=operator")
        self.assertIn("a decision needs --blocks", err)
        self.assertIn("a decision needs --blocks", self.refused("add", "Which way?", "--type", "decision", "--independent", "x"))
        new, events = self.added("Which way?", "--type", "decision", "--meta", "decider=operator", *OPERATOR_DECISION,
                                 "--default", "A", "--due", "2026-12-01", "--blocks", str(waiting), "--meta", "scope=src/x.py")
        self.assertEqual(self.named(events, "candidate"), [])
        self.assertEqual(self.tg("show", str(new))["type"], "decision")
        self.assertEqual(self.deps(waiting), [new])

    def retro_playbook(self):
        with open(os.path.join(os.path.dirname(HERE), "playbooks", "retro.md"), encoding="utf-8") as fh:
            return fh.read()

    def test_the_retro_playbook_card_commands_are_accepted(self):
        text = " ".join(self.retro_playbook().split("4. **Cards, one batch.**", 1)[1].split("6. **Prune")[0].split())
        commands = re.findall(r'`"\$\{CLAUDE_PLUGIN_ROOT\}/scripts/run" (add|drop) ([^`]+)`', text)
        self.assertEqual([c for c, _ in commands], ["add", "add", "drop"])
        context = os.path.join(self.dir, "context.md")
        with open(context, "w") as fh:
            fh.write("why")

        def argv(text, task=None):
            for old, new in (("<now + 3 days>", "2099-12-09"), ("<file>", context), ("<the task id>", str(task)), ("<id>", str(task))):
                text = text.replace(old, new)
            return shlex.split(re.sub(r"<[^>]*>", "x", text))
        task, _ = self.added(*argv(commands[0][1]))
        card, _ = self.added(*argv(commands[1][1], task))
        self.assertEqual(self.tg("show", str(card))["type"], "decision")
        self.assertEqual(self.deps(task), [card])
        self.ok("decide", str(card), "--choice", "C")
        self.ok("drop", *argv(commands[2][1], task))
        self.assertEqual(self.tg("show", str(task))["status"], "dropped")

    def test_the_retro_playbook_reads_the_rows_of_the_period(self):
        task = self.add_task("Mistaken")
        for kind, status, by, body in (("verify", "ISSUES", "verify-1-1", "blocking[test]: one"), ("task", "ISSUES", "task-1-1", "two"),
                                       ("task", "PASS", "task-1-1", "not a mistake"), ("steer", "SENT", "operator", "Steer: three"),
                                       ("steer", "SENT", "manager", "not the operator")):
            self.add_result(task, status, body, kind=kind, by=by)
        block = self.retro_playbook().split("```")[1]
        script = textwrap.dedent(block.strip("\n")).split("python3 -c '", 1)[1].rsplit("'", 1)[0]
        rows = json.dumps(self.tg("result", "ls"))
        for since, wanted in (("2000-01-01", ["blocking[test]: one", "two", "Steer: three"]), ("2999-01-01", [])):
            out = subprocess.run([sys.executable, "-c", script, since], input=rows, capture_output=True, text=True, check=True).stdout
            self.assertEqual([line for line in out.splitlines() if not line.startswith("== row")], wanted)

    def test_notes_meta_priority_and_the_other_options_reach_tg(self):
        parent = self.add_task("Parent", scope="p/")
        new, _ = self.added("Full", "--notes", "Why.\n- [ ] ok", "--meta", "scope=q/", 'verify=make "test"', "estimate=2",
                            "--priority", "P1", "--parent", str(parent), "--due", "2027-01-15", "--independent", "alone")
        task = self.tg("show", str(new))
        self.assertEqual(task["notes"], "Why.\n- [ ] ok")
        self.assertEqual((task["meta"]["scope"], task["meta"]["verify"], task["meta"]["estimate"]), ("q/", 'make "test"', 2))
        self.assertEqual((task["priority"], task["parent"], task["due"]), ("P1", parent, "2027-01-15"))
        self.assertEqual(task["meta"]["independent"], "alone")

    def candidates(self, *args):
        events = self.events("add", *args, "--independent", "alone")
        return {e["task"]: e["detail"] for e in self.named(events, "candidate")}, [e["task"] for e in self.named(events, "candidate")]

    def test_a_failed_tg_add_exits_1_and_leaves_no_task(self):
        first = self.add_task("First", scope="a/")
        for args in (("--depends", "999"), ("--blocks", "999"), ("--depends", str(first), "--blocks", str(first))):
            with self.subTest(args=args):
                out = self.run_cmd("add", "Broken", *args)
                self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertEqual([t["title"] for t in self.tg("ls")], ["First"])

    def test_start_reaches_tg(self):
        new, _ = self.added("Later", "--start", "2027-03-01", "--independent", "alone")
        self.assertEqual(self.tg("show", str(new))["start"], "2027-03-01")

    def test_an_external_and_a_milestone_are_created_with_their_options(self):
        ext, _ = self.added("Vendor API", "--type", "external", "--promised", "2027-02-01", "--due", "2027-03-01", "--independent", "outside")
        self.assertEqual(self.tg("show", str(ext))["type"], "external")
        self.assertEqual(self.meta(ext)["promised"], "2027-02-01")
        mile, _ = self.added("Launch", "--type", "milestone", "--due", "2027-04-01", "--depends", str(ext))
        self.assertEqual(self.tg("show", str(mile))["type"], "milestone")

    def test_an_open_external_decision_or_milestone_is_a_candidate_by_shared_reference_only(self):
        external = self.tg("add", "Vendor reply", "--type", "external", "--promised", "2027-02-01", "--notes", "Waits on #20",
                           "--meta", "scope=src/x.py")["id"]
        decision = self.tg("add", "Which way?", "--type", "decision", "--notes", "About #20")["id"]
        milestone = self.tg("add", "Launch", "--type", "milestone", "--due", "2027-04-01", "--notes", "Needs #20")["id"]
        unrelated = self.tg("add", "Other vendor", "--type", "external", "--promised", "2027-02-01", "--notes", "#21 only")["id"]
        found, order = self.candidates("Use vendor feed", "--notes", "Follow-up of #20", "--meta", "scope=src/x.py")
        self.assertEqual(set(order), {external, decision, milestone})
        self.assertIn("[external, open]: same #20 reference", found[external])
        self.assertIn("[decision, open]", found[decision])
        self.assertIn("[milestone, open]", found[milestone])
        self.assertNotIn("SCOPE", found[external])
        self.assertNotIn(unrelated, found)

    def test_chinese_titles_match_on_three_shared_character_pairs(self):
        near = self.add_task("修复账单导出的缓存失效问题", scope="x/")
        some = self.add_task("修复账单页面样式", scope="y/")
        common = self.add_task("任务修复支持改为", scope="z/")
        found, _ = self.candidates("缓存账单导出的结果", "--meta", "scope=w/")
        self.assertIn(near, found)
        self.assertIn("title words: ", found[near])
        self.assertNotIn(some, found)
        self.assertNotIn(common, found)

    def test_a_candidate_reachable_through_the_given_ids_is_linked_via_them(self):
        base = self.add_task("Base", scope="src/core/a/b/")
        middle = self.add_task("Middle", scope="src/core/a/b/", depends=[base])
        after = self.add_task("After", scope="src/core/a/b/")
        self.tg("dep", "add", str(after), str(middle))
        stray = self.add_task("Stray", scope="src/core/a/b/")
        _, events = self.added("New", "--meta", "scope=src/core/a/b/x.py", "--depends", str(middle), "--blocks", str(after))
        found = {e["task"]: e["detail"] for e in self.named(events, "candidate")}
        self.assertTrue(found[middle].endswith("; linked"), found)
        self.assertTrue(found[after].endswith("; linked"), found)
        self.assertTrue(found[base].endswith(f"; linked (via #{middle})"), found)
        self.assertTrue(found[stray].endswith("; not linked"), found)
        _, events = self.added("Newer", "--meta", "scope=src/core/a/b/x.py", "--depends", str(after))
        found = {e["task"]: e["detail"] for e in self.named(events, "candidate")}
        self.assertTrue(found[base].endswith(f"; linked (via #{after})"), found)
        self.assertTrue(found[middle].endswith(f"; linked (via #{after})"), found)

    def test_a_decision_with_blocks_and_independent_is_refused(self):
        waiting = self.add_task("Waits", scope="src/")
        self.assertIn("not both", self.refused("add", "Q?", "--type", "decision", "--blocks", str(waiting), "--independent", "x"))
        self.assertEqual(len(self.tasks()), 1)

    def test_a_decision_hint_names_run_add_with_blocks(self):
        import run as runner
        task = {"id": 7, "blocks": []}
        self.assertEqual(runner.decision_text("Q", task),
                         f'run.py add "Q" --type decision --meta decider=operator {CARD} --blocks 7')
        self.assertTrue(runner.decision_text("Q", {"id": 7, "blocks": [{"id": 8, "derived_status": "open"}]}).endswith("--blocks 8"))


class RetroTest(Base):
    """agentic-team 0.28.0: what a retro needs, recorded: plugin and usage per session, the cause of an attempt, the
    dependency check, the triage of a follow-up, the category of a blocking line, UTC times."""

    def body_file(self, text, name="body.md"):
        path = os.path.join(self.dir, name)
        with open(path, "w") as fh:
            fh.write(text)
        return path

    def test_the_cause_of_an_attempt_comes_from_the_state_before_it(self):
        import run as runner
        def row(status, kind="task", author="worker", body=""):
            return {"id": 1, "kind": kind, "status": status, "attempt": 1, "author": author, "body": body}
        failed = "Status: ISSUES\nVerdict: verify-failed\nIssues: blocking: x\n"
        cases = [
            ("first", {}, [], 0),
            ("retry-issues", {}, [row("ISSUES")], 1),
            ("retry-issues", {}, [row("BLOCKED")], 1),
            ("retry-stopped", {}, [row("STOPPED", author="manager")], 1),
            ("retry-died", {}, [row("DIED", author="manager")], 1),
            ("retry-died", {"abandoned": "died"}, [row("DIED", author="manager")], 1),
            ("review-fix", {}, [row("PASS"), row("ISSUES", "verify", "verify-1-1", failed)], 1),
            ("ci-fix", {}, [row("PASS"), row("ISSUES", "verify", "ci", failed)], 1),
            (None, {}, [row("PASS")], 1),
            (None, {}, [row("BLOCKED", author="manager")], 1),
            (None, {"abandoned": "stuck"}, [row("DIED", author="manager")], 1),
            (None, {}, [], 1),
        ]
        for want, meta, rows, current in cases:
            with self.subTest(want=want, meta=meta, rows=[r["status"] for r in rows]):
                self.assertEqual(launch_rules.launch_cause({"meta": meta}, rows, current), want)

    def test_a_relaunch_after_a_passing_revision_records_no_review_fix(self):
        import run as runner
        def row(i, kind, status, author, body=""):
            return {"id": i, "kind": kind, "status": status, "attempt": 1, "author": author, "body": body}
        rows = [row(1, "task", "PASS", "w"),
                row(2, "verify", "ISSUES", "verify-1-1", "Status: ISSUES\nVerdict: verify-failed\nIssues: blocking: x\n"),
                row(3, "revise", "OPEN", "manager"), row(4, "task", "PASS", "w"),
                row(5, "verify", "PASS", "verify-1-1", "Status: PASS\nVerdict: test-verified\n")]
        self.assertIsNone(launch_rules.launch_cause({"meta": {}}, rows, 1))
        self.assertEqual(launch_rules.launch_cause({"meta": {}}, rows[:3] + [row(4, "task", "PASS", "w")], 1), "review-fix")

    @staticmethod
    def lines(*messages):
        """A transcript: one assistant record per (message id, output tokens, cache-read tokens)."""
        return "".join(json.dumps({"type": "assistant", "message": {"id": mid, "usage": {
            "output_tokens": out, "input_tokens": 1, "cache_read_input_tokens": read,
            "cache_creation_input_tokens": 2}}}) + "\n" for mid, out, read in messages)

    def test_the_records_of_one_message_id_count_once_with_their_largest_usage(self):
        import run as runner
        path = os.path.join(self.dir, "streamed.jsonl")
        with open(path, "w") as fh:  # a streamed message: one record per content block, the first with a partial count
            fh.write(self.lines(("m1", 1, 5), ("m1", 9, 5), ("m1", 9, 5), ("m2", 4, 6)) + "not json\n[1]\n")
        self.assertEqual(runner.transcript_usage(path), (13, 2, 11, 4))

    def test_a_resumed_session_counts_only_the_messages_its_parent_does_not_hold(self):
        import run as runner
        parent, child = os.path.join(self.dir, "parent.jsonl"), os.path.join(self.dir, "child.jsonl")
        with open(parent, "w") as fh:
            fh.write(self.lines(("m1", 10, 100), ("m2", 20, 200)))
        with open(child, "w") as fh:  # the child repeats the parent's history, then adds its own
            fh.write(self.lines(("m1", 10, 100), ("m2", 20, 200), ("m3", 5, 50)))
        held = set(runner.message_usage(parent))
        self.assertEqual(runner.transcript_usage(child, held), (5, 1, 50, 2))
        self.assertEqual(runner.transcript_usage(child), (35, 3, 350, 6))

    def chain(self, parent_transcript=True, parent_entry=True, verifier=None):
        """A task whose revision resumed its worker: the parent's transcript holds m1, the child's holds m1 and m3."""
        task = self.running_task()
        wt, head = self.pass_report(task)
        parent = {**self.entry(task), "sessionId": "parent-full"}
        child = {"id": "sess-copy", "kind": "task", "attempt": 1, "name": "task-1-1", "worktree": "task-1",
                 "model": "sonnet", "sessionId": "child-full", "resumed_from": parent["id"], "revision": 1}
        self.record_sessions(task, *([parent] if parent_entry else []), child, *([verifier] if verifier else []))
        self.agents(self.finished("task-1", sessionId="parent-full"),
                    self.finished("task-1", id="sess-copy", name="task-1-1", sessionId="child-full"))
        folder = os.path.join(self.home, ".claude", "projects", re.sub(r"[^A-Za-z0-9]", "-", wt))
        os.makedirs(folder)
        for name, body in (("parent-full", self.lines(("m1", 10, 100))),
                           ("child-full", self.lines(("m1", 10, 100), ("m3", 5, 50)))):
            if name != "parent-full" or parent_transcript:
                with open(os.path.join(folder, name + ".jsonl"), "w") as fh:
                    fh.write(body)
        return task, folder

    def test_record_waits_for_a_lost_ancestor_then_writes_the_usage_as_partial(self):
        for lost in ("transcript", "entry"):
            with self.subTest(lost=lost):
                self.tearDown()
                self.setUp()
                task, _ = self.chain(parent_transcript=lost != "transcript", parent_entry=lost != "entry")
                usage = lambda: self.meta(task)["sessions"][-1]  # noqa: E731
                for tries in (1, 2):
                    self.ok("record")
                    self.assertNotIn("usage", usage())  # the parent's messages are unknown: not written yet
                    self.assertEqual(usage()["usage_tries"], tries)
                self.ok("record")
                self.assertEqual(usage()["usage"], {"out": 15, "in": 2, "cache_read": 150, "cache_write": 4, "partial": True})

    def test_status_last_skips_check_and_triage_rows(self):
        task = self.running_task()
        self.ok("depcheck", str(task), "--verdict", "ok", "--body-file", self.body_file("ok\n"))
        self.assertNotIn("check OK", self.status_sections()["In flight"])

    def test_depcheck_files_a_check_row_for_the_next_attempt(self):
        task = self.add_task()
        events = self.events("depcheck", str(task), "--verdict", "missing", "--body-file",
                             self.body_file("missing: src/a.py is in request #12\n"))
        (row,) = [r for r in self.results(task) if r["kind"] == "check"]
        self.assertEqual((row["status"], row["author"], row["attempt"]), ("MISSING", "manager", 1))
        self.assertEqual(row["body"], "Check: dependency\nVerdict: missing\n\nmissing: src/a.py is in request #12\n")
        self.assertIn("missing (result #", self.one(events, "depchecked")["detail"])
        self.ok("depcheck", str(task), "--verdict", "ok", "--body-file", self.body_file("ok\n", "b.md"))
        self.ok("depcheck", str(task), "--verdict", "not-checked", "--body-file", self.body_file("not checked: x\n", "c.md"))
        self.assertEqual([r["status"] for r in self.results(task) if r["kind"] == "check"], ["MISSING", "OK", "NOT-CHECKED"])
        self.assertEqual(self.status_of(task), "open")
        self.assertIn("invalid choice", self.run_cmd("depcheck", str(task), "--verdict", "fine", "--body-file", self.body_file("x")).stderr)
        self.assertIn("is empty", self.refused("depcheck", str(task), "--verdict", "ok", "--body-file", self.body_file("", "e.md")))
        self.ok("launch", str(task))  # a check row changes no state: the launch goes on
        self.ok("depcheck", str(task), "--verdict", "ok", "--body-file", self.body_file("ok\n", "d.md"))
        self.assertEqual(self.results(task)[-1]["attempt"], 2)

    def refused(self, *args):
        out = self.run_cmd(*args)
        self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
        return out.stderr

    def follow_up_task(self):
        task = self.add_task()
        row = self.add_result(task, "PASS", "Task: 1\nStatus: PASS\nFollow-ups: caller: src/b.py: calls the old name\n"
                              "- doc: README.md: names the old flag\nCheckpoint: x\n")
        return task, row["id"]

    def test_triage_files_a_row_that_names_the_result_and_the_line(self):
        task, row = self.follow_up_task()
        later = self.add_task("Follow-up work")
        events = self.events("triage", str(task), "--row", f"{row}#2", "--to", "task", str(later))
        (filed,) = [r for r in self.results(task) if r["kind"] == "triage"]
        self.assertEqual((filed["status"], filed["author"], filed["attempt"]), ("TASK", "manager", 1))
        self.assertEqual(filed["body"], f"Row: {row}#2\nLine: - doc: README.md: names the old flag\nTo: task {later}\n")
        self.assertIn(f"result #{row} line 2 -> task {later}", self.one(events, "triaged")["detail"])
        self.ok("triage", str(task), "--row", f"{row}#1", "--to", "issue", "57")
        self.ok("triage", str(task), "--row", f"{row}#1", "--to", "dismissed", "--why", "the caller is gone")
        rows = [r for r in self.results(task) if r["kind"] == "triage"]
        self.assertEqual([r["status"] for r in rows], ["TASK", "ISSUE", "DISMISSED"])
        self.assertTrue(rows[2]["body"].endswith("To: dismissed\nWhy: the caller is gone\n"))

    def test_triage_refuses_what_it_cannot_join(self):
        task, row = self.follow_up_task()
        for args, word in ((("--row", "x", "--to", "dismissed", "--why", "y"), "<result id>#<line>"),
                           ((f"--row", f"{row}#3", "--to", "issue", "5"), "has 2 Follow-ups lines"),
                           (("--row", "99999#1", "--to", "issue", "5"), "has no result #99999"),
                           (("--row", f"{row}#1", "--to", "dismissed"), "needs --why"),
                           (("--row", f"{row}#1", "--to", "issue"), "--to takes"),
                           (("--row", f"{row}#1", "--to", "issue", "abc"), "takes a number")):
            with self.subTest(args=args):
                self.assertIn(word, self.refused("triage", str(task), *args))
        out = self.run_cmd("triage", str(task), "--row", f"{row}#1", "--to", "task", "99999")
        self.assertEqual(out.returncode, 1)
        self.assertIn("99999", out.stderr)
        self.assertEqual([r for r in self.results(task) if r["kind"] == "triage"], [])

    def test_a_blocking_line_may_carry_a_category(self):
        import run as runner
        import mailbox as mbx
        lines = ("blocking: plain", "blocking[stale-ref]: NOTES.md:12 moved", "- blocking[claim]: the route has two callers",
                 "blocking[test]: x", "blocking[scope]: x", "blocking[shots]: x", "blocking[behaviour]: x")
        issues = "\n" + "\n".join(lines)
        path = os.path.join(self.dir, "report.md")
        with open(path, "w") as fh:
            fh.write(f"Task: 1\nStatus: ISSUES\nVerdict: verify-failed\nSummary: s\nIssues:{issues}\nFollow-ups: None\nCheckpoint: {CHECKPOINT}\n")
        self.assertEqual(self.run_cmd("check-report", path, "--verifier").returncode, 0)
        row = {"id": 5, "author": "verify-1-1", "status": "ISSUES", "attempt": 1, "kind": "verify",
               "body": f"Status: ISSUES\nVerdict: verify-failed\nIssues:{issues}\n"}
        found = runner.revise_findings({"meta": {"attempt": 1}}, [{"id": 4, "kind": "task", "status": "PASS", "attempt": 1}, row])[1]
        self.assertEqual(found, [line.lstrip("- ") for line in lines])
        steer = verify_rules.finding_steer(row, found, 1)
        self.assertEqual(mbx.finding_ids(steer), ["F1", "F2", "F3", "F4", "F5", "F6", "F7"])
        self.assertIn("F2: blocking[stale-ref]: NOTES.md:12 moved\n", steer)
        with open(path, "w") as fh:
            fh.write(f"Task: 1\nStatus: ISSUES\nVerdict: verify-failed\nIssues:\nblocking[nope]: x\nFollow-ups: None\nCheckpoint: {CHECKPOINT}\n")
        out = self.run_cmd("check-report", path, "--verifier")
        self.assertEqual(out.returncode, 2)
        self.assertIn("`blocking[<category>]:`, the category one of stale-ref, claim, test, scope, shots, behaviour", out.stderr)

class PremiseTest(Base):
    """Attack the premise: `record` prints a premise-hint after two failures of one task on a blocking category, or two ISSUES
    reports; `launch` and `revise` refuse until the premise is written down; the worker sees it first."""

    def issues(self, task, attempt, extra=""):
        return self.add_result(task, "ISSUES", f"Task: {task}\nStatus: ISSUES\nAsked: none: no ask applied\nIssues: it fails\n{extra}"
                               f"Checkpoint: {CHECKPOINT}\n", attempt=attempt, by=f"task-{task}-{attempt}")["id"]

    def two_issues(self):
        """A task whose attempts 1 and 2 reported ISSUES. Returns (task, id of the newest ISSUES row)."""
        task = self.add_task()
        self.ok("launch", str(task))
        self.wt_commit(self.wt_path("task-1"))
        self.agents(self.finished("task-1"))
        self.issues(task, 1)
        self.ok("launch", str(task))
        self.agents(self.finished("task-1", 2))
        return task, self.issues(task, 2)

    def hints(self):
        return self.named(self.events("record"), "premise-hint")

    def test_a_dry_run_is_not_refused_and_says_what_a_real_launch_would_do(self):
        task, newest = self.two_issues()
        out = self.run_cmd("launch", str(task), "--dry-run")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("# Task 1", out.stdout)
        self.assertIn('dry run: a real launch is refused. #1 has an open premise-hint (ISSUES reported twice', out.stdout)
        self.assertNotIn("premise", self.meta(task))
        self.assertEqual(len(self.calls("--bg")), 2)

    def test_launch_refuses_while_the_hint_is_open_and_takes_either_flag(self):
        task, newest = self.two_issues()
        out = self.run_cmd("launch", str(task))
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn("open premise-hint (ISSUES reported twice", out.stderr)
        self.assertIn(f'`run.py launch {task} --premise "<sentence>"`', out.stderr)
        self.assertIn(f'`run.py launch {task} --no-premise "<why>"`', out.stderr)
        self.assertEqual(len(self.calls("--bg")), 2)  # nothing started
        for flags in (("--premise", ""), ("--premise", "a", "--no-premise", "b")):
            self.assertEqual(self.run_cmd("launch", str(task), *flags).returncode, 2)
        self.ok("launch", str(task), "--premise", "the  parser\nis the cause")
        meta = self.meta(task)
        self.assertEqual((meta["premise"], meta["premise_for"], meta["attempt"]), ("the parser is the cause", newest, 3))
        self.assertEqual(self.hints(), [])

    def refused(self, *args):
        out = self.run_cmd(*args)
        self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
        return out.stderr

    def test_the_finding_steer_and_its_ack_carry_p0(self):
        import mailbox as mbx
        import run as runner
        row = {"id": 7}
        plain = verify_rules.finding_steer(row, ["blocking: a", "blocking: b"], 1)
        self.assertNotIn("P0", plain)
        steer = verify_rules.finding_steer(row, ["blocking: a", "blocking: b"], 1, "the cache is stale")
        self.assertIn("Steer: 2 blocking findings and the premise P0, to test first of verify #7;", steer)
        self.assertIn("Kind: finding\nRevision: 1 (verify #7)\nP0: premise: the cache is stale\nF1: blocking: a\nF2: blocking: b\n", steer)
        self.assertEqual(mbx.finding_ids(steer), ["P0", "F1", "F2"])
        message = {"id": 9, "kind": "steer", "body": steer}
        body = mbx.finding_ack_body(message, ["P0: tested it on the base", "F1: fix a", "F2: fix b"])
        self.assertIn("Action: one line per finding: P0, F1, F2\nP0: tested it on the base\nF1: fix a\nF2: fix b\n", body)
        with self.assertRaises(mbx.Fail) as caught:
            mbx.finding_ack_body(message, ["F1: fix a", "F2: fix b"])
        self.assertIn("missing P0", str(caught.exception))
        self.assertIn('--action "P0: <how you will test the premise>"', str(caught.exception))
        self.assertNotIn('P0: <what you will change>', str(caught.exception))
        self.assertEqual(mailrows.ack_action("Re: #9\nAction: one line per finding: P0, F1\nP0: tested on the base\nF1: fix a\n"),
                         "one line per finding: P0, F1; P0: tested on the base; F1: fix a")
        self.assertEqual(mbx.missing_findings(message, {"body": "Re: #9\nF1: a\nF2: b\n"}), ["P0"])

    def test_the_compaction_hook_pins_the_premise_line_too(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("compact_hook", os.path.join(os.path.dirname(RUN), "hooks", "compact.py"))
        source = open(spec.origin).read()
        self.assertIn("(?:P0|F[1-9][0-9]*)", source)


class AdvisorTest(Base):
    """The advisor (docs/design/advisor.md): `off` changes nothing; `builtin` adds `--advisor <model>` to the sessions and an ADVISOR
    line to the briefs of point 1 and 3; `agent` has `advisor-brief` print the index brief and `advise` record the verdict."""

    ANSWER = "Verdict: change: test the cache first\nDeciding fact: src/a.py:1 reads the cache\nEvidence: tg result ls 1; git diff\n"

    def mode(self, mode, model=None):
        self.write_config(f'[advisor]\nmode = "{mode}"\n' + (f'model = "{model}"\n' if model else ""))

    def file(self, text, name="answer.md"):
        path = os.path.join(self.dir, name)
        with open(path, "w") as fh:
            fh.write(text)
        return path

    def premise_task(self):
        """A task whose attempts 1 and 2 reported ISSUES: the next launch is the fix round after a premise-hint."""
        task = self.add_task()
        folder = f"task-{task}"
        issues = (f"Task: {task}\nStatus: ISSUES\nAsked: none: x\nIssues: it fails\nCheckpoint: {CHECKPOINT}\n")
        self.ok("launch", str(task))
        self.wt_commit(self.wt_path(folder))
        self.agents(self.finished(folder))
        self.add_result(task, "ISSUES", issues)
        self.ok("launch", str(task))
        self.agents(self.finished(folder, 2))
        self.add_result(task, "ISSUES", issues, attempt=2)
        return task

    # --- config

    def test_the_defaults_are_off_and_opus_and_a_model_is_passed_through(self):
        for kind, want in (("mode", "off"), ("model", "opus")):
            out = subprocess.run([sys.executable, os.path.join(os.path.dirname(RUN), "config.py"), "--root", self.root, "get", f"advisor.{kind}"], capture_output=True, text=True)
            self.assertEqual(out.stdout.strip(), want)
        self.mode("agent", "fable")
        out = subprocess.run([sys.executable, os.path.join(os.path.dirname(RUN), "config.py"), "--root", self.root, "get", "advisor.model"], capture_output=True, text=True)
        self.assertEqual(out.stdout.strip(), "fable")

    # --- off

    def test_off_adds_no_flag_and_no_line_and_the_commands_refuse_with_the_fix(self):
        task = self.premise_task()
        self.assertTrue(all("--advisor" not in c for c in self.calls("--bg")))
        self.assertNotIn("ADVISOR", self.brief(task, "--premise", "p"))
        for args in (("advisor-brief", str(task), "--point", "1"), ("advise", str(task), "--point", "1", "--file", self.file(self.ANSWER))):
            out = self.run_cmd(*args)
            self.assertEqual(out.returncode, 2, out.stderr)
            self.assertIn('mode = "agent", and it is "off": set `mode = "agent"` under [advisor]', out.stderr)
        self.assertEqual([r for r in self.results(task) if r["kind"] == "check"], [])

    # --- builtin

    def test_builtin_starts_the_worker_and_the_verifier_with_the_advisor_flag(self):
        self.mode("builtin", "fable")
        task = self.add_task()
        self.ok("launch", str(task))
        worker = self.calls("--bg")[-1]
        self.assertEqual(worker[worker.index("--advisor") + 1], "fable")
        self.pass_report(task)
        self.agents(self.finished("task-1"))
        self.ok("verify", str(task))
        verifier = self.calls("--bg")[-1]
        self.assertIn("verify", " ".join(verifier))
        self.assertEqual(verifier[verifier.index("--advisor") + 1], "fable")

    def test_builtin_puts_the_advisor_line_in_the_premise_round_and_a_high_risk_brief_only(self):
        self.mode("builtin")
        plain = self.add_task()
        self.assertNotIn("ADVISOR", self.brief(plain))
        high = self.add_task("Risky", risk="high")
        text = self.brief(high)
        self.assertIn("- ADVISOR: Consult the advisor (the advisor tool) on the plan, the rehearsal and the rollback before the "
                      "irreversible step; report `advisor: <verdict in one line>` under `Ran:`.", text)
        task = self.premise_task()
        text = self.brief(task, "--premise", "the cache is stale")
        self.assertIn("- ADVISOR: Consult the advisor (the advisor tool) before your first change; report `advisor: <verdict in one line>` "
                      "under `Ran:`.", text)
        self.assertIn("PREMISE: Test this premise", text)

    # --- agent

    def agent_task(self):
        """A task with two attempts, a verifier report, a cited design doc, and transcripts."""
        self.mode("agent")
        base = self.git("rev-parse", "HEAD")
        task = self.add_task(notes="Why: follow docs/design/cache.md.\n- [ ] done", base=json.dumps(base), start=True, attempt=2)
        wt = self.task_wt(task)
        head1 = self.wt_commit(wt, "a.txt")
        head2 = self.wt_commit(wt, "b.txt")
        verifier = {**self.entry(task, 1, "verify"), "sessionId": "ver-full"}
        self.record_sessions(task, self.entry(task, 1), verifier, self.entry(task, 2))
        for attempt, head in ((1, head1), (2, head2)):
            self.add_result(task, "PASS", f"Task: {task}\nStatus: PASS\nHead: {head}\nCheckpoint: {CHECKPOINT}\n", attempt=attempt)
        self.add_result(task, "ISSUES", "Task: 1\nStatus: ISSUES\nVerdict: verify-failed\nIssues: blocking[test]: src/a.py:1: cache is stale\n"
                        f"Checkpoint: {CHECKPOINT}\n", kind="verify", attempt=1, by="verify-1-1")
        self.add_result(task, "ISSUES", "Task: 1\nStatus: ISSUES\nVerdict: verify-failed\nIssues: blocking[test]: src/b.py:2: still stale\n"
                        f"Checkpoint: {CHECKPOINT}\n", kind="verify", attempt=2, by="verify-1-2")
        self.orders("- STOP is not set\n")
        paths = {}
        for sid, where in (("sess-task-1-1", self.wt_path("task-1")), ("sess-task-1-2", self.wt_path("task-1")),
                           ("ver-full", self.wt_path("verify-1-1"))):
            folder = os.path.join(self.home, ".claude", "projects", re.sub(r"[^A-Za-z0-9]", "-", where))
            os.makedirs(folder, exist_ok=True)
            paths[sid] = os.path.join(folder, sid + ".jsonl")
            open(paths[sid], "w").close()
        self.agents(self.finished("task-1", 1), self.finished("task-1", 2), self.finished("verify-1-1", sessionId="ver-full"))
        return task, base, (head1, head2), paths

    def test_the_brief_lists_every_source_of_the_record(self):
        task, base, heads, paths = self.agent_task()
        text = self.ok("advisor-brief", str(task), "--point", "1", "--leaning", "revise it").stdout
        self.assertIn(f"Base commit: {base}", text)
        for number, head in enumerate(heads, 1):
            self.assertIn(f"Attempt {number} head: {head}; change: `git diff {base} {head}`", text)
        for path in paths.values():
            self.assertIn(f"`{path}`", text)
        self.assertIn("tail -n 200", text)
        self.assertIn("`docs/design/cache.md`", text)
        self.assertIn(os.path.join(self.root, ".agentic-team", "standing-orders.md"), text)
        self.assertIn(f"show {task}`", text)
        self.assertIn(f"result ls {task}`", text)
        evidence = self.section(text, "EVIDENCE")
        self.assertIn("blocking[test]: src/a.py:1: cache is stale", evidence)
        self.assertIn("blocking[test]: src/b.py:2: still stale", evidence)
        self.assertEqual(text.index("## QUESTION") < text.index("## RECORD") < text.index("## EVIDENCE") < text.index("CALLER'S LEANING"), True)
        self.assertTrue(text.rstrip().endswith("revise it"))

    def test_the_leaning_is_absent_at_the_points_where_the_choice_is_contested(self):
        task, *_ = self.agent_task()
        for point in (2, 4):
            self.assertNotIn("LEANING", self.ok("advisor-brief", str(task), "--point", str(point), "--leaning", "x").stdout)
        for point in (1, 3):
            self.assertIn("LEANING", self.ok("advisor-brief", str(task), "--point", str(point), "--leaning", "x").stdout)
        self.assertNotIn("LEANING", self.ok("advisor-brief", str(task), "--point", "1").stdout)

    def test_the_question_comes_from_the_file_else_from_the_point(self):
        task, *_ = self.agent_task()
        asked = self.ok("advisor-brief", str(task), "--point", "3", "--question-file", self.file("Drop the table?\n- a: yes\n- b: no\n")).stdout
        self.assertEqual(self.section(asked, "QUESTION"), "Drop the table?\n- a: yes\n- b: no")
        self.assertIn("one-way door", self.section(self.ok("advisor-brief", str(task), "--point", "3").stdout, "QUESTION"))
        self.assertIn("retro proposals sound", self.section(self.ok("advisor-brief", str(task), "--point", "4").stdout, "QUESTION"))
        self.assertEqual(self.run_cmd("advisor-brief", str(task), "--point", "5").returncode, 2)

    def test_advise_records_a_row_of_author_advisor_and_refuses_a_missing_field(self):
        task, *_ = self.agent_task()
        events = self.events("advise", str(task), "--point", "1", "--file", self.file(self.ANSWER))
        self.assertIn("point 1: change: test the cache first (result #", self.one(events, "advised")["detail"])
        (row,) = [r for r in self.results(task) if r["kind"] == "check"]
        self.assertEqual((row["author"], row["status"]), ("advisor", "CHANGE"))
        self.assertTrue(row["body"].startswith("Check: advisor\nPoint: 1\n\nVerdict: change: test the cache first\n"))
        self.ok("advise", str(task), "--point", "2", "--file", self.file("Verdict: proceed\nDeciding fact: a\nEvidence: b\n", "p.md"))
        self.ok("advise", str(task), "--point", "3", "--file", self.file("Verdict: stop: it is irreversible\nDeciding fact: a\nEvidence: b\n", "s.md"))
        self.assertEqual([r["status"] for r in self.results(task) if r["kind"] == "check"], ["CHANGE", "PROCEED", "STOP"])
        for text, want in (("Verdict: proceed\nEvidence: b\n", "lacks Deciding fact:"),
                           ("Deciding fact: a\nEvidence: b\n", "lacks Verdict:"),
                           ("Verdict: proceed\nDeciding fact: a\nEvidence:\n", "lacks Evidence:"),
                           ("Verdict: maybe\nDeciding fact: a\nEvidence: b\n", "is not `proceed`"),
                           ("Verdict: change:\nDeciding fact: a\nEvidence: b\n", "is not `proceed`")):
            self.assertIn(want, self.refused("advise", str(task), "--point", "1", "--file", self.file(text, "bad.md")))
        self.assertEqual(len([r for r in self.results(task) if r["kind"] == "check"]), 3)

    def test_builtin_mode_refuses_the_commands_and_says_why(self):
        self.mode("builtin")
        task = self.add_task()
        self.assertIn("builtin mode the sessions consult the advisor tool", self.refused("advisor-brief", str(task), "--point", "1"))

    def refused(self, *args):
        out = self.run_cmd(*args)
        self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
        return out.stderr


class MaintenanceTest(Base):
    """What the attempt's context file freezes of the [report] checks, the maintenance-due line of record, `add --notes-file`, and COMPAT."""

    CHECK = "grep -q nope out.txt"

    def day(self, offset):
        return (datetime.datetime.now(datetime.timezone.utc).date() + datetime.timedelta(days=offset)).isoformat()

    def launched_with(self, checks, edit_ctx=None):
        self.write_config(f"[report]\nchecks = {json.dumps(checks)}\n")
        task = self.add_task()
        self.ok("launch", str(task))
        if edit_ctx:
            path = os.path.join(self.root, ".agentic-team", "inbox", f"{task}-1.ctx.json")
            with open(path, encoding="utf-8") as fh:
                ctx = json.load(fh)
            edit_ctx(ctx)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(ctx, fh)
        self.pass_report(task)
        return task

    def test_a_context_file_with_warn_only_checks_still_reads(self):
        def older(ctx):
            ctx["report_checks"] = {"armed": ["true"], "warn": [[self.CHECK, "finding:a"]]}
        task = self.launched_with([self.CHECK], older)
        self.assertEqual(self.named(self.events("record"), "checks-failed"), [])
        self.assertEqual([r["status"] for r in self.results(task)], ["PASS"])

    def verify_text(self, task):
        self.add_result(task, "PASS", f"Task: {task}\nStatus: PASS\nHead: {SHA_A}\nFiles: out.txt\n", attempt=1)
        return self.ok("verify", str(task), "--dry-run").stdout

    def skill(self):
        folder = os.path.join(self.root, ".claude", "skills", "verify")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "SKILL.md"), "w") as fh:
            fh.write("---\nname: verify\n---\n")

    def test_maintenance_due_needs_the_skill_and_no_open_or_recent_maintenance_task(self):
        self.assertEqual(self.named(self.events("record"), "maintenance-due"), [])  # no verify skill
        self.skill()
        clock = os.path.join(self.root, ".agentic-team", "last-maintenance-verify-skill")
        self.assertEqual(self.named(self.events("record"), "maintenance-due"), [])  # the first drain starts the clock
        self.assertTrue(os.path.exists(clock))
        stamp = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=31)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with open(clock, "w") as fh:
            fh.write(stamp + "\n")
        (due,) = self.named(self.events("record"), "maintenance-due")
        self.assertEqual(due["detail"], f"verify-skill (last {self.day(-31)})")
        self.assertIn("--notes-file", due["next"])
        self.assertIn("templates/maintenance-verify-skill.md", due["next"])
        self.assertIn("--meta maintenance=verify-skill role=software-engineer risk=low", due["next"])
        task = self.add_task(maintenance="verify-skill")
        self.assertEqual(self.named(self.events("record"), "maintenance-due"), [])  # open: no second one
        self.tg("done", str(task))
        self.assertEqual(self.named(self.events("record"), "maintenance-due"), [])  # done just now
        old = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=31)).strftime("%Y-%m-%dT%H:%M:%SZ")
        db = sqlite3.connect(self.db)
        db.execute("UPDATE tasks SET done_at=? WHERE id=?", (old, task))
        db.commit()
        db.close()
        (due,) = self.named(self.events("record"), "maintenance-due")
        self.assertEqual(due["detail"], f"verify-skill (last {self.day(-31)})")
        self.write_config("[maintenance]\nverify_skill_days = 31\n")
        self.assertEqual(len(self.named(self.events("record"), "maintenance-due")), 1)  # at the interval
        self.write_config("[maintenance]\nverify_skill_days = 0\n")
        self.assertEqual(self.named(self.events("record"), "maintenance-due"), [])
        self.write_config("[maintenance]\nverify_skill_days = 40\n")
        self.assertEqual(self.named(self.events("record"), "maintenance-due"), [])

    def test_the_maintenance_hint_creates_a_launchable_task(self):
        self.skill()
        os.makedirs(os.path.join(self.root, ".agentic-team"), exist_ok=True)
        with open(os.path.join(self.root, ".agentic-team", "last-maintenance-verify-skill"), "w") as fh:
            fh.write("2020-01-01T00:00:00Z\n")
        (due,) = self.named(self.events("record"), "maintenance-due")
        argv = shlex.split(due["next"])
        self.assertEqual(argv[:2], ["run.py", "add"])
        out = self.run_cmd("add", *argv[2:])
        self.assertEqual(out.returncode, 0, out.stderr)
        (task,) = [t for t in self.tg("ls") if t["meta"].get("maintenance") == "verify-skill"]
        self.assertIn("- [ ] The index", task["notes"])
        self.assertEqual((task["meta"]["role"], task["meta"]["risk"], task["meta"]["scope"]), ("software-engineer", "low", ".claude/skills/verify/"))
        text = self.brief(task["id"])
        self.assertIn("The index `features/README.md` lists every feature file", self.section(text, "ACCEPTANCE"))

    # --- add --notes-file, COMPAT

    def test_add_reads_notes_from_a_file(self):
        path = os.path.join(self.dir, "notes.md")
        with open(path, "w") as fh:
            fh.write("Why: a reason.\n- [ ] one\n")
        self.ok("add", "From file", "--notes-file", path, "--independent", "alone", "--meta", "scope=src/", "verify=make test")
        (task,) = [t for t in self.tg("ls") if t["title"] == "From file"]
        self.assertEqual(task["notes"], "Why: a reason.\n- [ ] one\n")
        self.write_config("[workflow_policy]\nenabled = true\n")
        self.ok("add", "Hot", "--workflow", "hotfix", "--notes-file", path, "--independent", "alone", "--meta", "scope=src/", "verify=make test")
        (stage,) = [t for t in self.tg("ls") if t["title"] == "Hot — impl"]
        self.assertIn("Why: a reason.", stage["notes"])
        self.assertIn("- [ ] one", stage["notes"])
        out = self.run_cmd("add", "Both", "--notes", "x", "--notes-file", path, "--independent", "alone")
        self.assertEqual(out.returncode, 2)
        self.assertIn("--notes or --notes-file, not both", out.stderr)
        self.assertEqual(self.run_cmd("add", "Missing", "--notes-file", os.path.join(self.dir, "none.md"), "--independent", "a").returncode, 2)

class OrdersTest(Base):
    """Scoped standing orders (#147): a brief holds only the orders whose scope matches its verify kind, SCOPE paths and role."""

    FILE = "\n".join([
        "MERGE: operator grant", "", "## General", "",
        "1. [all] Always on, because it holds. (operator, 2026-12-01)", "",
        "2. A legacy line without a tag", "",
        "3. [code] Only for code, because lint. (operator, 2026-12-01)", "",
        "4. [design-doc] Only for documents, because review. (operator, 2026-12-01)", "",
        "## Web", "",
        "5. [paths:apps/web/**] Only for the web app, because its build. (operator, 2026-12-01)", "",
        "6. [role:architect] Only for architects, because designs. (operator, 2026-12-01)"])

    @staticmethod
    def orders_of(text):
        return text.split("## STANDING ORDERS\n\n")[1].split("\n## MAILBOX")[0].strip()  # the orders hold `## ` headings of their own

    def numbers(self, text):
        return [int(n) for n in re.findall(r"(?m)^(\d+)\. ", self.orders_of(text))]

    def test_a_worker_brief_holds_the_orders_of_its_kind_paths_and_role(self):
        self.orders(self.FILE)
        text = self.brief(self.add_task(scope="src/x.py"))
        self.assertEqual(self.numbers(text), [1, 2, 3])
        self.assertTrue(self.orders_of(text).startswith("(3 of 6 orders apply to this task"))
        self.assertIn("MERGE: operator grant", text)
        self.assertEqual(self.numbers(self.brief(self.add_task(scope="apps/web/src/a.ts"))), [1, 2, 3, 5])
        self.assertEqual(self.numbers(self.brief(self.add_task(scope="docs/design/x.md", verify_kind="design-doc"))), [1, 2, 4])
        self.assertEqual(self.numbers(self.brief(self.add_task(role="architect"))), [1, 2, 4, 6])  # the shipped role's kind is design-doc

    def test_stop_and_merge_keep_their_meaning_in_a_scoped_file(self):
        self.orders("STOP: hold everything\n\n1. [design-doc] a document order, because review. (operator, 2026-12-01)\n")
        out = self.run_cmd("launch", str(self.add_task()))
        self.assertEqual(out.returncode, 3, out.stderr)
        self.assertIn("standing orders say 'STOP: hold everything'", out.stderr)
        self.orders("MERGE: verified branches\n\n1. [design-doc] a document order, because review. (operator, 2026-12-01)\n")
        import run as runner
        self.assertTrue(runner.Run(types.SimpleNamespace(root=self.root, json=False, tg=TG, run_dir=None, dry_run=False)).orders().merge)
        text = self.brief(self.add_task())
        self.assertIn("MERGE: verified branches", text)
        self.assertIn("(0 of 1 orders apply to this task", text)


class NotifyTest(Base):
    """agentic-team 0.30.0: events queue operator notices; run.py sends nothing."""

    ALL = '[notifications]\nevents = ["decision", "abandon", "push-failed", "pr-closed", "all-done", "blocked"]\n'

    def queue(self, *args):
        return self.named(self.events("notify-queue", *args), "notify")

    def decision(self, title="Keep the old API?", *extra):
        blocked = self.add_task("Waits for the answer")
        return blocked, self.events("add", title, "--type", "decision", "--meta", "decider=operator", *OPERATOR_DECISION,
                                    *(extra or ("--default", "hold")), "--blocks", str(blocked))

    def test_a_decision_for_the_operator_queues_a_notice_with_its_default_and_deadline(self):
        blocked, events = self.decision("Keep the old API?", "--default", "A", "--due", "2026-12-01")
        did = self.one(events, "added")["task"]
        (item,) = self.queue()
        self.assertEqual((item["task"], item["detail"]), (did, f"[decision] Decision #{did} needs you: Keep the old API?"))
        self.assertEqual(item["next"], f"answer it; #{blocked} wait for it; default if no answer: Keep it; answer by: 2026-12-01")

    def test_a_dry_run_queues_nothing(self):
        self.running_task(attempt=3, sessions=[self.entry(1, 1), self.entry(1, 3)])
        self.agents(self.row("task-1", 3), self.finished("task-1"))
        self.assertEqual(self.queue(), [])
        out = self.run_cmd("notify-queue", "--add", "blocked", "stuck", "--dry-run")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.queue(), [])

    def test_events_filter_what_is_queued(self):
        self.write_config('[notifications]\nevents = ["abandon"]\n')
        self.decision()
        self.assertEqual(self.queue(), [])
        self.ok("notify-queue", "--add", "all-done", "done")
        self.assertEqual(self.queue(), [])
        task = self.running_task(attempt=3, sessions=[self.entry(2, 1), self.entry(2, 3)])
        self.agents(self.row("task-2", 3), self.finished("task-2"))
        self.ok("abandon", str(task), "died", "--why", "tested")
        self.assertEqual([i["detail"].split("]")[0] for i in self.queue()], ["[abandon"])
        self.write_config('[notifications]\nevents = []\n')
        self.ok("notify-queue", "--clear")
        self.decision("Another?")
        self.assertEqual(self.queue(), [])

    def test_all_done_and_blocked_are_queued_by_the_manager_and_dedup(self):
        self.write_config(self.ALL)
        self.ok("notify-queue", "--add", "all-done", "All work is complete.", "--do", "review the merged work")
        self.ok("notify-queue", "--add", "all-done", "All work is complete.")
        self.ok("notify-queue", "--add", "blocked", "Waiting for a credential.")
        items = self.queue()
        self.assertEqual([i["detail"] for i in items], ["[all-done] All work is complete.", "[blocked] Waiting for a credential."])
        self.assertEqual((items[0]["next"], items[1]["next"]), ("review the merged work", None))
        self.assertEqual(self.run_cmd("notify-queue", "--add", "merged", "x").returncode, 2)  # not an event

    def test_notify_queue_reads_without_clearing_and_clear_empties_it(self):
        self.assertEqual(self.events("notify-queue"), [{"event": "notify-queue", "task": None, "attempt": None,
                                                        "session": None, "detail": "empty", "next": None}])
        self.decision()
        self.assertEqual(len(self.queue()), 1)
        self.assertEqual(len(self.queue()), 1)
        self.assertEqual(len(self.queue("--clear")), 1)
        self.assertEqual(self.one(self.events("notify-queue"), "notify-queue")["detail"], "empty")
        self.assertEqual(self.run_cmd("notify-queue", "--clear", "--digest").returncode, 2)

    def test_a_blocked_line_notifies_once_and_a_new_reason_notifies_again(self):
        self.write_config(self.ALL)
        self.ok("notify-queue", "--add", "blocked", "Waiting for a credential.")
        self.assertEqual(len(self.queue("--clear")), 1)
        self.ok("notify-queue", "--add", "blocked", "Waiting for a credential.")
        self.assertEqual(self.queue(), [])
        self.ok("notify-queue", "--add", "blocked", "Waiting for a review.")
        self.assertEqual([i["detail"] for i in self.queue()], ["[blocked] Waiting for a review."])

    def test_the_same_notice_added_at_once_by_many_commands_is_queued_once(self):
        self.write_config(self.ALL)
        outs = []
        threads = [threading.Thread(target=lambda: outs.append(self.run_cmd("notify-queue", "--add", "blocked", "Same line.")))
                   for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual([o.returncode for o in outs], [0] * 6, [o.stderr for o in outs])
        self.assertEqual(len(self.queue()), 1)

    def test_clear_waits_for_the_queue_lock_so_a_notice_added_meanwhile_is_not_lost(self):
        import mailbox as mbx
        self.write_config(self.ALL)
        self.ok("notify-queue", "--add", "blocked", "First.")
        lock = os.path.join(self.root, ".agentic-team", "notify-queue.lock")
        cmd = [sys.executable, self.logged_run(), "--root", self.root, "--tg", TG]
        with mbx.locked(lock):
            clear = subprocess.Popen(cmd + ["notify-queue", "--clear"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True, cwd=self.dir, env=self.env)
            time.sleep(1.0)
            self.assertIsNone(clear.poll())  # it waits for the lock
            queue = os.path.join(self.root, ".agentic-team", "notify-queue.jsonl")
            with open(queue, "a") as fh:  # a notice that arrives while it waits is read by the clear, printed and cleared with it
                fh.write(json.dumps({"key": "k2", "event": "blocked", "task": None, "attempt": None, "line": "Second.",
                                     "do": "", "default": None, "due": None, "at": "x"}) + "\n")
        out, err = clear.communicate(timeout=30)
        self.assertEqual(clear.returncode, 0, err)
        self.assertIn("[blocked] First.", out)
        self.assertIn("[blocked] Second.", out)
        self.assertEqual(self.queue(), [])
        with open(os.path.join(self.root, ".agentic-team", "notify-sent")) as fh:
            self.assertEqual(len(fh.read().split()), 2)

    def digest_files(self):
        folder = os.path.join(self.root, ".agentic-team")
        return [os.path.isfile(os.path.join(folder, n)) for n in ("notify-digest.pending", "notify-digest")]

    def test_the_digest_counts_as_made_only_after_sent_and_again_the_next_day(self):
        self.write_config('[notifications]\ndigest = "daily"\n')
        self.add_task()
        self.assertEqual(self.run_cmd("notify-queue", "--digest", "--sent").returncode, 2)  # nothing printed yet
        first = self.one(self.events("notify-queue", "--digest"), "notify-digest")
        self.assertTrue(first["detail"].startswith("Daily digest "))
        self.assertIn("--digest --sent", first["next"])
        self.assertEqual(self.digest_files(), [True, False])
        again = self.one(self.events("notify-queue", "--digest"), "notify-digest")  # not sent: it is made again
        self.assertTrue(again["detail"].startswith("Daily digest "))
        self.assertIn("marked as sent", self.one(self.events("notify-queue", "--digest", "--sent"), "notify-digest")["detail"])
        self.assertEqual(self.digest_files(), [False, True])
        self.assertTrue(self.one(self.events("notify-queue", "--digest"), "notify-digest")["detail"].startswith("already made for"))
        old = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=2)).isoformat(timespec="seconds")
        with open(os.path.join(self.root, ".agentic-team", "notify-digest"), "w") as fh:
            fh.write(old + "\n")
        self.assertTrue(self.one(self.events("notify-queue", "--digest"), "notify-digest")["detail"].startswith("Daily digest "))

    def test_sent_goes_with_digest_only(self):
        self.assertEqual(self.run_cmd("notify-queue", "--sent").returncode, 2)

    def test_the_digest_reads_from_the_last_sent_digest_and_from_one_day_on_the_first_run(self):
        import run as runner
        seen = []

        class Stub:
            dry_run, payload, text = False, None, None
            config = {"notifications": {"digest": "daily"}, "sessions": {"timezone": "UTC"}}
            run_dir = os.path.join(self.dir, "stub-run")
            events = []

            def emit(self, *a):
                self.events.append(a)

        def status(run, args):
            seen.append(args.since)
            run.payload = {"done": [], "in_flight": [], "decisions": []}

        stub, args = Stub(), types.SimpleNamespace(sent=False)
        with unittest.mock.patch.object(runner, "cmd_status", status):
            runner.digest_command(stub, args)
            moment = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=3)).replace(microsecond=0)
            with open(os.path.join(stub.run_dir, "notify-digest"), "w") as fh:
                fh.write(moment.isoformat() + "\n")
            runner.digest_command(stub, args)
        self.assertEqual(seen, ["1d", moment.isoformat()])

    def test_the_digest_is_off_by_default_and_made_once_a_day(self):
        self.decision()
        self.assertIn("off", self.one(self.events("notify-queue", "--digest"), "notify-digest")["detail"])
        self.write_config('[notifications]\ndigest = "daily"\n')
        text = self.one(self.events("notify-queue", "--digest"), "notify-digest")["detail"]
        self.assertRegex(text, r"^Daily digest \d{4}-\d{2}-\d{2}\nMerged or done in the last day: 0\nIn flight: 0\n"
                                r"Decisions waiting: 1 \(#2 Keep the old API\? no deadline\)$")
        self.ok("notify-queue", "--digest", "--sent")
        self.assertTrue(self.one(self.events("notify-queue", "--digest"), "notify-digest")["detail"].startswith("already made for"))

    def test_digest_text_lists_merged_in_flight_and_decisions_with_a_cap(self):
        import run as runner
        payload = {"done": [{"Task": "#1", "Title": "Old"}], "in_flight": [{"Task": f"#{n}", "Title": f"T{n}"} for n in range(2, 5)],
                   "decisions": [{"Decision": "#9 Pick one", "By": "2026-12-01"}, {"Decision": "#10 Pick two", "By": None}]}
        self.assertEqual(runner.digest_text("2026-11-20", payload, cap=2), "\n".join([
            "Daily digest 2026-11-20", "Merged or done in the last day: 1 (#1 Old)",
            "In flight: 3 (#2 T2; #3 T3; and 1 more)",
            "Decisions waiting: 2 (#9 Pick one by 2026-12-01; #10 Pick two no deadline)"]))
        empty = {"done": [], "in_flight": [], "decisions": []}
        self.assertEqual(runner.digest_text("d", empty), "Daily digest d\nMerged or done in the last day: 0\nIn flight: 0\nDecisions waiting: 0")


class ProcessBudgetTest(Base):
    """How many tg.py processes one run.py command starts on a fixed path. A change that adds per-call reads back fails here."""

    # close: the verdict row goes alone, then the verdict meta before git merge, then the merged batch, so 4 and not 3. record: the
    # phase write goes at the task lock's release and `settle` after it. status: `tg report` is not part of a snapshot.
    # launch: the `launching` mark is on record before the spawn, so it is one write of its own, ahead of the attempt write.
    BUDGET = {"launch": 3, "close": 4, "record": 4, "status": 2, "drop": 2}
    BEFORE_THE_BOARD = {"launch": 8, "close": 14, "record": 13, "status": 5, "drop": 2}  # counted before run.py read through the Board
    BEFORE_THE_BATCHES = {"launch": 3, "close": 8, "record": 6, "status": 2, "drop": 2}  # counted when only reads went through the Board

    def counted_tg(self):
        """A `--tg` wrapper that runs the real tg.py and appends one line to $FAKE_TG_COUNT for each process: the command
        word and the size of its answer."""
        wrapper = os.path.join(self.dir, "tg-counted.py")
        with open(wrapper, "w") as fh:
            fh.write("import os, subprocess, sys\n"
                     f"done = subprocess.run([sys.executable, {TG!r}] + sys.argv[1:], capture_output=True, text=True)\n"
                     "word = [a for a in sys.argv[1:] if not a.startswith('-')]\n"
                     "with open(os.environ['FAKE_TG_COUNT'], 'a') as fh:\n"
                     "    fh.write(' '.join(a for a in sys.argv[1:] if a in ('snapshot', 'apply', 'report')) + f' {len(done.stdout)}\\n')\n"
                     "sys.stdout.write(done.stdout)\nsys.stderr.write(done.stderr)\nsys.exit(done.returncode)\n")
        return wrapper

    def count_of(self, *args):
        """(run.py output, number of tg processes it started). `self.answers` holds (command, bytes) of each."""
        count = os.path.join(self.dir, "tg-count.txt")
        with contextlib.suppress(OSError):
            os.remove(count)
        self.accept_orders()
        out = self.ok(*args, tg=self.counted_tg(), env=dict(self.env, FAKE_TG_COUNT=count))
        self.answers = []
        if os.path.isfile(count):
            with open(count) as fh:
                self.answers = [(line.rsplit(" ", 1)[0], int(line.rsplit(" ", 1)[1])) for line in fh.read().splitlines()]
        return out, len(self.answers)

    def done_tasks(self, count, size=20000):
        """`count` finished tasks, each with a result row of `size` bytes."""
        for i in range(count):
            task = self.add_task(title=f"finished {i}", start=True, attempt=1, sessions="[]")
            self.add_result(task, "PASS", "B" * size + "\n")
            self.tg("done", str(task))

    def report(self, name, count):
        print(f"process budget {name}: {self.BEFORE_THE_BOARD[name]} -> {self.BEFORE_THE_BATCHES[name]} -> {count} tg processes", file=sys.stderr)
        self.assertEqual(count, self.BUDGET[name])

    def test_first_attempt_launch(self):
        task = self.add_task()
        out, count = self.count_of("launch", str(task))
        self.assertIn("launched", out.stdout)
        self.report("launch", count)

    def test_local_close_after_a_passing_verify(self):
        base = self.git("rev-parse", "HEAD")
        task = self.running_task(base=json.dumps(base))
        self.pass_report(task)
        self.agents(self.finished("task-1"))
        self.orders("MERGE: verified branches into main\n")
        out, count = self.count_of("close", str(task), "--verdict", "test-verified", "--ran", "make test")
        self.assertEqual(self.merges(), "Merge worktree-task-1 (task #1)")
        self.report("close", count)

    def test_record_with_one_task_in_progress(self):
        task = self.running_task()
        self.agents(self.row("task-1"))
        out, count = self.count_of("record")
        self.assertEqual(self.status_of(task), "in_progress")
        self.report("record", count)

    def test_status(self):
        self.running_task()
        self.agents(self.row("task-1"))
        out, count = self.count_of("status")
        self.report("status", count)

    def test_drop_of_an_open_task(self):
        task = self.add_task()
        out, count = self.count_of("drop", str(task), "--why", "cut")
        self.assertEqual(self.status_of(task), "dropped")
        self.report("drop", count)

    def test_status_reads_finished_tasks_in_the_one_snapshot(self):
        self.running_task()
        self.agents(self.row("task-1"))
        self.done_tasks(5)
        out, count = self.count_of("status")
        snapshots = [size for word, size in self.answers if word == "snapshot"]
        print(f"process budget status with 5 finished tasks of 20 KB: {count} tg processes, snapshot bytes {snapshots}", file=sys.stderr)
        self.assertEqual((count, len(snapshots)), (self.BUDGET["status"], 1))
        self.assertLess(snapshots[0], 130000)

    def test_record_reads_finished_tasks_in_the_one_snapshot(self):
        self.running_task()
        self.agents(self.row("task-1"))
        self.done_tasks(5)
        out, count = self.count_of("record")
        snapshots = [size for word, size in self.answers if word == "snapshot"]
        print(f"process budget record with 5 finished tasks of 20 KB: {count} tg processes, snapshot bytes {snapshots}", file=sys.stderr)
        self.assertLess(max(snapshots), 130000)
        self.assertLessEqual(count, self.BUDGET["record"])


class EffectTest(Base):
    """The Board sends its queued writes before an outside effect and before a refusal ends the command."""

    def setUp(self):
        super().setUp()
        import run as runner
        import board as boards
        self.runner, self.boards = runner, boards
        self.calls_seen = []
        self.board_ = boards.Board(self.fake_call, "demo")
        self.board_.loaded, self.board_.full = True, {1: {"id": 1, "status": "open", "meta": {}}}
        self.board_.queue.append(({"op": "edit", "id": 1, "meta": {"a": 1}}, boards.Pending()))
        self.addCleanup(setattr, runner, "ACTIVE_BOARD", runner.ACTIVE_BOARD)
        runner.ACTIVE_BOARD = self.board_
        patch = unittest.mock.patch.dict(os.environ, {"AGENTIC_TEAM_TEST_EFFECT_CHECK": "1"})
        patch.start()
        self.addCleanup(patch.stop)

    def fake_call(self, args, input=None):
        self.calls_seen.append(args[0])
        return 0, json.dumps({"ok": True, "token": "t", "applied": [{"op": "edit", "id": 1}], "changed": {}, "ready": []}), ""

    def test_state_changing_commands_are_told_apart_from_reads(self):
        changes = self.runner.changes_state
        for cmd in (["git", "push", "origin", "x"], ["git", "-C", "/r", "merge", "b"], ["git", "worktree", "add", "p"],
                    ["git", "-c", "a=b", "branch", "-D", "x"], ["git", "branch", "-f", "x", "y"], ["git", "reset", "--hard"],
                    ["git", "worktree", "prune"], ["git", "update-ref", "r", "h"], ["claude", "--bg", "x"], ["claude", "stop", "s"],
                    ["claude", "rm", "s"]):
            self.assertTrue(changes(cmd), cmd)
        for cmd in (["git", "rev-parse", "HEAD"], ["git", "-C", "/r", "status", "--porcelain"], ["git", "branch", "--show-current"],
                    ["git", "branch", "--list", "x"], ["git", "worktree", "list", "--porcelain"], ["git", "merge-base", "a", "b"],
                    ["git", "remote", "get-url", "origin"], ["git", "-c", "core.quotePath=false", "status"], ["claude", "agents", "--json"],
                    ["claude", "logs", "s"], ["python3", "x.py"], ["bash", "t.sh"]):
            self.assertFalse(changes(cmd), cmd)

    def test_a_direct_write_forgets_only_the_task_it_names(self):
        ids = self.runner.written_ids
        self.assertEqual(ids(["edit", "5", "--meta", "attempt=2", "--unset-meta", "7"]), [5])
        self.assertEqual(ids(["start", "--if-open", "7"]), [7])
        self.assertEqual(ids(["gate", "3", "merge", "--label", "9"]), [3])
        self.assertEqual(ids(["done", "4"]), [4])
        self.assertEqual(ids(["dep", "add", "3", "4"]), [3, 4])
        self.assertEqual(ids(["dep", "rm", "8", "6"]), [8, 6])
        self.assertEqual(ids(["result", "add", "9", "--attempt", "2"]), [])
        self.assertEqual(ids(["add", "Title", "--depends", "2"]), [])

    def test_a_plain_sh_that_changes_state_raises_while_writes_are_queued(self):
        with self.assertRaises(AssertionError):
            self.runner.sh(["git", "-C", self.root, "worktree", "prune"])
        with self.assertRaises(AssertionError):
            self.runner.sh(["claude", "stop", "x"])
        self.assertEqual(self.calls_seen, [])
        self.assertEqual(self.runner.sh(["git", "-C", self.root, "rev-parse", "HEAD"]).returncode, 0)

    def test_a_plain_sh_is_checked_only_under_the_test_variable(self):
        with unittest.mock.patch.dict(os.environ):
            os.environ.pop("AGENTIC_TEAM_TEST_EFFECT_CHECK")
            self.assertEqual(self.runner.sh(["git", "-C", self.root, "worktree", "prune"]).returncode, 0)

    def test_effect_sends_the_writes_before_the_effect_runs(self):
        order = []
        self.board_.call = lambda args, input=None: order.append("flush") or self.fake_call(args, input)
        self.runner.effect(order.append, "effect")
        self.assertEqual(order, ["flush", "effect"])
        self.assertFalse(self.board_.dirty)

    def test_a_state_changing_sh_through_outside_sends_the_writes_first(self):
        out = self.runner.outside(["git", "-C", self.root, "worktree", "prune"])
        self.assertEqual((out.returncode, self.calls_seen), (0, ["apply"]))

    def test_a_host_call_sends_the_writes_first(self):
        self.runner.host_sh(["true"])
        self.assertEqual(self.calls_seen, ["apply"])

    def test_a_brief_write_sends_the_writes_first(self):
        self.runner.write_brief(types.SimpleNamespace(run_dir=os.path.join(self.dir, "rd")), "b.md", "text")
        self.assertEqual(self.calls_seen, ["apply"])

    def test_a_socket_post_sends_the_writes_first(self):
        with unittest.mock.patch.object(self.runner, "recorded_socket", return_value="/x.sock"), \
                unittest.mock.patch.object(self.runner.mbx, "post_line", return_value=(True, "")):
            self.assertEqual(self.runner.ring_manager(None, 1, 2), "socket")
        self.assertEqual(self.calls_seen, ["apply"])

    def drive(self, command, name="status", *argv):
        """Run `main` in this process with `command` as the command `name`; (exit code, stderr). A KeyboardInterrupt is
        the code "interrupted"."""
        import io
        err, self.driven_out = io.StringIO(), io.StringIO()
        code = 0
        with unittest.mock.patch.dict(os.environ, self.env), unittest.mock.patch.dict(self.runner.COMMANDS, {name: command}), \
                contextlib.redirect_stderr(err), contextlib.redirect_stdout(self.driven_out):
            try:
                self.runner.main(["--root", self.root, "--tg", TG, name, *argv])
            except SystemExit as exc:
                code = exc.code or 0
            except KeyboardInterrupt:
                code = "interrupted"
        return code, err.getvalue()

    def test_a_conflict_before_any_outside_effect_restarts_the_command_once_from_a_new_snapshot(self):
        task = self.add_task(start=True)
        self.tg("edit", str(task), "--meta", 'sessions=[{"id": "first"}]')
        seen = []

        def command(run, args):
            node = run.show(task)
            seen.append([e["id"] for e in node["meta"]["sessions"]])
            run.emit("warn", None, None, None, f"read {len(seen)}")
            if len(seen) == 1:
                self.tg("edit", str(task), "--meta", 'sessions=[{"id": "first"}, {"id": "other"}]')  # another writer
            run.edit_meta(task, sessions=[*node["meta"]["sessions"], {"id": "mine"}])
        code, err = self.drive(command)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(seen, [["first"], ["first", "other"]])
        self.assertEqual([e["id"] for e in self.meta(task)["sessions"]], ["first", "other", "mine"])
        self.assertEqual(self.driven_out.getvalue().count("warn: read"), 1)  # the events of the first run were dropped

    def test_a_conflict_after_a_direct_write_ends_the_command_and_leaves_one_new_task(self):
        task = self.add_task(start=True, sessions="[]")
        runs = []

        def command(run, args):
            runs.append(1)
            node = run.show(task)
            if len(runs) == 1:
                self.tg("edit", str(task), "--meta", 'sessions=[{"id": "other"}]')
            run.tg("add", "Created once", "--meta", "x=1")
            run.edit_meta(task, sessions=[*node["meta"]["sessions"], {"id": "mine"}])
        code, err = self.drive(command)
        self.assertEqual((code, len(runs)), (6, 1))
        self.assertEqual(len([t for t in self.tg("ls") if t["title"] == "Created once"]), 1)

    def test_filling_session_ids_holds_the_task_lock_while_it_writes_sessions(self):
        task = self.add_task(start=True)
        self.tg("edit", str(task), "--meta", 'sessions=[{"id": "s1"}]')
        held = []

        def command(run, args):
            node = run.show(task)
            listed = [types.SimpleNamespace(sid="s1", row={"sessionId": "s1-full"})]
            real = run.set_meta

            def spy(*a, **kw):
                held.append(run.locks.get(task, 0))
                return real(*a, **kw)
            with unittest.mock.patch.object(run, "sessions", return_value=listed), unittest.mock.patch.object(run, "set_meta", spy):
                self.runner.fill_session_ids(run, node)
        code, err = self.drive(command)
        self.assertEqual(code, 0, err)
        self.assertEqual(held, [1])
        self.assertEqual(self.meta(task)["sessions"], [{"id": "s1", "sessionId": "s1-full"}])

    def test_a_write_made_under_a_decision_or_workflow_lock_lands_before_the_release(self):
        task = self.add_task(start=True)
        run = self.in_process_run()
        for lock, args in ((self.runner.workflow_lock, ()), (self.runner.decision_lock, ({"id": task, "meta": {}},))):
            seen = []
            real = self.runner.mbx.locked

            @contextlib.contextmanager
            def watching(path, *a, **k):
                with real(path, *a, **k):
                    try:
                        yield
                    finally:
                        seen.append(self.meta(task).get("phase"))
            with unittest.mock.patch.object(self.runner.mbx, "locked", watching):
                with self.assertRaises(RuntimeError):
                    with lock(run, *args):
                        run.board.reload([task])
                        run.board.edit(task, meta={"phase": "locked"})
                        raise RuntimeError("inside")
            self.assertEqual(seen, ["locked"])
            self.tg("edit", str(task), "--unset-meta", "phase")

    def in_process_run(self):
        with unittest.mock.patch.dict(os.environ, self.env):
            run = self.runner.Run(types.SimpleNamespace(root=self.root, json=True, tg=TG, run_dir=None))
        self.addCleanup(setattr, self.runner, "ACTIVE_BOARD", self.runner.ACTIVE_BOARD)
        return run

    def test_a_write_is_sent_when_the_command_is_interrupted(self):
        task = self.add_task(start=True)

        def command(run, args):
            run.board.load(full=[task])
            run.board.edit(task, meta={"phase": "before"})
            raise KeyboardInterrupt
        self.assertEqual(self.drive(command)[0], "interrupted")
        self.assertEqual(self.meta(task)["phase"], "before")

    def test_a_direct_tg_write_of_the_command_is_not_a_conflict_for_its_next_board_edit(self):
        task = self.add_task(start=True, sessions='["a"]')
        run = self.in_process_run()
        held = run.show(task)
        run.tg("edit", str(task), "--meta", 'sessions=["a", "own"]')
        run.set_meta(held, sessions=["a", "own", "c"])
        run.board.flush()
        self.assertEqual(self.meta(task)["sessions"], ["a", "own", "c"])

    def test_a_conflict_has_its_own_exit_code_and_message(self):
        task = self.add_task(start=True, sessions="[]")

        runs = []

        def command(run, args):  # another writer changes the value each time the command reads it: the restart conflicts too
            run.show(task)
            run.set_meta(run.show(task), sessions=[{"id": "a"}])
            runs.append(1)
            self.tg("edit", str(task), "--meta", 'sessions=[{"id": "other%d"}]' % len(runs))
        code, err = self.drive(command)
        self.assertEqual((code, len(runs)), (6, 2))
        self.assertIn("conflict", err)

    def test_the_row_of_add_result_is_sent_alone_after_the_edits_queued_before_it(self):
        task = self.add_task(start=True, sessions="[]")
        run = self.in_process_run()
        sent = []
        real = run.board.call
        run.board.call = lambda args, input=None: sent.append(
            [o["op"] for o in json.loads(input)["ops"]] if args[0] == "apply" else args[0]) or real(args, input)
        held = run.show(task)
        run.set_meta(held, phase="queued")
        run.add_result(task, "task", 1, "manager", "STOPPED", "b")
        self.assertEqual([x for x in sent if isinstance(x, list)], [["edit"], ["result_add"]])

    def test_write_record_seen_counts_no_outside_effect(self):
        board = types.SimpleNamespace(flush=lambda: None, effects=0)
        saved, self.runner.ACTIVE_BOARD = self.runner.ACTIVE_BOARD, board
        self.addCleanup(setattr, self.runner, "ACTIVE_BOARD", saved)
        run = types.SimpleNamespace(run_dir=os.path.join(self.dir, "rd"), readonly=False)
        self.runner.write_record_seen(run, {1: [4, 5]})
        self.assertEqual(board.effects, 0)
        self.assertEqual(self.runner.read_record_seen(run), {1: {4, 5}})

    def test_a_conflict_in_an_edit_queued_before_add_result_files_no_row(self):
        task = self.add_task(start=True, sessions="[]")
        run = self.in_process_run()
        held = run.show(task)
        run.set_meta(held, sessions=[{"id": "a"}])
        self.tg("edit", str(task), "--meta", 'sessions=[{"id": "other"}]')
        with self.assertRaises(self.boards.Conflict):
            run.add_result(task, "task", 1, "manager", "STOPPED", "b")
        self.assertEqual(self.results(task), [])
        self.assertEqual(self.meta(task)["sessions"], [{"id": "other"}])

    def test_a_guarded_edit_after_a_result_made_the_task_stale_still_conflicts_with_another_writer(self):
        task = self.add_task(start=True, sessions='["a"]')
        run = self.in_process_run()
        held = run.show(task)
        self.tg("edit", str(task), "--meta", 'sessions=["a", "b"]')
        run.add_result(task, "task", 1, "manager", "STOPPED", "b")
        run.set_meta(held, sessions=held["meta"]["sessions"] + ["c"])
        with self.assertRaises(self.boards.Conflict):
            run.board.flush()
        self.assertEqual(self.meta(task)["sessions"], ["a", "b"])

    def test_files_that_another_process_reads_are_written_after_the_queued_writes_are_sent(self):
        hooks = dict.fromkeys(("enabled", "layered", "compact_pins", "summarize_fallback", "passthrough_chars", "large_chars",
                               "summarize_seconds", "commands"), 1)
        run = types.SimpleNamespace(run_dir=os.path.join(self.dir, "rd"), wt_dir=self.dir, config={"hooks": hooks})
        self.runner.write_hooks_config(run, 1, 1)  # a worker's hook reads this file
        self.assertEqual(self.calls_seen, ["apply"])
        self.board_.queue.append(({"op": "edit", "id": 1, "meta": {"a": 3}}, self.boards.Pending()))
        self.runner.write_hooks_config(run, 1, 2)
        self.assertEqual(self.calls_seen, ["apply", "apply"])

    def test_a_refusal_whose_flush_conflicts_still_prints_the_refusal(self):
        task = self.add_task(start=True, sessions="[]")

        def command(run, args):
            run.board.load(full=[task])
            run.board.edit(task, meta={"sessions": [{"id": "a"}]})
            self.tg("edit", str(task), "--meta", 'sessions=[{"id": "other"}]')
            raise self.runner.Refused("stop here")
        code, err = self.drive(command)
        self.assertEqual(code, 2)
        self.assertIn("stop here", err)
        self.assertIn("another writer changed", err)
        self.assertEqual(self.meta(task)["sessions"], [{"id": "other"}])


class DropTest(Base):
    """`run.py drop`: a task that will not be done stays in Taskgraph as `dropped`."""

    def test_a_drop_that_stopped_before_its_sessions_finishes_when_run_again(self):
        task = self.running_task(mailbox="[]")
        self.worktree("task-1")
        self.agents(self.row("task-1"))
        self.tg("drop", str(task), "--why", "cut")  # the state a drop leaves when it dies after its write
        events = self.events("drop", str(task), "--why", "cut")
        self.assertIn(["stop", "sess-task-1-1"], self.calls("stop"))
        self.assertIn("worktrees kept: task-1;", self.one(events, "dropped")["detail"])
        shown = self.tg("show", str(task))
        self.assertEqual((shown["status"], shown["meta"]["abandoned"]), ("dropped", "operator"))
        self.agents()
        out = self.run_cmd("drop", str(task), "--why", "cut")
        self.assertEqual(out.returncode, 2)
        self.assertIn("is dropped already", out.stderr)

    def test_a_reopened_task_that_ran_asks_for_the_next_attempt(self):
        task = self.running_task()
        self.agents(self.row("task-1"))
        self.ok("drop", str(task), "--why", "cut")
        self.tg("reopen", str(task))
        self.agents()
        out = self.run_cmd("launch", str(task))
        self.assertEqual(out.returncode, 2)
        self.assertIn("pass --attempt 2", out.stderr)

    def test_a_task_that_others_wait_for_is_refused_and_nothing_changes(self):
        task = self.running_task()
        waiting = self.add_task(title="Needs the first", depends=[task])
        self.agents(self.row("task-1"))
        before = [self.tg("show", str(i)) for i in (task, waiting)]
        out = self.run_cmd("drop", str(task), "--why", "cut")
        self.assertEqual(out.returncode, 2)
        self.assertIn(f"#{task} is needed by #{waiting}", out.stderr)
        self.assertIn(f"tg dep rm {waiting} {task}", out.stderr)
        self.assertEqual(self.calls("stop"), [])
        self.assertEqual([self.tg("show", str(i)) for i in (task, waiting)], before)

    def test_a_dependent_the_snapshot_does_not_hold_refuses_the_drop_before_a_session_stops(self):
        task = self.running_task()
        self.agents(self.row("task-1"))
        wrapper = os.path.join(self.dir, "tg-late-dependent.py")
        with open(wrapper, "w") as fh:  # another writer adds a dependent after run.py read its snapshot
            fh.write("import subprocess, sys\n"
                     f"if 'apply' in sys.argv[1:]:\n    subprocess.run([sys.executable, {TG!r}, '--project', 'demo', 'add', 'Late', '--depends', '{task}'], check=True, capture_output=True)\n"
                     f"done = subprocess.run([sys.executable, {TG!r}] + sys.argv[1:], capture_output=True, text=True, input=sys.stdin.read() if 'apply' in sys.argv[1:] else None)\n"
                     "sys.stdout.write(done.stdout)\nsys.stderr.write(done.stderr)\nsys.exit(done.returncode)\n")
        shown = lambda: (lambda t: (t["status"], t["meta"]))(self.tg("show", str(task)))
        before = (shown(), self.results(task))
        out = self.run_cmd("drop", str(task), "--why", "cut", tg=wrapper)
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn(f"#{task} is needed by #", out.stderr)
        self.assertNotIn("tg apply failed", out.stderr)
        self.assertEqual(self.calls("stop"), [])
        self.assertEqual((shown(), self.results(task)), before)

    def test_a_task_that_waits_through_a_milestone_is_refused(self):
        task = self.add_task()
        milestone = self.tg("add", "Release", "--type", "milestone", "--depends", str(task))["id"]
        self.tg("add", "After", "--depends", str(milestone))
        out = self.run_cmd("drop", str(task), "--why", "cut")
        self.assertEqual(out.returncode, 2)
        self.assertIn(f"#{task} is needed by #{milestone}", out.stderr)
        self.assertEqual(self.status_of(task), "open")

    def test_refusals_leave_the_task_as_it_was(self):
        out = self.run_cmd("drop", "1", "--why", "")
        self.assertEqual(out.returncode, 2)
        self.assertIn("drop needs --why", out.stderr)
        open_task = self.add_task()
        out = self.run_cmd("drop", str(open_task))
        self.assertEqual((out.returncode, self.status_of(open_task)), (2, "open"))
        self.assertIn("drop needs --why", out.stderr)
        done = self.add_task(title="Finished")
        self.tg("done", str(done))
        out = self.run_cmd("drop", str(done), "--why", "cut")
        self.assertEqual((out.returncode, self.status_of(done)), (2, "done"))
        self.assertIn(f"#{done} is done", out.stderr)
        merged = self.running_task(phase="merged")
        out = self.run_cmd("drop", str(merged), "--why", "cut")
        self.assertEqual((out.returncode, self.status_of(merged)), (2, "in_progress"))
        self.assertIn("run.py record finishes it", out.stderr)
        dropped = self.add_task(title="Gone")
        self.ok("drop", str(dropped), "--why", "cut")
        out = self.run_cmd("drop", str(dropped), "--why", "again")
        self.assertEqual(out.returncode, 2)
        self.assertIn("is dropped already", out.stderr)
        self.assertEqual(self.tg("show", str(dropped))["meta"]["dropped_why"], "cut")

    def test_a_stage_of_a_workflow_instance_is_refused(self):
        instance = self.tg("add", "Instance", "--meta", "workflow=feature")["id"]
        stage = self.tg("add", "Build", "--parent", str(instance), "--meta", "stage=build", "scope=src/")["id"]
        out = self.run_cmd("drop", str(stage), "--why", "cut")
        self.assertEqual(out.returncode, 2)
        self.assertIn(f"#{stage} is stage build of workflow instance #{instance}", out.stderr)
        self.assertIn("re-plan the instance", out.stderr)
        self.assertEqual(self.status_of(stage), "open")
        out = self.run_cmd("drop", str(instance), "--why", "cut")
        self.assertEqual(out.returncode, 2)
        self.assertIn("derived", out.stderr)

    def test_launch_and_adopt_refuse_a_dropped_task(self):
        task = self.add_task()
        self.ok("drop", str(task), "--why", "cut")
        for args in (("launch", str(task)), ("adopt", str(task), "--branch", "main", "--head", "HEAD")):
            out = self.run_cmd(*args)
            self.assertEqual(out.returncode, 2)
            self.assertIn(f"#{task} is dropped; tg reopen {task} first", out.stderr)

    def test_cleanup_scratch_removes_the_folder_of_a_dropped_task(self):
        task = self.add_task()
        self.ok("drop", str(task), "--why", "cut")
        folder = os.path.join(self.root, ".agentic-team", "scratch", f"verify-{task}-1")
        os.makedirs(folder)
        with open(os.path.join(folder, "log.txt"), "w") as fh:
            fh.write("x\n")
        out = self.ok("cleanup", "--scratch", "--apply").stdout
        self.assertIn("removed", out)
        self.assertFalse(os.path.exists(folder))

    def test_abandon_of_an_open_task_points_to_drop(self):
        task = self.add_task()
        out = self.run_cmd("abandon", str(task), "died", "--why", "tested")
        self.assertEqual(out.returncode, 2)
        self.assertIn(f"#{task} is not in progress", out.stderr)
        self.assertIn(f"run.py drop {task}", out.stderr)


class PushCwdTest(unittest.TestCase):
    """push_cwd: the task worktree only when it is a clean worktree of this repository at the commit being pushed."""

    def setUp(self):
        import run as runner
        self.runner = runner
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = os.path.join(self.tmp, "repo")
        os.makedirs(self.root)
        self.sh("init", "-q", "-b", "main")
        self.sh("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                "commit", "-q", "--allow-empty", "-m", "a")
        with open(os.path.join(self.root, "f.txt"), "w") as fh:
            fh.write("x\n")
        self.sh("add", "f.txt")
        self.sh("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                "commit", "-q", "-m", "b")
        self.head = self.sh("rev-parse", "HEAD").strip()
        self.wt = os.path.join(self.root, ".claude", "worktrees", "task-1")
        self.sh("worktree", "add", "-q", "-b", "worktree-task-1", self.wt)
        tests = self

        class Run:
            root = tests.root

            @staticmethod
            def git(*cmd, cwd=None, check=True):
                return subprocess.run(["git", "-C", cwd or tests.root, *cmd], capture_output=True, text=True)

        self.run_ = Run

    def sh(self, *cmd):
        return subprocess.run(["git", "-C", self.root, *cmd], capture_output=True, text=True, check=True).stdout

    def test_a_clean_worktree_at_the_commit_is_used(self):
        self.assertEqual(self.runner.push_cwd(self.run_, 1, self.head), self.wt)

    def test_a_dirty_worktree_is_not_used(self):
        with open(os.path.join(self.wt, "f.txt"), "a") as fh:
            fh.write("more\n")
        self.assertIsNone(self.runner.push_cwd(self.run_, 1, self.head))

    def test_an_untracked_file_does_not_matter(self):
        with open(os.path.join(self.wt, "new.txt"), "w") as fh:
            fh.write("x\n")
        self.assertEqual(self.runner.push_cwd(self.run_, 1, self.head), self.wt)

    def test_a_worktree_at_another_commit_is_not_used(self):
        self.assertIsNone(self.runner.push_cwd(self.run_, 1, "0" * 40))

    def test_a_folder_that_is_not_a_worktree_is_not_used(self):
        shutil.rmtree(self.wt)
        os.makedirs(self.wt)  # a plain folder inside the repository: git would report the root as its top level
        self.assertIsNone(self.runner.push_cwd(self.run_, 1, self.head))

    def test_a_missing_worktree_is_not_used(self):
        self.assertIsNone(self.runner.push_cwd(self.run_, 2, self.head))


# run.py under an audit hook that is on for the whole command: it records, and after the command writes to the log, each
# file opened for writing, each change to the file system, each signal or connection and each process that is not a known
# read. The one write that is allowed is the Manager's session id. It records and does not raise: run.py could catch the error.
# `git merge-tree --write-tree` counts as a read: it adds only unreachable loose objects, and touches no ref, index or worktree.
AUDIT_WRAPPER = """
import json, os, sys
sys.dont_write_bytecode = True
sys.path.insert(0, {scripts!r})
import run

GIT_READS = {{"rev-parse", "log", "show", "diff", "status", "merge-base", "merge-tree", "cat-file", "ls-files", "ls-tree",
             "for-each-ref", "rev-list", "show-ref", "cherry", "symbolic-ref", "check-ref-format", "check-ignore"}}
GIT_LISTS = {{("config", "--get"), ("worktree", "list"), ("branch", "--list"), ("branch", "--show-current"),
             ("remote", "get-url")}}
TG_READS = {{"show", "ls", "ready", "report", "version", "graph-data", "changes", "agenda", "export", "snapshot"}}
CHANGES = {{"os.remove", "os.rename", "os.rmdir", "shutil.rmtree", "os.truncate", "os.link", "os.symlink", "os.chmod",
           "os.utime", "socket.connect", "socket.bind", "os.system"}}


def read_command(argv):
    name, rest = os.path.basename(argv[0]), argv[1:]
    if name == "git":
        while rest and rest[0].startswith("-"):
            rest = rest[2:] if rest[0] in ("-C", "-c") else rest[1:]
        if not rest:
            return False
        return (rest[0] in GIT_READS and not (rest[0] == "symbolic-ref" and len([a for a in rest[1:] if a[:1] != "-"]) > 1)
                or tuple(rest[:2]) in GIT_LISTS)
    if name == "claude":
        return rest[:1] in (["agents"], ["logs"])
    if "--db" in rest and "--json" in rest:  # one Taskgraph command
        words = rest[rest.index("--json") + 1:]
        return words[0] in TG_READS or words[:2] == ["result", "ls"]
    return name in ("ps", "lsof")


found = []


def hook(event, args):
    if not on:
        return
    if event == "open":
        path, mode, flags = args
        writes = set(mode or "") & set("wax+") or (flags or 0) & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
        if writes and not isinstance(path, int) and path != os.devnull and "manager-session" not in os.fsdecode(path):
            found.append(f"open for writing {{os.fsdecode(path)}}")
    elif event == "os.mkdir":
        if not os.path.isdir(args[0]) and os.path.basename(os.fsdecode(args[0])) != ".agentic-team":  # holds the session id
            found.append(f"mkdir {{args[0]}}")
    elif event == "os.kill":
        if args[1] != 0:
            found.append(f"kill {{args}}")
    elif event in CHANGES:
        if not any("manager-session" in str(a) for a in args):
            found.append(f"{{event}} {{args}}")
    elif event == "subprocess.Popen":
        argv = [os.fsdecode(a) for a in args[1]]
        if not read_command(argv):
            found.append("process " + " ".join(argv)[:300])


on = False
sys.addaudithook(hook)
try:
    on = True
    run.main()
finally:
    on = False
    with open({log!r}, "a") as fh:
        fh.write("".join(json.dumps(line) + "\\n" for line in found))
"""


class PrimeTest(Base):
    """`run.py prime`: the restart read of a new Manager session (hardening spec, C1). The per-task lines are record's own."""

    SESSION = "sess-new-manager"

    def prime_env(self, session=None):
        return dict(self.env, CLAUDE_CODE_SESSION_ID=session or self.SESSION)

    def run_cmd(self, *args, pre=(), tg=TG, env=None, root=None):
        """Every `prime` of these tests runs under the audit hook (AUDIT_WRAPPER) and may write only the session id."""
        if args[:1] != ("prime",):
            return super().run_cmd(*args, pre=pre, tg=tg, env=env, root=root)
        wrapper, log = os.path.join(self.dir, "audit_run.py"), os.path.join(self.dir, "audit.log")
        with open(wrapper, "w") as fh:
            fh.write(AUDIT_WRAPPER.format(scripts=os.path.dirname(RUN), log=log))
        cmd = [sys.executable, wrapper, "--root", root or self.root] + (["--tg", tg] if tg else [])
        out = subprocess.run(cmd + list(pre) + list(args), capture_output=True, text=True, cwd=self.dir, env=env or self.env)
        with open(log) as fh:
            self.assertEqual([json.loads(line) for line in fh], [], "prime changed something")
        return out

    def prime(self, *pre, env=None):
        return self.ok("prime", pre=list(pre), env=env or self.prime_env()).stdout

    def write_run_file(self, name, text):
        os.makedirs(os.path.join(self.root, ".agentic-team"), exist_ok=True)
        with open(os.path.join(self.root, ".agentic-team", name), "w") as fh:
            fh.write(text)

    def manager_session_file(self):
        return os.path.join(self.root, ".agentic-team", "manager-session")

    def prime_line(self, out, tid):
        return next(l for l in out.splitlines() if l.startswith(f"#{tid} "))

    # --- fixtures: one task in one state each; each returns its id

    def fx_running(self):
        task = self.running_task(phase="running")
        self.agents(self.row(f"task-{task}"))
        return task

    def fx_session_gone(self):
        task = self.running_task(phase="running")
        self.agents()
        return task

    def fx_stopped(self):
        task = self.running_task(phase="stopped")
        self.add_result(task, "STOPPED", "Reason: recover\nHead: " + "a" * 40 + "\n", by="manager")
        return task

    def fx_reported(self):
        task = self.running_task(phase="reported", risk="high")
        self.add_result(task, "PASS", "Head: " + "b" * 40 + "\n")
        self.agents(self.finished(f"task-{task}"))
        return task

    def fx_issues(self):
        task = self.running_task(phase="reported")
        self.add_result(task, "ISSUES", "Head: " + "b" * 40 + "\nAsked: none: x\n")
        self.agents(self.finished(f"task-{task}"))
        return task

    def fx_gated(self):
        task = self.fx_reported()
        self.tg("add", "Which cache?", "--type", "decision", "--meta", "decider=operator", "--blocks", str(task))
        return task

    def fx_verifier_running(self):
        task = self.running_task(phase="verifying", sessions=[self.entry(1), self.entry(1, kind="verify")])
        self.add_result(task, "PASS", "Head: " + "c" * 40 + "\n")
        self.agents(self.finished(f"task-{task}"), self.row(f"verify-{task}-1"))
        return task

    def fx_verdict_filed(self):
        task = self.running_task(phase="verifying", sessions=[self.entry(1), self.entry(1, kind="verify")])
        self.add_result(task, "PASS", "Head: " + "c" * 40 + "\n")
        self.add_result(task, "PASS", "Verdict: test-verified\nHead: " + "c" * 40 + "\n", kind="verify", by=f"verify-{task}-1")
        self.agents(self.finished(f"task-{task}"), self.finished(f"verify-{task}-1"))
        return task

    def fx_no_verdict_line(self):
        task = self.running_task(phase="verifying", sessions=[self.entry(1), self.entry(1, kind="verify")])
        self.add_result(task, "PASS", "Head: " + "c" * 40 + "\n")
        self.add_result(task, "PASS", "Head: " + "c" * 40 + "\n", kind="verify", by=f"verify-{task}-1")
        self.agents(self.finished(f"task-{task}"), self.finished(f"verify-{task}-1"))
        return task

    def fx_lost_verifier(self):
        task = self.running_task(phase="verifying", sessions=[self.entry(1), self.entry(1, kind="verify")])
        self.add_result(task, "PASS", "Head: " + "c" * 40 + "\n")
        self.agents(self.finished(f"task-{task}"), self.finished(f"verify-{task}-1"))
        return task

    def fx_failed_verdict(self):
        task = self.running_task(phase="verdict_failed", verdict="verify-failed", verdict_ref="d" * 40)
        self.add_result(task, "PASS", "Head: " + "d" * 40 + "\n")
        self.agents(self.finished(f"task-{task}"))
        return task

    def fx_open_ask(self):
        task = self.fx_running()
        self.add_result(task, "OPEN", "Question: Which port?\nBlocking: yes\n", kind="ask", by=f"task-{task}-1")
        return task

    def fx_blocked_answered(self):
        task = self.running_task(phase="reported")
        decision = self.tg("add", "Q?", "--type", "decision", "--meta", "decider=operator", "--blocks", str(task))["id"]
        self.add_result(task, "BLOCKED", "Head: " + "b" * 40 + "\n")
        self.tg("done", str(decision))
        self.agents(self.finished(f"task-{task}"))
        return task

    def fx_manager_blocked(self):
        task = self.running_task(phase="stopped")
        self.add_result(task, "BLOCKED", "Session: sess-x\nReason: stuck\n", by="manager")
        self.agents(self.finished(f"task-{task}"))
        return task

    def fx_awaiting_local(self):
        task = self.running_task()
        self.pass_report(task)
        self.agents(self.finished(f"task-{task}"))
        self.ok("close", str(task), "--verdict", "test-verified", "--ran", "make test")
        return task

    def fx_conflict(self):
        with open(os.path.join(self.root, "f.txt"), "w") as fh:
            fh.write("one\n")
        self.git("add", "f.txt")
        self.git("commit", "-q", "-m", "add f")
        task = self.running_task()
        wt = self.worktree("task-1")
        self.pass_report(task, wt=wt, head=self.wt_commit(wt, "f.txt", "theirs\n"))
        self.agents(self.finished(f"task-{task}"))
        with open(os.path.join(self.root, "f.txt"), "w") as fh:
            fh.write("ours\n")
        self.git("commit", "-q", "-am", "ours")
        self.ok("close", str(task), "--verdict", "test-verified", "--ran", "make test")
        return task

    def fx_unmanaged(self):
        return self.add_task("Loose", start=True)

    def fx_merged_local(self):
        task = self.fx_awaiting_local()
        self.git("merge", "-q", "--no-edit", f"worktree-task-{task}")
        self.git("worktree", "remove", "--force", self.wt_path(f"task-{task}"))
        self.agents()
        for name in (f"proof/task-{task}-1/shot.png", f"inbox/{task}-1.addr"):
            os.makedirs(os.path.dirname(os.path.join(self.root, ".agentic-team", name)), exist_ok=True)
            self.write_run_file(name, "x")
        return task

    def fx_salvaged_verifier(self):
        task = self.running_task()
        self.record_sessions(task, self.entry(task), self.entry(task, kind="verify"))
        self.add_result(task, "PASS", f"Task: {task}\nStatus: PASS\nHead: {SHA_A}\nCheckpoint: {CHECKPOINT}\n")
        self.agents(self.finished(f"verify-{task}-1"))
        path = os.path.join(self.wt_path(f"verify-{task}-1"), ".agentic-team", f"report-verify-{task}-1.md")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as fh:
            fh.write(RunTest.VERIFIER_REPORT)
        return task

    def fx_pending_steer(self):
        task = self.running_task(phase="running")
        self.agents(self.finished(f"task-{task}"))
        row = self.add_result(task, "SENT", "Steer: x\nKind: info\n", kind="steer", by="manager")["id"]
        sent = "2026-01-01T00:00:00Z"
        DeliveryTest.set_mailbox(self, task, {str(row): {"kind": "steer", "attempt": 1, "via": "pending", "filed": sent, "at": sent}})
        return task

    def fx_stuck(self):
        task = self.running_task(phase="running")
        self.agents(self.row(f"task-{task}", status="waiting", waitingFor="Bash permission"))
        return task

    def fx_paused_uncommitted(self):
        task = self.running_task(phase="stopped")
        with open(os.path.join(self.worktree(f"task-{task}"), "wip.txt"), "w") as fh:
            fh.write("x")
        self.add_result(task, "STOPPED", "Reason: pause\n", by="manager")
        self.agents()
        return task

    def fx_launching(self):
        """A retry that died between the spawn and the attempt write, with its session still running."""
        tid = self.fx_running()
        self.agents(self.row(f"task-{tid}"), dict(self.row(f"task-{tid}", 2, startedAt=self.after_spawn())))
        self.tg("edit", str(tid), "--meta", "launching=" + json.dumps(
            {"attempt": 2, "at": "2026-12-01T00:00:00Z", "event": "launch",
             "entry": {k: v for k, v in self.entry(tid, 2).items() if k != "id"}}))
        return tid

    def fx_launching_no_row(self):
        """The same mark, a moment old, and no session started."""
        tid = self.fx_launching()
        self.agents()
        mark = self.meta(tid)["launching"]
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.tg("edit", str(tid), "--meta", "launching=" + json.dumps({**mark, "at": now}))
        return tid

    def fx_held(self):
        """A passed task that a merge rule holds, with its question open."""
        self.write_config("[merge_rules]\nenabled = true\nmax_lines = 1\n")
        self.orders("MERGE: verified branches\n")
        task = self.running_task()
        wt, head = self.pass_report(task, wt=self.task_wt(task), head=self.wt_commit(self.task_wt(task), text="a\nb\n"))
        self.agents(self.finished(f"task-{task}"))
        self.ok("close", str(task), "--verdict", "test-verified", "--ran", "make test")
        return task

    def fx_orders_changed(self):
        """A MERGE: line that the owner has not approved."""
        task = self.fx_awaiting_local()
        self.orders("MERGE: verified branches\n", approved=False)
        return task

    def fx_merged_past_hold(self):
        task = self.fx_held()
        self.git("merge", "-q", "--no-edit", f"worktree-task-{task}")
        self.git("worktree", "remove", "--force", self.wt_path(f"task-{task}"))
        self.agents()
        return task

    def fx_new_model(self):
        """A passed low-risk task whose session a new model served."""
        task = self.running_task(phase="reported", sessions=[self.launched(1, sessionId="sid-1")])
        self.write_run_file("models-seen.json", json.dumps({"implementation": {
            "alias": "sonnet", "aliases": {"sonnet": "claude-sonnet-1"}, "since": "2020-01-01T00:00:00Z",
            "models": {"claude-sonnet-1": None}, "change": None}}))
        path = os.path.join(self.home, ".claude", "projects", re.sub(r"[^A-Za-z0-9]", "-", self.wt_path("task-1")), "sid-1.jsonl")
        os.makedirs(os.path.dirname(path))
        with open(path, "w") as fh:
            fh.write(transcript(5).replace('"id": "m1"', '"id": "m1", "model": "claude-sonnet-2"'))
        self.add_result(task, "PASS", "Head: " + "b" * 40 + "\n")
        self.agents(self.finished(f"task-{task}"))
        return task

    STATES = ("new_model", "held", "orders_changed", "merged_past_hold", "merged_local", "salvaged_verifier", "pending_steer", "stuck", "paused_uncommitted", "running", "session_gone", "stopped", "reported", "issues", "gated", "verifier_running", "verdict_filed",
              "no_verdict_line", "lost_verifier", "failed_verdict", "open_ask", "blocked_answered", "manager_blocked",
              "awaiting_local", "conflict", "unmanaged", "launching",
              "launching_no_row")

    NOT_RECORDED = "not recorded yet: run `run.py record` before any step below"
    ACTS = "record acts here (a step that stops a session, changes state or calls the code host)"
    # the note of a state's task: what record still has to write, or why prime stopped before its end
    NOTES = {"merged_local": "record acts here (the cleanup after a merge); " + NOT_RECORDED, "salvaged_verifier": NOT_RECORDED,
             "pending_steer": "record acts here (a message waits for delivery)", "stuck": ACTS, "paused_uncommitted": ACTS,
             "session_gone": NOT_RECORDED, "open_ask": NOT_RECORDED,
             "launching": "record acts here (a launch to record); " + NOT_RECORDED,
             "merged_past_hold": "record acts here (the cleanup after a merge); " + NOT_RECORDED}
    STOPS_FIRST = ("pending_steer", "stuck", "paused_uncommitted")  # prime stops before the first line record prints

    def snapshot_of_state(self):
        """Everything prime must leave as it is: Taskgraph, and each file of the run directory but the Manager's session id."""
        files = {}
        for folder, _, names in os.walk(os.path.join(self.root, ".agentic-team")):
            for name in names:
                path = os.path.join(folder, name)
                if name != "manager-session":
                    files[os.path.relpath(path, self.root)] = (os.path.getsize(path), os.stat(path).st_mtime_ns)
        export = self.tg("export")
        export.pop("exported_at", None)
        return export, files

    def test_prime_shows_record_s_events_and_next_steps_for_each_state_and_writes_nothing(self):
        for name in self.STATES:
            with self.subTest(state=name):
                self.fresh()
                tid = getattr(self, f"fx_{name}")()
                before = self.snapshot_of_state()
                primed = json.loads(self.prime("--json"))
                self.assertEqual(self.snapshot_of_state(), before, "prime wrote something")
                row = next(r for r in primed["tasks"] if r["task"] == tid)
                self.assertEqual("orders-changed:" in primed["text"], name == "orders_changed")
                recorded = [{"event": e["event"], "detail": e["detail"], "next": e["next"]}
                            for e in self.events("record") if e["task"] == tid or (e["event"] == "unmanaged" and e["detail"] == f"#{tid}")]
                self.assertTrue(recorded or name in ("verifier_running",), f"record printed nothing for {name}")
                if name in self.STOPS_FIRST:
                    recorded = []
                if name == "launching":  # prime stops after the line of the launch that record would write
                    recorded = recorded[:1]
                if name == "salvaged_verifier":  # prime files no row, so it has no id to show
                    for e in recorded:
                        e["detail"] = re.sub(r"result #\d+", "result (not filed yet)", e["detail"])
                self.assertEqual(row["events"], recorded)
                self.assertEqual(row["note"], self.NOTES.get(name))
                line = self.prime_line(primed["text"], tid)
                for e in recorded:
                    self.assertIn(f"| {e['event']}: {e['detail']}" + (f" | next: {e['next']}" if e["next"] else ""), line)

    def test_prime_leaves_the_task_alone_that_record_would_change(self):
        self.fresh()
        tid = self.fx_session_gone()
        out = self.prime()
        line = self.prime_line(out, tid)
        self.assertIn("died: filed DIED", line)
        self.assertLess(line.index(self.NOT_RECORDED), line.index("next:"))
        self.assertEqual([r["status"] for r in self.results(tid)], [])  # prime filed no DIED row
        self.assertEqual(self.meta(tid)["phase"], "running")

    def test_a_merged_task_keeps_its_files_until_record(self):
        self.fresh()
        tid = self.fx_merged_local()
        files = [os.path.join(self.root, ".agentic-team", name)
                 for name in (f"proof/task-{tid}-1/shot.png", f"inbox/{tid}-1.addr")]
        line = self.prime_line(self.prime(), tid)
        self.assertEqual([os.path.isfile(f) for f in files], [True] * 2)
        self.assertIn("record acts here (the cleanup after a merge) | next: run.py record", line)
        self.assertLess(line.index(self.NOT_RECORDED), line.index("next:"))  # a reader meets it before any step

    def test_an_error_in_one_task_hides_no_other_task(self):
        import run as runner
        tasks = [{"id": n, "title": f"T{n}", "status": "in_progress", "meta": {"attempt": 1}} for n in (1, 2)]
        snap = types.SimpleNamespace(in_progress=tasks, awaiting=[], decisions=[], by_id={}, rows=lambda tid: [])
        run = types.SimpleNamespace(events=[], board=types.SimpleNamespace(held=False))

        def record_task(run, snap, task, unmanaged):
            if task["id"] == 1:
                raise KeyError("sid")
            run.events.append({"task": 2, "event": "running", "detail": "fine", "next": None})

        with unittest.mock.patch.object(runner, "record_task", record_task):
            sections, rows = runner.prime_state(run, snap)
        first, second = sections[0][1]
        self.assertIn("could not be read here (KeyError: 'sid') | next: run.py record", first)
        self.assertIn("running: fine", second)
        self.assertEqual([r["note"] is None for r in rows], [False, True])

    def test_a_long_question_and_a_long_task_hide_no_other_task(self):
        first = self.fx_running()
        self.add_result(first, "OPEN", "Question: " + "q" * 9000 + "\nBlocking: yes\n", kind="ask", by=f"task-{first}-1")
        second = self.add_task("Second", start=True, attempt=1, phase="reported")
        self.add_result(second, "PASS", "Head: " + "b" * 40 + "\n")
        self.orders("s" * 50000)
        self.write_run_file("manager-orders.md", "m" * 50000)
        out = self.prime()
        self.assertLessEqual(len(self.prime_line(out, first)), 900)
        self.assertIn("next: run.py answer", self.prime_line(out, first))
        self.assertIn("arrived: PASS", self.prime_line(out, second))

    def test_many_tasks_leave_room_for_the_decisions_and_the_asks(self):
        for n in range(25):
            task = self.add_task(f"Task {n}", start=True, attempt=1, phase="reported")
            self.add_result(task, "BLOCKED", "Head: " + "b" * 40 + "\n")
            self.add_result(task, "OPEN", f"Question: port {n}?\nBlocking: yes\n", kind="ask", by=f"task-{task}-1")
        questions = ["Ship the billing change before the freeze or after it?", "Which cache backend does the sync service use?",
                     "Drop the old export format in this release?"]
        for question in questions:
            self.tg("add", question, "--type", "decision", "--meta", "decider=operator")
        self.orders("s" * 50000)
        self.write_run_file("manager-orders.md", "m" * 50000)
        out = self.prime()
        self.assertLessEqual(len(out), 20000)
        for question in questions:
            self.assertIn(question, out)
        self.assertIn("port 0?", out.split("## Open asks")[1])
        self.assertRegex(out, r"\(\d+ more; run\.py status shows them\)")

    def test_a_missing_taskgraph_script_still_prints_the_orders(self):
        self.orders("1. Keep this rule.\n")
        out = self.run_cmd("prime", tg=os.path.join(self.dir, "nowhere", "tg.py"), env=self.prime_env())
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("state unavailable: ", out.stdout)
        self.assertIn("1. Keep this rule.", out.stdout)

    def test_a_pass_whose_report_checks_are_due_says_they_did_not_run(self):
        config_path = os.path.join(self.root, ".agentic-team.toml")
        with open(config_path, "a") as fh:
            fh.write('\n[report]\nchecks = ["true"]\n')
        task = self.running_task()
        self.pass_report(task)
        self.agents(self.finished(f"task-{task}"))
        self.assertIn("report checks not run", self.prime_line(self.prime(), task))

    def test_prime_asks_no_remote(self):
        import run as runner
        board = types.SimpleNamespace(readonly=True, dirty=False)
        with unittest.mock.patch.object(runner, "ACTIVE_BOARD", board):
            for command in ("fetch", "ls-remote"):
                with self.assertRaises(runner.ReadOnlyWrite):
                    runner.outside(["git", "-C", self.root, command, "origin"])

    def test_an_abandoned_task_is_not_in_flight(self):
        gone = self.add_task("Gone", start=True, attempt=1, phase="running", abandoned="died")
        live = self.fx_running()
        out = self.prime()
        self.assertIn("## Tasks in flight (1)", out)
        self.assertNotIn(f"#{gone} ", out)
        self.assertIn(f"#{live} ", out)

    def test_each_section_is_there_in_order_and_the_session_is_recorded(self):
        tid = self.fx_open_ask()
        self.tg("add", "Which cache?", "--type", "decision", "--meta", "decider=operator")
        self.orders("1. Never push to main.\n")
        self.write_run_file("manager-orders.md", "1. Report in Chinese.\n")
        self.ok("record")
        out = self.prime()
        marks = [f"## Manager session of demo\n{self.SESSION}", "## Tasks in flight (1)", "## Open decisions (1)", "## Open asks (1)",
                 "## Last record", "## .agentic-team/standing-orders.md\n1. Never push to main.",
                 "## .agentic-team/manager-orders.md\n1. Report in Chinese."]
        at = [out.find(m) for m in marks]
        self.assertNotIn(-1, at, out)
        self.assertEqual(at, sorted(at))
        self.assertNotIn("Pull-request queue", out)  # local mode
        self.assertIn("Which cache?", out)
        self.assertIn(f"#{tid} ask #", out)
        self.assertIn("Which port?", out)
        self.assertRegex(out, r"## Last record\n.*\(\d+ minutes ago\)")
        with open(self.manager_session_file()) as fh:
            self.assertEqual(fh.read(), self.SESSION + "\n")

    def test_prime_names_the_session_it_replaced_and_leaves_the_file_without_a_variable(self):
        self.write_run_file("manager-session", "sess-old\n")
        env = {k: v for k, v in self.env.items() if k != "CLAUDE_CODE_SESSION_ID"}
        out = self.ok("prime", env=env).stdout
        self.assertIn("sess-old", out)
        self.assertNotIn("replaced Manager session", out)
        out = self.prime()
        self.assertIn(f"replaced Manager session sess-old; run `record --manager` in the Manager session to take it back", out)
        with open(self.manager_session_file()) as fh:
            self.assertEqual(fh.read(), self.SESSION + "\n")
        self.assertNotIn("replaced Manager session", self.prime())  # the same session again replaces nothing

    def test_the_next_hint_waits_for_a_decision_or_adoption(self):
        task = self.fx_gated()
        loose = self.fx_unmanaged()
        out = self.prime()
        self.assertRegex(self.prime_line(out, task), r"gated: PASS; waits for decision #\d+")
        self.assertRegex(self.prime_line(out, loose), r"unmanaged: .*next: run\.py adopt")

    def test_a_step_that_acts_or_needs_the_host_is_marked_and_nothing_is_called(self):
        self.pr_config()
        task = self.running_task(verify_mode="ci:CI", phase="reported", pushed="f" * 40)
        self.add_result(task, "PASS", "Head: " + "f" * 40 + "\n")
        self.agents(self.finished(f"task-{task}"))
        out = self.prime()
        self.assertIn("record acts here", self.prime_line(out, task))
        self.assertIn("next: run.py record", self.prime_line(out, task))
        for log in ("FAKE_GH_LOG", "FAKE_GLAB_LOG"):
            self.assertFalse(os.path.exists(self.env[log]), f"{log} was called")

    def test_long_orders_and_a_crowded_state_never_clamp_the_orders(self):
        for n in range(30):
            t = self.add_task(f"Task {n} " + "y" * 60, start=True, attempt=1, phase="reported", session=f"s-{n}")
            self.add_result(t, "BLOCKED", "Head: " + "b" * 40 + "\n")
            self.add_result(t, "OPEN", "Question: " + "q" * 190 + "\nBlocking: yes\n", kind="ask", by=f"task-{t}-1")
        for n in range(40):
            self.tg("add", f"Which choice number {n} " + "x" * 80, "--type", "decision", "--meta", "decider=operator")
        self.orders("s" * 50000)
        self.write_run_file("manager-orders.md", "m" * 50000)
        out = self.prime()
        self.assertLessEqual(len(out), 20000)
        for name in ("standing-orders.md", "manager-orders.md"):
            path = os.path.join(self.root, ".agentic-team", name)
            self.assertIn(f"(cut at 6000 characters; read {path} in full)", out)
        self.assertTrue(out.rstrip().endswith("in full)"))
        self.assertNotIn("s" * 6001, out)
        self.assertNotIn("m" * 6001, out)
        for head in ("## Tasks in flight", "## Open decisions", "## Open asks", "## Last record"):
            self.assertIn(head, out)
        self.assertRegex(out, r"\(\d+ more; run\.py status shows them\)")

    def test_short_orders_are_inlined_whole_and_missing_ones_say_none(self):
        self.orders("1. Short rule.\n")
        out = self.prime()
        self.assertNotIn("cut at", out)
        self.assertIn("1. Short rule.", out)
        self.assertIn("## .agentic-team/manager-orders.md\n(none)", out)

    def test_no_record_yet_and_no_tasks(self):
        out = self.prime()
        self.assertIn("## Tasks in flight (0)\nNone.", out)
        self.assertIn("never", out.split("## Last record")[1])

    def test_a_failing_taskgraph_still_prints_the_session_and_the_orders(self):
        failing = os.path.join(self.dir, "fail_tg.py")
        with open(failing, "w") as fh:
            fh.write("import sys\nsys.stderr.write('boom: database locked\\n')\nsys.exit(1)\n")
        self.orders("1. Keep this rule.\n")
        self.write_run_file("manager-orders.md", "1. And this one.\n")
        out = self.run_cmd("prime", tg=failing, env=self.prime_env())
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn(self.SESSION, out.stdout)
        self.assertIn("state unavailable: ", out.stdout)
        self.assertIn("boom: database locked", out.stdout)
        self.assertIn("1. Keep this rule.", out.stdout)
        self.assertIn("1. And this one.", out.stdout)

    def test_pr_mode_shows_the_queue_head_and_length_not_the_file(self):
        self.pr_config()
        self.write_run_file("pr-queue.md", "1. PR #7 task 3 \u2014 First (ready, pinned abc)\n2. PR #9 task 4 \u2014 Second (draft, pinned def)\n"
                            "## Notes\n3. not a request\nSecret note text\n")
        out = self.prime()
        self.assertIn("## Pull-request queue\nlength 2; head: PR #7 task 3 \u2014 First (ready, pinned abc)", out)
        self.assertNotIn("Secret note text", out)
        self.assertNotIn("PR #9", out)

    def test_pr_mode_without_a_queue_file(self):
        self.pr_config()
        self.assertIn("## Pull-request queue\nno queue file", self.prime())

    def test_prime_calls_no_code_host_for_a_closed_task_in_pr_mode(self):
        self.pr_config()
        task = self.running_task(phase="awaiting_merge", verdict="test-verified", verdict_ref="e" * 40, pr=5)
        self.assertFalse(os.path.exists(self.env["FAKE_GH"]))  # the fake host answers nothing: any call exits 1
        out = self.run_cmd("prime", env=self.prime_env())
        self.assertEqual(out.returncode, 0, out.stderr)
        for log in ("FAKE_GH_LOG", "FAKE_GLAB_LOG"):
            self.assertFalse(os.path.exists(self.env[log]), f"{log} was called")
        self.assertIn(f"#{task} ", out.stdout)

    def test_json_carries_the_text(self):
        out = json.loads(self.prime("--json"))
        self.assertEqual(out["session"], self.SESSION)
        self.assertIn("## Tasks in flight", out["text"])


class TransitionTest(unittest.TestCase):
    """#99: run.py changes the phase only through TRANSITIONS."""

    def test_the_table_names_known_phases(self):
        import run as runner
        for (before, event), after in lifecycle.TRANSITIONS.items():
            self.assertIn(before, (None,) + lifecycle.PHASES)
            self.assertIn(after, lifecycle.PHASES)
            if event.startswith("seen_"):
                self.assertEqual(event, f"seen_{after}")

    def test_a_pair_not_in_the_table_raises(self):
        import run as runner
        with self.assertRaisesRegex(runner.TransitionError, "#7 has no transition for event launch from phase merged"):
            runner.next_phase({"id": 7, "meta": {"phase": "merged"}}, "launch")
        with self.assertRaisesRegex(runner.TransitionError, "event died from phase verdict_failed"):
            runner.next_phase({"id": 7, "meta": {"phase": "verdict_failed"}}, "died")
        with self.assertRaises(runner.TransitionError):
            runner.next_phase({"id": 7, "meta": {}}, "no_such_event")

    def test_transitions_has_revise_row(self):
        import run as runner
        self.assertEqual(lifecycle.TRANSITIONS[("verdict_failed", "revise")], "running")
        self.assertEqual([key for key in lifecycle.TRANSITIONS if key[1] == "revise"], [("verdict_failed", "revise")])

    def test_no_phase_is_none(self):
        import run as runner
        self.assertEqual(runner.next_phase({"id": 7}, "launch"), "running")
        self.assertEqual(runner.next_phase({"id": 7, "meta": {}}, "seen_awaiting_merge"), "awaiting_merge")  # backfill
        self.assertEqual(runner.next_phase({"id": 7, "meta": {"phase": "odd"}}, "launch"), "running")
        with self.assertRaises(runner.TransitionError):
            runner.next_phase({"id": 7, "meta": {"phase": "odd"}}, "seen_odd")

    def test_transition_writes_the_phase_with_its_meta_in_one_edit(self):
        import run as runner
        edits = []
        fake = types.SimpleNamespace(set_meta=lambda task, **meta: (edits.append(meta), task["meta"].update(meta)))
        task = {"id": 7, "meta": {"phase": "awaiting_merge"}}
        runner.transition(fake, task, "merged", merged_at="t", merged_by="operator")
        runner.transition(fake, task, "merged")  # the phase stays and there is no meta: nothing is written
        self.assertEqual(edits, [{"merged_at": "t", "merged_by": "operator", "phase": "merged"}])
        with self.assertRaises(runner.TransitionError):
            runner.transition(fake, task, "launch")
        self.assertEqual(len(edits), 1)

    def test_every_phase_write_takes_its_value_from_the_table(self):
        import ast
        with open(os.path.join(os.path.dirname(RUN), "run.py")) as fh:
            tree = ast.parse(fh.read())

        def from_table(node):
            return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "next_phase"

        bad = []
        for fn in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
            names = set()  # the local names that hold a next_phase result
            for node in ast.walk(fn):
                if isinstance(node, ast.Assign) and len(node.targets) == 1:
                    target, value = node.targets[0], node.value
                    pairs = (zip(target.elts, value.elts) if isinstance(target, ast.Tuple) and isinstance(value, ast.Tuple)
                             else [(target, value)])
                    names |= {t.id for t, v in pairs if isinstance(t, ast.Name) and from_table(v)}
            for node in ast.walk(fn):
                values = []
                if isinstance(node, ast.Call):
                    values += [k.value for k in node.keywords if k.arg == "phase"]
                    if isinstance(node.func, ast.Name) and node.func.id == "meta_arg" and \
                            isinstance(node.args[0], ast.Constant) and node.args[0].value == "phase":
                        values.append(node.args[1])
                elif isinstance(node, ast.Dict):
                    values += [v for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant) and k.value == "phase"]
                elif isinstance(node, ast.Assign):
                    if any(isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) and t.slice.value == "phase"
                           for t in node.targets):
                        values.append(node.value)
                bad += [f"{fn.name}:{v.lineno}" for v in values
                        if not (from_table(v) or isinstance(v, ast.Name) and v.id in names)]
        self.assertEqual(bad, [])

    def test_the_table_has_the_edges_of_the_model(self):
        """model/phase-edges.json holds the steps between phases of Lifecycle.tla (phase-view.mjs, written by
        phase-edges.mjs from TLC's graph; NOTES.md, "The phase edges"). TRANSITIONS has the same edges, apart from
        model/phase-edges-exclusions.json, and each exclusion explains at least one edge. No TLC is run here."""
        import fnmatch
        import run as runner
        model_dir = os.path.join(os.path.dirname(HERE), "model")
        with open(os.path.join(model_dir, "phase-edges.json")) as fh:
            fixture = json.load(fh)["edges"]
        with open(os.path.join(model_dir, "phase-edges-exclusions.json")) as fh:
            exclusions = json.load(fh)

        def name(phase):
            return "none" if phase is None else phase

        code = {(name(before), event, after) for (before, event), after in lifecycle.TRANSITIONS.items()}
        model = set()
        for before, events, after in fixture:
            self.assertIn(before, ("none",) + lifecycle.PHASES)
            self.assertIn(after, lifecycle.PHASES)
            self.assertNotEqual(before, after)  # the view drops a step that keeps the phase
            # One model step that run.py makes in two writes has both events: the first goes through the table
            phase, steps = before, events.split(", ")
            for i, event in enumerate(steps):
                to = after if i == len(steps) - 1 else name(lifecycle.TRANSITIONS.get((None if phase == "none" else phase, event), "?"))
                model.add((phase, event, to))
                phase = to

        def explain(edges, entries):
            """(edges no entry explains, entries that explain none); the first entry that matches an edge explains it."""
            used = [0] * len(entries)
            unexplained = []
            for edge in sorted(edges):
                hit = next((i for i, x in enumerate(entries)
                            if all(fnmatch.fnmatchcase(part, pattern) for part, pattern in zip(edge, x["edge"]))), None)
                if hit is None:
                    unexplained.append(edge)
                else:
                    used[hit] += 1
            return unexplained, [x["edge"] for x, n in zip(entries, used) if not n]

        for side in ("code", "model"):
            for x in exclusions[side]:
                self.assertEqual((len(x["edge"]), bool(x["why"].strip())), (3, True), x)
        self.assertEqual(explain(code - model, exclusions["code"]), ([], []))
        self.assertEqual(explain(model - code, exclusions["model"]), ([], []))


class SafeRetryTest(Base):
    """C2: a command that stops halfway and runs again has the effect of one run."""

    def crash_launch(self, task, attempt=1, **row):
        """`launch` dies right after `claude --bg` started the session (its row is in the list)."""
        started = self.row("task-1", attempt, startedAt="at-spawn", **row)
        out = self.run_cmd("launch", str(task), env=dict(self.env, FAKE_CLAUDE_BG_ROW=json.dumps(started),
                                                         FAKE_CLAUDE_BG_KILLS_CALLER="1"))
        self.assertEqual(out.returncode, -signal.SIGKILL, out.stderr)
        with open(self.env["FAKE_CLAUDE_AGENTS"]) as fh:
            return json.load(fh)[0]  # the row as the fake stamped it

    def retry_ready(self, status="ISSUES"):
        task = self.add_task()
        self.ok("launch", str(task))
        wt = self.wt_path("task-1")
        head = self.wt_commit(wt)
        self.agents(self.finished("task-1"))
        self.add_result(task, status, f"Task: 1\nStatus: {status}\nBranch: worktree-task-1\nHead: {head}\n")
        return task

    def test_l1_a_crash_on_attempt_one_keeps_model_role_and_cause(self):
        task = self.add_task()
        self.crash_launch(task)
        meta = self.meta(task)
        self.assertEqual((self.status_of(task), meta["launching"]["attempt"]), ("open", 1))
        self.assertNotIn("attempt", meta)
        self.assertEqual(meta["launching"]["entry"], {k: v for k, v in self.launched(task, 1).items() if k != "id"})
        events = self.events("launch", str(task))
        self.assertIn("adopted session sess-task-1-1", self.one(events, "launched")["detail"])
        meta = self.meta(task)
        self.assertNotIn("launching", meta)
        self.assertEqual((self.status_of(task), meta["attempt"], meta["session"], meta["phase"]), ("in_progress", 1, "task-1-1", "running"))
        self.assertEqual(meta["sessions"], [self.launched(task, 1)])
        self.assertEqual(len(self.calls("--bg")), 1)  # no second worker
        self.assertEqual(self.calls("stop"), [])

    def test_l2_a_crash_on_attempt_two_with_a_busy_worker_records_attempt_two(self):
        task = self.retry_ready()
        self.crash_launch(task, 2)
        self.assertEqual(self.meta(task)["attempt"], 1)
        self.ok("launch", str(task))
        meta = self.meta(task)
        self.assertEqual((meta["attempt"], meta["session"], "launching" in meta), (2, "task-1-2", False))
        self.assertEqual(meta["sessions"], [self.launched(task, 1), self.launched(task, 2, cause="retry-issues")])
        self.assertEqual(len(self.calls("--bg")), 2)
        self.assertEqual(self.calls("stop"), [])

    def test_l3_an_idle_adopted_worker_is_not_stopped(self):
        task = self.retry_ready()
        self.crash_launch(task, 2, status="idle", state="blocked")
        self.ok("launch", str(task))
        self.assertEqual(self.meta(task)["attempt"], 2)
        self.assertEqual(self.calls("stop"), [])
        self.assertEqual(len(self.calls("--bg")), 2)

    def test_l4_a_mark_older_than_a_minute_with_no_row_launches_once(self):
        task = self.retry_ready()
        self.crash_launch(task, 2)
        self.agents()  # the session never started
        self.age_launching(task, 120)
        before = len(self.calls("--bg"))
        events = self.events("launch", str(task))
        reset = self.one(events, "launch-reset")
        self.assertIn("an earlier launch left no session", reset["detail"])
        self.assertEqual(reset["next"], f"unless this command starts it again: run.py launch {task}")
        self.assertEqual(len(self.calls("--bg")), before + 1)
        meta = self.meta(task)
        self.assertEqual((meta["attempt"], "launching" in meta), (2, False))

    def test_l5_a_mark_younger_than_a_minute_with_no_row_refuses(self):
        task = self.retry_ready()
        self.crash_launch(task, 2)
        self.agents()
        before = len(self.calls("--bg"))
        out = self.run_cmd("launch", str(task))
        self.assertEqual(out.returncode, 2)
        self.assertIn("launch in progress or just crashed; retry in a minute", out.stderr)
        self.assertEqual(len(self.calls("--bg")), before)
        self.assertIn("launching", self.meta(task))

    # --- settle: every command finishes or clears a launch that stopped halfway, then does its own work

    def sh(self, *args, rc=0, **env):
        out = self.run_cmd(*args, env=dict(self.env, FAKE_CLAUDE_STOP_STOPS_ROW="1", **env))
        self.assertEqual(out.returncode, rc, f"{args}: {out.stdout}{out.stderr}")
        return out

    def unsettled(self, case):
        """A retry (attempt 2 after ISSUES) that died in the launch, in one of the settle cases."""
        task = self.retry_ready()
        started = self.crash_launch(task, 2)
        earlier = self.finished("task-1")
        if case == "results":
            self.add_result(task, "PASS", f"Task: 1\nStatus: PASS\nHead: {SHA_A}\n", attempt=2, by=f"task-{task}-2")
        if case == "several":
            self.agents(earlier, dict(started, name="renamed"), dict(started, id="human1", name="peek", status="idle"))
        elif case != "one":
            self.agents(earlier)
        if case == "unreadable":
            self.tg("edit", str(task), "--meta", 'launching="broken"')
        if case == "old":
            self.age_launching(task, 120)
        return task

    COMMANDS = {"launch": ["launch"], "stop": ["stop"], "drop": ["drop", "--why", "x"], "record": ["record"]}

    def test_every_command_settles_a_launch_that_stopped_halfway(self):
        for case in ("one", "results", "several", "young", "old", "unreadable"):
            for name, argv in self.COMMANDS.items():
                with self.subTest(case=case, command=name):
                    self.fresh()
                    task = self.unsettled(case)
                    spawned = len(self.calls("--bg"))
                    args = [argv[0], *([] if name == "record" else [str(task)]), *argv[1:]]
                    held = case in ("several", "young")
                    # stop needs a live session: with none to stop it refuses, after the settle
                    rc = 2 if (held and name != "record") or (name == "stop" and case != "one") else 0
                    out = self.sh(*args, rc=rc)
                    meta = self.meta(task)
                    self.assertEqual("launching" in meta, held, out.stdout + out.stderr)
                    if held:
                        self.assertEqual((meta["attempt"], self.calls("stop"), len(self.calls("--bg"))), (1, [], spawned))
                        self.assertIn("human1" if case == "several" else "retry in a minute", out.stdout + out.stderr)
                        continue
                    settled = case in ("one", "results")
                    relaunched = name == "launch" and not settled
                    self.assertEqual(meta["attempt"], 2 if settled or relaunched else 1)
                    self.assertEqual(len(self.calls("--bg")), spawned + relaunched)
                    self.assertEqual(["stop", "sess-task-1-2"] in self.calls("stop"), case == "one" and name in ("stop", "drop"))
                    if name == "drop":
                        self.assertEqual(self.status_of(task), "dropped")

    def test_stop_and_drop_stop_the_worker_of_a_first_launch_that_died(self):
        for argv in (["stop"], ["drop", "--why", "x"]):
            with self.subTest(argv[0]):
                self.fresh()
                task = self.add_task()
                self.crash_launch(task)
                self.sh(argv[0], str(task), *argv[1:])
                self.assertIn(["stop", "sess-task-1-1"], self.calls("stop"))
                self.assertNotIn("launching", self.meta(task))

    def test_record_leaves_a_task_alone_while_its_launch_runs(self):
        task = self.add_task()
        self.crash_launch(task)
        import mailbox as mbx
        with mbx.locked(os.path.join(self.root, ".agentic-team", "locks", f"task-{task}.lock")):
            out = self.run_cmd("--json", "record", env=dict(self.env, AGENTIC_TEAM_LOCK_SECONDS="0.2"))
        self.assertIn("another command holds this task", out.stdout, out.stderr)
        self.assertIn("launching", self.meta(task))

    def test_record_settles_an_open_task(self):
        task = self.add_task()
        self.crash_launch(task)
        events = self.events("record")
        self.assertIn("adopted session sess-task-1-1", self.one(events, "launched")["detail"])
        self.assertEqual((self.status_of(task), self.meta(task)["attempt"]), ("in_progress", 1))
        self.assertEqual(self.calls("stop"), [])

    def test_a_first_attempt_with_no_session_removes_its_clean_leftover_and_relaunches(self):
        for left in ("clean", "dirty", "moved"):
            with self.subTest(left):
                self.fresh()
                task = self.add_task()
                self.crash_launch(task)
                self.agents()
                self.age_launching(task, 120)
                if left == "dirty":
                    self.touch(self.wt_path("task-1"), "left.txt")
                elif left == "moved":
                    self.wt_commit(self.wt_path("task-1"))
                out = self.run_cmd("launch", str(task))
                self.assertEqual(out.returncode, 0 if left == "clean" else 2, out.stderr)
                if left == "clean":
                    self.assertEqual((self.meta(task)["attempt"], len(self.calls("--bg"))), (1, 2))
                else:
                    self.assertIn(".claude/worktrees/task-1", out.stderr)
                    self.assertIn("worktree-task-1", out.stderr)
                    self.assertTrue(os.path.isdir(self.wt_path("task-1")))
                    self.assertEqual(len(self.calls("--bg")), 1)

    def test_prime_leaves_the_leftover_of_a_dead_launch(self):
        task = self.add_task()
        self.crash_launch(task)
        self.agents()
        self.age_launching(task, 120)
        self.ok("prime")
        self.assertTrue(os.path.isdir(self.wt_path("task-1")))
        self.assertIn("launching", self.meta(task))

    def test_adopt_settles_the_mark_first(self):
        task = self.add_task()
        self.crash_launch(task)
        self.agents()
        self.age_launching(task, 120)
        self.feature_branch()
        self.sh("adopt", str(task), "--branch", "feature", "--head", self.git("rev-parse", "feature"))
        self.assertNotIn("launching", self.meta(task))

    def test_a_rerun_says_which_new_flags_it_ignores(self):
        task = self.retry_ready()
        self.crash_launch(task, 2)
        events = self.events("launch", str(task), "--model", "opus", "--tier", "judgement", "--attempt", "5")
        said = " ".join(e["detail"] for e in events)
        for flag in ("--model opus", "--tier judgement", "--attempt 5"):
            self.assertIn(flag, said)
        self.assertEqual(self.meta(task)["attempt"], 2)

    def test_a_failed_first_start_keeps_everything_while_the_session_list_cannot_be_read(self):
        task = self.add_task()
        self.agents()
        out = self.run_cmd("launch", str(task), env=dict(self.env, FAKE_CLAUDE_BG_ERROR="no luck", FAKE_CLAUDE_BG_BREAKS_AGENTS="1"))
        self.assertEqual(out.returncode, 1)
        self.assertIn("cannot tell whether a session uses it", out.stderr)
        self.assertTrue(os.path.isdir(os.path.join(self.root, ".claude", "worktrees", f"task-{task}")))
        self.assertTrue(self.meta(task)["launching"]["failed"])
        self.age_launching(task, 120)
        self.assertNotEqual(self.run_cmd("launch", str(task)).returncode, 0)
        self.assertIn("launching", self.meta(task))  # still no evidence, so nothing was started
        self.agents()
        self.sh("launch", str(task))
        self.assertEqual(self.meta(task)["attempt"], 1)

    def test_record_holds_a_task_whose_settle_failed(self):
        task = self.retry_ready("PASS")
        mark = {"attempt": 1, "at": "2026-12-01T00:00:00Z", "event": "verify", "keep": [], "unset": [], "seen": [],
                "entry": {"kind": "verify", "attempt": 1, "name": f"verify-{task}-1", "worktree": f"verify-{task}-1"}}
        self.tg("edit", str(task), "--meta", "launching=" + json.dumps(mark), "phase=merged")  # no `verify` from this phase
        self.add_result(task, "PASS", "Verdict: artifact-verified\n", kind="verify", by=f"verify-{task}-1")
        rows = self.results(task)
        self.unlisted_pairs = [("merged", "verify", None)]  # the step that the table refuses
        out = self.run_cmd("--json", "record")
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertEqual([e["event"] for e in json.loads(out.stdout) if e.get("task") == task], ["transition-error"])
        self.assertEqual((self.results(task), self.calls("stop")), (rows, []))
        self.assertIn("launching", self.meta(task))

    def test_record_holds_a_task_when_the_store_fails_inside_the_settle(self):
        task = self.add_task()
        self.crash_launch(task)
        path = os.path.join(self.root, "failing_tg.py")
        with open(path, "w") as fh:
            fh.write("#!/usr/bin/env python3\nimport os, sys\nif 'apply' in sys.argv:\n    sys.exit('store is down')\n"
                     f"os.execv(sys.executable, [sys.executable, {TG!r}, *sys.argv[1:]])\n")
        out = self.run_cmd("record", tg=path)
        self.assertIn("store is down", out.stdout + out.stderr)
        self.assertEqual((self.status_of(task), "launching" in self.meta(task), self.calls("stop")), ("open", True, []))

    def test_an_ended_row_or_another_name_does_not_make_a_launch_ambiguous(self):
        for other in ("ended", "named"):
            with self.subTest(other):
                self.fresh()
                task = self.add_task()
                started = dict(self.crash_launch(task), name=f"task-{task}-1")
                extra = dict(started, id="human1", name="peek", status="idle")
                if other == "ended":
                    extra = self.finished("task-1", id="human1", startedAt=started["startedAt"], name=started["name"])
                self.agents(started, extra)
                self.sh("record")
                self.assertEqual(self.meta(task)["sessions"][-1]["id"], started["id"])

    def test_a_rerun_of_another_kind_says_what_it_ignores(self):
        task = self.retry_ready("PASS")
        out = self.run_cmd("verify", str(task), env=dict(self.env, FAKE_CLAUDE_BG_KILLS_CALLER="1",
            FAKE_CLAUDE_BG_ROW=json.dumps(dict(self.row("task-1", 1, startedAt="at-spawn", name="renamed"), id="v1"))))
        self.assertEqual(out.returncode, -signal.SIGKILL, out.stderr)
        events = self.events("verify", str(task), "--again")
        self.assertIn("ignored --again", " ".join(e["detail"] for e in events))

    def test_a_verify_that_died_after_the_spawn_is_recorded_and_no_second_verifier_starts(self):
        for seat in ("own", "task"):
            with self.subTest(seat=seat):
                self.fresh()
                with open(os.path.join(self.root, ".agentic-team.toml"), "a") as fh:
                    fh.write(f'\n[verify]\nseat = "{seat}"\n')
                task = self.retry_ready("PASS")
                folder = f"task-{task}" if seat == "task" else f"verify-{task}-1"
                # in the task folder the CLI may rename the row: only the mark says it is the verifier
                started = dict(self.row(folder, 1, startedAt="at-spawn", name="renamed"), id="v1")
                before = len(self.calls("--bg"))
                out = self.run_cmd("verify", str(task), env=dict(self.env, FAKE_CLAUDE_BG_ROW=json.dumps(started),
                                                                  FAKE_CLAUDE_BG_KILLS_CALLER="1"))
                self.assertEqual(out.returncode, -signal.SIGKILL, out.stderr)
                with open(self.env["FAKE_CLAUDE_AGENTS"]) as fh:
                    self.agents(self.finished("task-1"), *json.load(fh))  # the row as the fake stamped it
                self.sh("verify", str(task))
                meta = self.meta(task)
                self.assertEqual(len(self.calls("--bg")), before + 1)
                self.assertEqual([(e["id"], e["kind"]) for e in meta["sessions"]][-1], ("v1", "verify"))
                self.assertEqual((meta["phase"], "launching" in meta), ("verifying", False))


if __name__ == "__main__":
    unittest.main()
