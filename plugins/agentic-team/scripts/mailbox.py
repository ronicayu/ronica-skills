#!/usr/bin/env python3
"""The worker's side of the Agentic Team mailbox, and the row helpers that run.py shares.

Usage:
    mailbox.py --ctx FILE checkin       a SessionStart hook: write the session's socket address (stdin: hook input)
    mailbox.py --ctx FILE ask --file Q  check a question and file it as an `ask` row
    mailbox.py --ctx FILE inbox         print the messages of the Manager that wait for this task and attempt
    mailbox.py --ctx FILE ack ID --action TEXT [--action TEXT ...]
                                        file the `ack` row of a message; a `finding` steer takes one
                                        `--action "F<n>: <what you will change>"` per finding
    mailbox.py --ctx FILE report --status S --body-file F
                                        file the worker's report; refused while a steer has no ack
    mailbox.py file-verify --tg T --db D --project N --task ID --attempt N --by NAME --status S --body-file F
                                        [--run-dir DIR]
                                        file a verifier's report, with no context file
    mailbox.py hook --flag FILE [--match PREFIX]
                                        a PostToolUse hook: print the flag file's pointer line, if the file exists
                                        and the line starts with PREFIX (this task and attempt)

A worker or verifier report is filed with its `Summary:` text as the issue comment's summary; a long ask is filed
with a short summary that is built from its text (report_summary.py).

Every message is a Taskgraph result row (kind ask, answer, steer or ack); the row id is the message id. A doorbell
(a line posted to a socket, or the hook's pointer) only wakes the receiver: it carries no instructions. The receiver
acts on the rows that `inbox` prints, and only on those: rows by `manager` or `operator` whose id run.py listed in the
task's `mailbox` meta. `--ctx` names the JSON file that run.py wrote for the attempt (python, tg.py, database,
project, task, attempt, session name, ask cap, SCOPE, folders). `hook` reads no context and no Taskgraph. The worker
never messages the Manager itself. When it files a report or an ask and no `run.py wait` runs (`wait.pid` in the run
directory names no live process), this script posts one line to the Manager's inbox socket (`manager.addr`), so an
idle Manager runs `record`; a failed post is silent. While a `wait` runs, it reports the row and nothing is posted.

Exit codes: 0 done; 1 a tool failed (tg); 2 refused, the message names the fix. Stdlib only.
"""

import contextlib
import json
import os
import sys

ASK, ANSWER, STEER, ACK = "ask", "answer", "steer", "ack"
SENDERS = ("manager", "operator")  # the authors whose answer and steer rows a worker acts on
LABELS = ("Question", "Options", "Default", "Blocking", "Why", "Re", "Answer", "Source", "Steer", "Kind", "Action")
SOCKET_TIMEOUT = 5  # seconds for one post
WAIT_PID = "wait.pid"  # in the run directory: locked (flock) by a running `run.py wait` of the Manager's session
MANAGER_ADDR = "manager.addr"  # in the run directory: the Manager's inbox socket
FILED_DOORBELL = "agentic-team: task {task} attempt {attempt} {kind} filed {status}; run record"  # the line a worker or verifier posts
DECISION_DOORBELL = "agentic-team: decision #{id} has answer #{row}. Run: {record}"  # the line `run.py decide` posts to the Manager


class Fail(Exception):
    """`code` is the exit code, `message` goes to stderr."""

    def __init__(self, message, code=2):
        super().__init__(message)
        self.code = code


class Busy(Fail):
    """Another process holds the lock."""


# ------------------------------------------------------------ the row helpers (run.py imports these)

def field_line(body, name):
    """The rest of the `<name>:` line of a message body, stripped; "" when the line is missing."""
    import re
    match = re.search(rf"(?m)^{re.escape(name)}:[ \t]*(.*)$", body or "")
    return match.group(1).strip() if match else ""


def field_text(body, name):
    """The text of a `<name>:` field: the rest of its line and the lines up to the next message label."""
    import re
    match = re.search(rf"(?m)^{re.escape(name)}:[ \t]*(.*)$", body or "")
    if not match:
        return ""
    rest = body[match.end():]
    following = re.search(r"(?m)^(%s):" % "|".join(LABELS), rest)
    return (match.group(1) + (rest[:following.start()] if following else rest)).strip()


def ref_of(body):
    """The message id of the `Re: #<id>` line of an answer or an ack, else None."""
    import re
    match = re.match(r"#?(\d+)", field_line(body, "Re"))
    return int(match.group(1)) if match else None


def ask_problems(text):
    """Problems of a question file, one text each. Question and Default must say something; Blocking, when given,
    is yes or no."""
    found = []
    if not field_line(text, "Question"):
        found.append("no `Question:` line with the question on it")
    if not field_line(text, "Default"):
        found.append("no `Default:` line: say what you will do if no answer comes")
    blocking = field_line(text, "Blocking").lower()
    if blocking and blocking not in ("yes", "no"):
        found.append("`Blocking:` must be yes or no")
    return found


def ask_blocking(body):
    """True unless the ask says `Blocking: no`."""
    return field_line(body, "Blocking").lower() != "no"


def ask_question(body):
    return field_line(body, "Question") or "(no question)"


def listed_ids(meta):
    """The ids of the answer and steer rows that run.py filed: the keys of the task's `mailbox` meta."""
    table = (meta or {}).get("mailbox")
    found = set()
    for key, entry in (table.items() if isinstance(table, dict) else ()):
        if key.isdigit() and isinstance(entry, dict) and entry.get("kind") in (ANSWER, STEER):
            found.add(int(key))
    return found


def finding_ids(body):
    """The finding ids (`F1`, `F2`, ..., and `P0`, the premise to test first) of a body's `F<n>: <text>` lines, in order: the findings of a `finding` steer,
    or the findings that an ack answers. A line with no text after the colon names nothing."""
    import re
    return [m.group(1) for m in re.finditer(r"(?m)^(P0|F[1-9][0-9]*):[ \t]*\S", body or "")]


def is_finding_steer(row):
    return row.get("kind") == STEER and field_line(row.get("body"), "Kind") == "finding"


def missing_findings(steer, ack):
    """The finding ids of a `finding` steer that an ack does not name; [] for any other message."""
    named = set(finding_ids(ack.get("body"))) if ack else set()
    return [f for f in finding_ids(steer.get("body")) if f not in named] if is_finding_steer(steer) else []


def acked_ids(rows, attempt):
    """The ids that an ack row of the attempt names. An ack of a `finding` steer counts only when it names every
    finding of the steer, one `F<n>: <action>` line each."""
    steers = {r["id"]: r for r in rows if is_finding_steer(r)}
    found = set()
    for r in rows:
        ref = ref_of(r.get("body")) if r.get("kind") == ACK and r.get("attempt") == attempt else None
        if ref is not None and not (ref in steers and missing_findings(steers[ref], r)):
            found.add(ref)
    return found


def action_prompt(finding_id):
    """The text after the id in an `--action` example: a premise is tested, a finding is changed."""
    return "<how you will test the premise>" if finding_id == "P0" else "<what you will change>"


def ack_action(body):
    """The `Action:` line of an ack, followed by its `P0: <action>` and `F<n>: <action>` lines (the ack of a `finding` steer), on one line."""
    import re
    lines = [field_line(body, "Action")] + [m.group(0).strip() for m in re.finditer(r"(?m)^(?:P0|F[1-9][0-9]*):[ \t]*\S.*$", body or "")]
    return "; ".join(line for line in lines if line)


def unacked_text(steer, rows):
    """`steer #<id> has no ack`, and for a `finding` steer the findings that the newest ack of it leaves out."""
    if not (is_finding_steer(steer) and finding_ids(steer["body"])):
        return f"steer #{steer['id']} has no ack"
    acks = [r for r in rows if r.get("kind") == ACK and ref_of(r.get("body")) == steer["id"]]
    missing = missing_findings(steer, acks[-1] if acks else None)
    return (f"steer #{steer['id']} has no ack that names each of its findings (missing: {', '.join(missing)}; one "
            "`--action \"F<n>: <what you will change>\"` per finding)")


def settled_ids(rows, attempt):
    """The answers that a newer answer to the same ask settles: when the newest answer to an ask is acked, each
    older answer to it needs no ack (a supersede)."""
    newest = {}
    for r in rows:
        if r.get("kind") == ANSWER and r.get("attempt") == attempt and ref_of(r.get("body")) is not None:
            newest[ref_of(r["body"])] = max(newest.get(ref_of(r["body"]), 0), r["id"])
    acked = acked_ids(rows, attempt)
    return {r["id"] for r in rows if r.get("kind") == ANSWER and r.get("attempt") == attempt
            and ref_of(r.get("body")) in newest and r["id"] < newest[ref_of(r["body"])] and newest[ref_of(r["body"])] in acked}


def open_messages(rows, meta, attempt, listed=None):
    """Every answer and steer row of the attempt that a worker still has to read and ack: by the Manager or the
    operator, listed in the `mailbox` meta, with no ack, and not settled by a newer answer. Not "the rows after the
    last ack": a row filed between an inbox and an ack prints again. `listed` replaces the meta's list (run.py reads the
    thread of an earlier attempt from the rows alone, once its meta entries are gone)."""
    listed = listed_ids(meta) if listed is None else listed
    done = acked_ids(rows, attempt) | settled_ids(rows, attempt)
    return [r for r in rows if r.get("kind") in (ANSWER, STEER) and r.get("attempt") == attempt
            and r.get("author") in SENDERS and r["id"] in listed and r["id"] not in done]


def tg_json(ctx, *args, input=None):
    """One tg call under the task's project, parsed. A failure is Fail with exit code 1."""
    import subprocess
    cmd = [ctx["python"], ctx["tg"], "--db", ctx["db"], "--project", ctx["project"], "--json", *args]
    try:
        out = subprocess.run(cmd, input=input, capture_output=True, text=True)
    except OSError as exc:
        raise Fail(f"cannot run tg: {exc.strerror}", 1)
    if out.returncode != 0:
        raise Fail(f"tg {' '.join(args[:2])} failed: {out.stderr.strip()}", 1)
    return json.loads(out.stdout or "null")


def summary_args(ctx, kind, status, body):
    """The `tg result add` option for the row's short summary, or nothing. """
    from report_summary import summarize
    summary = summarize(kind, status, body)
    return [f"--summary={summary}"] if summary else []


def digest(text):
    import hashlib
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:12]


def key_part(value):
    """A piece of a result key: Taskgraph allows letters, digits and `: . _ -` only."""
    import re
    return re.sub(r"[^A-Za-z0-9._-]", "_", str(value))[:40] or "none"


def report_key(kind, task, attempt, revision, status, by, body):
    """The result key of a worker report or verifier verdict: `{kind}:{task}:a{attempt}:r{revision}:{status}:{head}:{hash}`,
    where head is the report's `Head:` line and the hash is of the author and the body. The same session filing the same
    report again is one row. An edited body, another status, or a second verifier with the same verdict is a new one."""
    return (f"{kind}:{task}:a{attempt}:r{int(revision or 0)}:{key_part(status)}:{key_part(field_line(body, 'Head') or 'none')}:"
            f"{digest(f'{by}{chr(10)}{body}')}")


def ask_key(task, attempt, rows, body):
    """The result key of an ask, from the attempt's result `rows`: the hash is of the whole body, and n counts the answered
    asks with that body, so that the same question asked again after its answer is a new ask."""
    mine = digest(body.strip())
    answered = {ref_of(r.get("body")) for r in rows if r.get("kind") == ANSWER and r.get("attempt") == attempt}
    count = sum(1 for r in rows if r.get("kind") == ASK and r.get("attempt") == attempt and r["id"] in answered
                and digest((r.get("body") or "").strip()) == mine)
    return f"ask:{task}:a{attempt}:n{count}:{mine}"


def read_ctx(path):
    try:
        with open(path, encoding="utf-8") as fh:
            ctx = json.load(fh)
    except (OSError, ValueError) as exc:
        raise Fail(f"cannot read the mailbox context {path}: {getattr(exc, 'strerror', None) or exc}", 1)
    for key in ("python", "tg", "db", "project", "task", "attempt", "by"):
        if key not in ctx:
            raise Fail(f"the mailbox context {path} has no {key}", 1)
    return ctx


def unacked_steers(ctx):
    """(the steer rows of the context's attempt that have no ack, every result row of the task). Raises Fail when
    Taskgraph cannot be read."""
    task = ctx["task"]
    rows = tg_json(ctx, "result", "ls", str(task)) or []
    meta = (tg_json(ctx, "show", str(task)) or {}).get("meta") or {}
    return [r for r in open_messages(rows, meta, ctx["attempt"]) if r["kind"] == STEER], rows


def lock_seconds(default):
    """How long a lock wait may last: AGENTIC_TEAM_LOCK_SECONDS (a number, for tests and unusual hosts), else `default`."""
    try:
        return float(os.environ["AGENTIC_TEAM_LOCK_SECONDS"])
    except (KeyError, ValueError):
        return default


@contextlib.contextmanager
def locked(path, seconds=None):
    """Hold a lock file (flock) for the block. run.py takes the task's lock around the commands that change the task, so
    a report cannot be filed between a steer and its delivery; it takes a short lock of its own around the
    stopped-sessions file. Waits at most `seconds` (default 120; Bash's own limit for a command is 120). A lock that
    cannot be opened is a Fail, not a traceback."""
    import fcntl
    import time
    seconds = lock_seconds(120) if seconds is None else seconds
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fh = open(path, "a+")
    except OSError as exc:
        raise Fail(f"cannot open the lock file {path}: {exc.strerror or exc}", 1)
    with fh:
        end = time.monotonic() + seconds
        while True:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= end:
                    raise Busy(f"another run.py or mailbox.py holds {path}; try again in a moment", 1)
                time.sleep(0.1)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


# ------------------------------------------------------------------------------------------- the socket

def post_line(path, line, token=None):
    """Post one user message to a session's inbox socket: (True, "") or (False, why). The socket accepts one JSON
    line, after an optional auth line. A post that succeeds proves nothing about delivery."""
    import socket
    payload = (json.dumps({"type": "auth", "token": token}) + "\n" if token else "")
    payload += json.dumps({"type": "user", "message": {"role": "user", "content": line}}) + "\n"
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.settimeout(SOCKET_TIMEOUT)
        sock.connect(path)
        sock.sendall(payload.encode("utf-8"))
        sock.shutdown(socket.SHUT_WR)
    except OSError as exc:
        return False, f"{exc.strerror or exc} ({path})"
    finally:
        sock.close()
    return True, ""


def wait_running(run_dir):
    """True when another process holds the lock on `wait.pid` in the run directory: a `run.py wait` of the Manager's
    session runs. The kernel drops the lock when that process ends in any way, so a killed wait leaves no false
    marker. A missing file, or a lock nobody holds, is no wait (the lock taken to test is released at once)."""
    import fcntl
    try:
        fd = os.open(os.path.join(run_dir, WAIT_PID), os.O_RDONLY)
    except OSError:
        return False
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        except OSError:
            return False
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)


def ring_filed(run_dir, task, attempt, kind, status):
    """After a row is filed: post one line to the Manager's inbox socket when no `wait` runs. Silent on every failure:
    the next `record` reads all rows."""
    try:
        if not run_dir or wait_running(run_dir):
            return False
        addr = read_addr(os.path.join(run_dir, MANAGER_ADDR))
        path = addr.get("socket") if addr else None
        if not (isinstance(path, str) and path.startswith("/")):
            return False
        line = FILED_DOORBELL.format(task=task, attempt=attempt, kind=kind, status=status)
        return post_line(path, line, addr.get("token"))[0]
    except Exception:
        return False


def read_addr(path):
    """The JSON object in an address file (written by `checkin`, or by run.py for the Manager), else None."""
    try:
        with open(path, encoding="utf-8") as fh:
            found = json.load(fh)
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def write_addr(path, socket_path, session_id=None, token=None, at=None):
    """Write an address file, mode 0600, in one step."""
    import time
    data = {"socket": socket_path, "session_id": session_id, "at": time.time() if at is None else at}
    if token:
        data["token"] = token
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = f"{path}.{os.getpid()}.tmp"
    with open(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(temp, path)


# ------------------------------------------------------------------------------------------- commands

def cmd_hook(argv):
    """The PostToolUse hook. It runs after every tool call, so it imports nothing and does one read. The flag file is
    of one attempt; with --match it also checks that the pointer line is for this task and attempt."""
    def option(name):
        return argv[argv.index(name) + 1] if name in argv and argv.index(name) + 1 < len(argv) else None
    try:
        with open(option("--flag"), encoding="utf-8") as fh:
            text = fh.read().strip()
    except (OSError, TypeError):
        return 0
    if text and text.startswith(option("--match") or ""):
        sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}}))
    return 0


def cmd_checkin(ctx, args):
    """The SessionStart hook: write where this session listens. It never fails the session."""
    try:
        data = json.load(sys.stdin)
    except ValueError:
        data = {}
    path = os.environ.get("CLAUDE_CODE_MESSAGING_SOCKET")
    session = data.get("session_id") if isinstance(data, dict) else None
    if not path or not session:
        print("mailbox.py: no inbox socket or session id in this hook's input; nothing written", file=sys.stderr)
        return 0
    write_addr(os.path.join(ctx["inbox_dir"], f"{ctx['task']}-{ctx['attempt']}.addr"), path, session,
               os.environ.get("CLAUDE_CODE_MESSAGING_TOKEN"))
    return 0


def command_stem(ctx, ctx_path):
    import shlex
    return f"{shlex.quote(ctx['python'])} {shlex.quote(os.path.abspath(__file__))} --ctx {shlex.quote(ctx_path)}"


def cmd_ask(ctx, args):
    try:
        with open(args.file, encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise Fail(f"cannot read {args.file}: {getattr(exc, 'strerror', None) or exc}")
    problems = ask_problems(text)
    if problems:
        raise Fail("; ".join(problems) + f". Fix {args.file} and run the command again.")
    cap, task, attempt = int(ctx.get("asks_cap", 0)), ctx["task"], ctx["attempt"]
    if cap == 0:
        raise Fail("this task allows no asks. Decide with the brief and `principles:decision-forks`, or report BLOCKED.")
    rows = tg_json(ctx, "result", "ls", str(task)) or []
    filed = [r for r in rows if r.get("kind") == ASK and r.get("attempt") == attempt]
    key = ask_key(task, attempt, rows, text)
    again = [r for r in filed if r.get("key") == key]
    if not again and len(filed) >= cap:  # a repeated ask is the same ask: it does not use up the cap
        raise Fail(f"you have filed {len(filed)} of {cap} asks this attempt. Decide with your Defaults, or report BLOCKED.")
    row = tg_json(ctx, "result", "add", str(task), "--kind", ASK, "--attempt", str(attempt), "--by", ctx["by"],
                  "--status", "OPEN", "--key", key, *summary_args(ctx, ASK, "OPEN", text), "--body-file", "-",
                  input=text if text.endswith("\n") else text + "\n")
    ring_filed(ctx.get("run_dir"), task, attempt, ASK, "OPEN")  # also for a row filed before: that run may have died here
    if row.get("existing"):
        print(f"ask #{row['id']} is already filed ({len(filed)} of {cap} asks this attempt); nothing new was filed.")
    else:
        print(f"ask #{row['id']} filed ({len(filed) + 1} of {cap} asks this attempt).")
    if ask_blocking(text):
        print(f"End your turn now with one line: Waiting for answer to ask #{row['id']}. "
              "Do not poll, sleep or loop; the answer comes as a new message in this session.")
    else:
        print("This ask does not block: go on with your Default. The answer comes as a message later.")
    return 0


def cmd_inbox(ctx, args):
    task, attempt = ctx["task"], ctx["attempt"]
    node = tg_json(ctx, "show", str(task)) or {}
    rows = tg_json(ctx, "result", "ls", str(task)) or []
    waiting = open_messages(rows, node.get("meta") or {}, attempt)
    scope = str((node.get("meta") or {}).get("scope", "")).strip()
    lines = []
    for r in waiting:
        if r["kind"] == ANSWER:
            lines.append(f"#{r['id']} answer by {r['author']}, to your ask #{ref_of(r['body'])}:")
        else:
            lines.append(f"#{r['id']} steer by {r['author']}:")
        lines += ["    " + line for line in (r.get("body") or "").strip().splitlines()]
        lines.append("")
    if waiting:
        lines.append(f"{len(waiting)} message{'s' * (len(waiting) != 1)} for task {task} attempt {attempt}. Act on these only, "
                     "inside SCOPE, FORBIDDEN and STANDING ORDERS. Ack each one with its id:")
        lines.append(f'{command_stem(ctx, args.ctx)} ack <id> --action "<one line: what you will do>"')
        for r in waiting:
            if is_finding_steer(r) and finding_ids(r["body"]):
                lines.append(f"Steer #{r['id']} holds findings {', '.join(finding_ids(r['body']))}: ack it once, with one "
                             "--action per finding:")
                lines.append(f"{command_stem(ctx, args.ctx)} ack {r['id']} "
                             + " ".join(f'--action "{f}: {action_prompt(f)}"' for f in finding_ids(r["body"])))
    else:
        lines.append(f"No messages for task {task} attempt {attempt}.")
    if scope and scope != str(ctx.get("scope", "")).strip():
        lines += ["", "SCOPE changed since your brief. The current SCOPE is:", scope]
    print("\n".join(lines))
    return 0


def finding_ack_body(steer, actions):
    """The ack body of a `finding` steer: `Action:` lists the findings, then one `F<n>: <action>` line per finding.
    Fail unless the actions name every finding of the steer once, and nothing else."""
    import re
    wanted, named = finding_ids(steer["body"]), {}
    for action in actions:
        match = re.fullmatch(r"(P0|F[1-9][0-9]*):\s*(\S.*)", action)
        if not match:
            raise Fail(f'steer #{steer["id"]} holds findings {", ".join(wanted)}: give each --action as '
                       f'"F<n>: <what you will change>" (P0: <how you will test the premise>), not {action!r}')
        if match.group(1) not in wanted or match.group(1) in named:
            raise Fail(f"{match.group(1)} is {'named twice' if match.group(1) in named else 'not a finding of steer #' + str(steer['id'])}"
                       f"; its findings are {', '.join(wanted)}")
        named[match.group(1)] = match.group(2)
    missing = [f for f in wanted if f not in named]
    if missing:
        raise Fail(f"the ack of steer #{steer['id']} must name every finding: missing {', '.join(missing)}; add "
                   + " ".join(f'--action "{f}: {action_prompt(f)}"' for f in missing))
    return f"Action: one line per finding: {', '.join(wanted)}\n" + "".join(f"{f}: {named[f]}\n" for f in wanted)


def cmd_ack(ctx, args):
    actions = [" ".join(a.split()) for a in args.action]
    if not all(actions):
        raise Fail('give --action "<one line: what you will do>"')
    task, attempt = ctx["task"], ctx["attempt"]
    node = tg_json(ctx, "show", str(task)) or {}
    rows = tg_json(ctx, "result", "ls", str(task)) or []
    message = next((r for r in open_messages(rows, node.get("meta") or {}, attempt) if r["id"] == args.id), None)
    if message is None:
        raise Fail(f"#{args.id} is not an open message of task {task} attempt {attempt}; run the inbox command to list them")
    if is_finding_steer(message) and finding_ids(message["body"]):  # a 0.25.0 finding steer holds one finding, no F lines
        body = finding_ack_body(message, actions)
    elif len(actions) > 1:
        raise Fail(f'#{args.id} takes one --action "<one line: what you will do>"')
    else:
        body = f"Action: {actions[0]}\n"
    row = tg_json(ctx, "result", "add", str(task), "--kind", ACK, "--attempt", str(attempt), "--by", ctx["by"],
                  "--status", "SEEN", "--body-file", "-", input=f"Re: #{args.id}\n{body}")
    print(f"ack #{row['id']} filed for #{args.id}.")
    return 0


def cmd_report(ctx, args):
    """File the worker's report, with the same `tg result add` that the brief used to show, but refuse while a steer of
    the attempt has no ack. The check and the filing run under the task's lock, so run.py cannot file a steer between
    them."""
    import re
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.status):
        raise Fail("--status is one word: PASS, ISSUES or BLOCKED")
    with locked(ctx["lock"], lock_seconds(90)):  # under Bash's 120 seconds, so the worker sees this message, not a timeout
        waiting, rows = unacked_steers(ctx)
        if waiting:
            raise Fail("; ".join(unacked_text(r, rows) for r in waiting) + ": run the inbox command from "
                       "MAILBOX, act on it and ack it, then run this command again")
        row = file_report(ctx, "task", args.status, args.body_file)
    return report_done(ctx, row, "task", args.status)


def report_done(ctx, row, kind, status):
    status = row.get("status") or status
    ring_filed(ctx.get("run_dir"), ctx["task"], ctx["attempt"], kind, status)  # also for a row filed before
    if row.get("existing"):
        print(f"result #{row['id']} is already filed for task {ctx['task']} attempt {ctx['attempt']}: {status}; nothing new was filed.")
        return 0
    print(f"result #{row['id']} filed for task {ctx['task']} attempt {ctx['attempt']}: {status}")
    return 0


def file_report(ctx, kind, status, body_file):
    """`tg result add` for a worker or verifier report, with the summary that is built from the report file and the key
    of its content (report_key). A file that cannot be read gets no summary and no key: tg reads it too and names the
    problem."""
    try:
        with open(body_file, encoding="utf-8") as fh:
            body = fh.read()
    except (OSError, UnicodeDecodeError):
        summary, key = [], []
    else:
        revision = ((tg_json(ctx, "show", str(ctx["task"])) or {}).get("meta") or {}).get("revision")
        summary = summary_args(ctx, kind, status, body)
        key = ["--key", report_key(kind, ctx["task"], ctx["attempt"], revision, status, ctx["by"], body)]
    return tg_json(ctx, "result", "add", str(ctx["task"]), "--kind", kind, "--attempt", str(ctx["attempt"]), "--by",
                   ctx["by"], "--status", status, *key, *summary, "--body-file", body_file)


def cmd_file_verify(args):
    """File a verifier's report. It has no context file: the brief's command carries every value. It runs tg.py with the
    interpreter that runs this script. --tg is any existing file, as run.py accepts it ($TASKGRAPH_TG or --tg). --python and
    --lang are ignored: verifiers started from briefs of an older version still pass them."""
    if not os.path.isfile(args.tg):
        raise Fail(f"--tg must be the path of an existing tg.py, not {args.tg}")
    ctx = {"python": sys.executable, "tg": args.tg, "db": args.db, "project": args.project, "task": args.task,
           "attempt": args.attempt, "by": args.by}
    row = file_report(ctx, "verify", args.status, args.body_file)
    return report_done(dict(ctx, run_dir=args.run_dir), row, "verify", args.status)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["hook"]:  # before anything else loads: it runs after every tool call
        return cmd_hook(argv)
    import argparse
    parser = argparse.ArgumentParser(prog="mailbox.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ctx", help="the context file that run.py wrote for the attempt")
    sub = parser.add_subparsers(dest="command", required=True, metavar="{checkin,ask,inbox,ack,report,file-verify,hook}")
    sub.add_parser("checkin", help="SessionStart hook: write the session's socket address")
    p = sub.add_parser("ask", help="file a question for the Manager")
    p.add_argument("--file", required=True, help="the question: Question, Options, Default, Blocking, Why")
    sub.add_parser("inbox", help="print the messages that wait for this task and attempt")
    p = sub.add_parser("ack", help="file the ack of a message")
    p.add_argument("id", type=int)
    p.add_argument("--action", required=True, action="append",
                   help='one line: what you will do; for a finding steer, one "F<n>: <what you will change>" per finding')
    p = sub.add_parser("report", help="file the report of the attempt; refused while a steer has no ack")
    p.add_argument("--status", required=True, help="PASS, ISSUES or BLOCKED")
    p.add_argument("--body-file", required=True, help="the report file")
    p = sub.add_parser("file-verify", help="file the report of a verifier session (no context file)")
    for name in ("tg", "db", "project", "by", "status", "body-file"):
        p.add_argument(f"--{name}", required=True)
    p.add_argument("--task", type=int, required=True)
    p.add_argument("--attempt", type=int, required=True)
    p.add_argument("--run-dir", help="the run directory, for the doorbell to the Manager; a brief of an older version has none")
    for name in ("python", "lang"):  # ignored: briefs of the previous version pass them
        p.add_argument(f"--{name}", help=argparse.SUPPRESS)
    sub.add_parser("hook", help="PostToolUse hook: print the pointer line of --flag")
    args = parser.parse_args(argv)
    try:
        if args.command == "file-verify":
            return cmd_file_verify(args)
        if not args.ctx:
            raise Fail(f"{args.command} needs --ctx <the context file of your brief>")
        ctx = read_ctx(args.ctx)
        return {"checkin": cmd_checkin, "ask": cmd_ask, "inbox": cmd_inbox, "ack": cmd_ack,
                "report": cmd_report}[args.command](ctx, args)
    except Fail as exc:
        print(f"mailbox.py: {exc}", file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
