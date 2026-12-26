"""What a session's report says, and the checks on it (`check-report`)."""

import contextlib
import mailbox as mbx
import os
import re
import signal
import subprocess
import sys
import tempfile

from brief_reports import PATH_EXTENSIONS, SCOPE_TOKEN
from effects import effect
from lifecycle import CHECKPOINT_LINE, files_text, STATUS_LINE, STATUS_VERDICT, strip_comments, VERDICT_LINE
from report_summary import sections as report_parse, summary_problem
from worktrees import git_ok


COMMENT_FIELDS = ("Proof", "Ran", "Issues", "Follow-ups", "Run", "Conclusion", "Overrides", "Reason")
FOLLOW_UP_LABELS = ("caller", "doc", "test", "other", "found", "split", "flake", "decision", "nonblocking", "design")  # decision, nonblocking: a verifier's lines; design: a design question that an earlier stage should answer (a workflow stage: the escalation-hint)
BLOCKING_CATEGORIES = ("stale-ref", "claim", "test", "scope", "shots", "behaviour", "evidence", "design")  # the optional category of a `blocking[...]:` line
BLOCKING_LINE = re.compile(r"blocking(?:\[(" + "|".join(BLOCKING_CATEGORIES) + r")\])?:")  # `blocking:` or `blocking[claim]:`, at the start of an Issues line
FOLLOW_UP_BULLET = re.compile(r"^[-*]\s+")  # a list marker in front of a Follow-ups line
FOLLOW_UP_LINE = re.compile(r"^([a-z]+(?:-[a-z]+)*):(?:\s|$)")  # the label of a Follow-ups line, after the list marker
ASKED_IDS = re.compile(r"#\d+(?:\s*,?\s*#\d+)*(?:\s*[(:\u2014-].*)?", re.S)  # ids, then an optional note
ASKED_NONE = re.compile(r"none:\s*\S", re.I)
ASKED_LOOSE = re.compile(r"(?m)^[ \t]*(?:[-*][ \t]*)?\**Asked\**:.*$")  # an Asked line that is not at column 0
PATH_FIELDS = ("Files", "Proof", "Evidence", "Ran")  # the fields whose backticked paths check-report looks up in a worker report
BACKTICKED = re.compile(r"`([^`\n]+)`")
PATH_LINE_SUFFIX = re.compile(r":\d+(?:-\d+)?$")
PATH_CHARS = re.compile(r"[\w./@+~-]+")
DELETED_WORD = re.compile(r"\b(deleted|removed)\b", re.I)
COMMENT_LIMIT = 8000  # characters of evidence in the request comment


def design_lines(row):
    """(`<result id>` or `<result id>#<line>`, text) for each design finding in a worker's or a verifier's row: a `design:`
    Follow-ups line (any status), or a `blocking[design]:` Issues line of a verify row."""
    body = row.get("body") or ""
    if row["kind"] == "verify":
        return [(str(row["id"]), line) for line in issue_lines(body) if (m := BLOCKING_LINE.match(line)) and m.group(1) == "design"]
    return [(f"{row['id']}#{n}", line) for n, (label, line) in enumerate(follow_ups(body), 1) if label == "design"]


def report_fields(body, name):
    """The texts of the `<name>:` fields of a report, in order (report_summary.sections: comments dropped, a ``` fence is
    text): each is the rest of its line and the lines up to the next label, stripped. The first field counts; a later one
    counts only when it follows a field of the same name at once, as a verifier's `Issues:` line per finding does."""
    found, previous = [], None
    for label, text in report_parse(body):
        if label == name and (not found or previous == name):
            found.append(text)
        previous = label
    return found


def report_field(body, name):
    """The text of the `<name>:` fields of a report joined by line breaks (see report_fields); "" when it has none."""
    return "\n".join(part for part in report_fields(body, name) if part)


def follow_ups(body):
    """(label, line) for each line of a report's Follow-ups field. `line` is the line as written, stripped. A
    leading `- ` or `* ` is dropped before the label is read. The label is one of FOLLOW_UP_LABELS, else
    "unlabelled". A line that says None, an empty field, a report with no Follow-ups field, and `leftover ...`
    lines (the process and verify rules ask for them in their own form) give nothing."""
    found = []
    for raw in report_field(strip_comments(body or ""), "Follow-ups").splitlines():
        line = raw.strip()
        text = FOLLOW_UP_BULLET.sub("", line)
        if not text or text.rstrip(".").lower() == "none" or text.startswith("leftover "):
            continue
        match = FOLLOW_UP_LINE.match(text)
        found.append((match.group(1) if match and match.group(1) in FOLLOW_UP_LABELS else "unlabelled", line))
    return found


def issue_lines(body):
    """The non-empty lines of a report's Issues field, a list marker dropped. A line that says None does not count."""
    found = []
    for raw in report_field(strip_comments(body or ""), "Issues").splitlines():
        text = FOLLOW_UP_BULLET.sub("", raw.strip())
        if text and text.rstrip(".").lower() != "none":
            found.append(text)
    return found


def repository_path(token, cwd):
    """The path a backticked token names, when it looks like a path of this repository, else None. Conservative: a
    command, a flag, a pattern, a URL, a placeholder, an absolute path outside `cwd` and a bare word are not paths."""
    token = PATH_LINE_SUFFIX.sub("", token)
    if (not PATH_CHARS.fullmatch(token) or token.startswith(("-", "~")) or "://" in token
            or any(c in token for c in "<*${")):
        return None
    if not os.path.isabs(token) and ".." in token.split("/"):
        return None
    if "/" not in token and token.rsplit(".", 1)[-1] not in PATH_EXTENSIONS:
        return None
    if os.path.isabs(token):
        root = os.path.join(os.path.realpath(cwd), "")
        return token if os.path.realpath(token).startswith(root) or os.path.realpath(token) == root[:-1] else None
    return token


def git_ignores(path, cwd):
    """True when git reports `path` (relative to `cwd`) as ignored. Any failure (no repository, no git, a timeout)
    counts as not ignored."""
    try:
        done = subprocess.run(["git", "-c", "core.fsmonitor=false", "check-ignore", "--no-index", "-q", "--", path],
                              cwd=cwd, check=False, capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def missing_paths(body, cwd):
    """(field, token, line) for each backticked repository path under Files, Evidence and Ran of a worker report
    that does not exist in `cwd`. A line that says deleted or removed is exempt, and so is a relative path that git
    ignores (the main checkout holds it, the worktree does not)."""
    found = []
    text = strip_comments(body or "")
    for field in PATH_FIELDS:
        for line in report_field(text, field).splitlines():
            if DELETED_WORD.search(line):
                continue
            for token in BACKTICKED.findall(line):
                path = repository_path(token, cwd)
                if (path is not None and not os.path.lexists(os.path.join(cwd, path))
                        and (os.path.isabs(path) or not git_ignores(path, cwd))):
                    found.append((field, token, line.strip()))
    return found


PROOF_KINDS = ("test", "shot", "video", "cli", "before-after", "doc", "url")
PROOF_KIND_LINE = re.compile(r"^(" + "|".join(PROOF_KINDS) + r"):(?:\s|$)")
PROOF_MAX = 3
PROOF_ITEM = re.compile(r"^(?:[-*]|\d+[.)])\s+")
PROOF_URL = re.compile(r"https?://\S+")


def proof_items(body):
    """The lines of a report's Proof field, one item each: a list marker or a `<kind>:` starts an item, any other line
    continues the item before it. A line that says None does not count."""
    items = []
    for raw in report_field(strip_comments(body or ""), "Proof").splitlines():
        line = raw.strip()
        if not line:
            continue
        marked = bool(PROOF_ITEM.match(line))
        line = PROOF_ITEM.sub("", line)
        if items and not marked and not PROOF_KIND_LINE.match(line):
            items[-1] += " " + line
        else:
            items.append(line)
    return [i for i in items if i.rstrip(".").lower() != "none"]


def proof_problems(body, required, proof_dir):
    """The problems of the `Proof:` field of a worker PASS (check-report): with `required`, 1 to PROOF_MAX lines; every
    line starts with a kind; a `test:` line names its red and green runs; an absolute path is a file under `proof_dir`
    that exists; a URL is https. Relative paths are looked up with the other PATH_FIELDS by missing_paths."""
    items = proof_items(body)
    problems = []
    if required and not 1 <= len(items) <= PROOF_MAX:
        problems.append(f"PASS of a code task needs 1 to {PROOF_MAX} `Proof:` lines, found {len(items)}; pick the 1-{PROOF_MAX} "
                        "that a reviewer opens first, the rest stays under `Evidence:`; each line is "
                        "`<kind>: <path or URL>: <what it shows>`, the kind one of " + ", ".join(PROOF_KINDS))
    root = os.path.realpath(proof_dir) if proof_dir else None
    for item in items:
        kind = PROOF_KIND_LINE.match(item)
        if not kind:
            problems.append(f"Proof line with no kind: `{item}`; start it with one of {', '.join(PROOF_KINDS)} and a colon")
            continue
        lowered = item.lower()
        if kind.group(1) == "test" and not ("red" in lowered and "green" in lowered):
            problems.append(f"Proof line `{item}`: a test proof shows the red run at base and the green run at head")
        for token in BACKTICKED.findall(item):
            path = PATH_LINE_SUFFIX.sub("", token)
            if proof_dir is None or not os.path.isabs(path) or not PATH_CHARS.fullmatch(path):
                continue
            if root is None or not (os.path.realpath(path) + os.sep).startswith(root + os.sep):
                problems.append(f"Proof path `{token}` is absolute and not under the proof folder"
                                + (f" `{proof_dir}`" if proof_dir else "") + "; put files you make there, or name a relative worktree path")
            elif not os.path.lexists(path):
                problems.append(f"Proof file `{token}` does not exist; write it before you report")
        if any(url.lower().startswith("http://") for url in PROOF_URL.findall(item)):
            problems.append(f"Proof line `{item}` has an http:// URL; use https://")
    return problems


def evidence_lines(body):
    """The non-empty lines of a report's Evidence field, stripped. A line that says None does not count."""
    lines = (line.strip() for line in report_field(strip_comments(body or ""), "Evidence").splitlines())
    return [line for line in lines if line and line.rstrip(".").lower() != "none"]


def short_field(body, name, limit=200):
    """The first line of a report field, cut at `limit` characters."""
    lines = [l.strip() for l in report_field(strip_comments(body or ""), name).splitlines() if l.strip()]
    text = " ".join(lines[:1])
    return text if len(text) <= limit else text[:limit - 1] + "…"


def cmd_check_report(args):
    """Check a report file before a session files it: a Status: line that STATUS_LINE reads, a Checkpoint: line,
    a label on each Follow-ups line (follow_ups), and for a worker's ISSUES or BLOCKED an Asked: line
    (asked_problems). With --acceptance N, a PASS also needs N lines under
    `Evidence:` (evidence_lines); a worker PASS has its `Proof:` field checked (proof_problems). Prints `ok`, or prints one problem per line to stderr and
    exits 2. main() calls it before it builds Run: a session runs it in its worktree, which has no
    .agentic-team.local.toml and may not find tg.py, so it needs no config, no Taskgraph and no repository. It
    reads the file and writes nothing."""
    try:
        with open(args.file, encoding="utf-8") as fh:
            body = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        reason = exc.strerror if isinstance(exc, OSError) and exc.strerror else str(exc)
        print(f"run.py: cannot read {args.file}: {reason}", file=sys.stderr)
        sys.exit(2)
    problems = []
    if not STATUS_LINE.search(body):
        problems.append("no `Status:` line that says PASS, ISSUES or BLOCKED")
    if not CHECKPOINT_LINE.search(body):
        problems.append("no `Checkpoint:` line")
    status = STATUS_LINE.search(body)
    if status and not report_field(body, "Summary"):
        problems.append(SUMMARY_PROBLEM.format(status=status.group(1)))
    elif status and (long := summary_problem(report_field(body, "Summary"))):
        problems.append(long)
    if args.acceptance is not None and status and status.group(1) == "PASS":
        found = len(evidence_lines(body))
        if found < args.acceptance:
            problems.append(f"PASS needs one `Evidence:` line per ACCEPTANCE line: found {found}, "
                            f"ACCEPTANCE has {args.acceptance}")
    for label, line in follow_ups(body):
        if label == "unlabelled":
            problems.append(f"Follow-ups line with no label: `{line}`; start it with one of "
                            f"{', '.join(FOLLOW_UP_LABELS)}, as `<label>: <path or question>: <why>`")
    if args.verifier:
        problems += verifier_problems(body, status.group(1) if status else None)
        verdict = VERDICT_LINE.search(body)
        want = STATUS_VERDICT.get(status.group(1)) if status else None
        if verdict and want and verdict.group(1) != want:
            problems.append(f"Status {status.group(1)} needs `Verdict: {want}`, not {verdict.group(1)}; "
                            "a report with blocking issues has not verified the work")
    else:
        problems += asked_problems(body, status.group(1) if status else None)
    if not args.verifier and status and status.group(1) == "PASS":
        if args.require_ran:
            problems += ran_problems(body, args.require_ran)
        changed = own_changed_files(args.base, args.target, os.getcwd()) if args.base else None
        if changed:
            problems += files_problems(body, changed)
    if not args.verifier and status and status.group(1) == "PASS":
        problems += proof_problems(body, args.proof, args.proof_dir)
    if not args.verifier and status and status.group(1) != "BLOCKED":
        for field, token, line in missing_paths(body, os.getcwd()):
            problems.append(f"`{token}` under {field} is not a path in this worktree (line: {line}); correct the "
                            "path, or say on that line that it was deleted or removed")
    if args.check and not args.verifier and status and status.group(1) == "PASS" and not problems:
        problems += check_problems(args.check, os.getcwd(), args.check_timeout)
    waiting, rows = unacked_steers_of(args.mailbox)
    for row in waiting:
        problems.append(f"{mbx.unacked_text(row, rows)}: run the inbox command in MAILBOX, act on it and ack it, "
                        "then list it under Deviations")
    if args.verifier and len(re.findall(r"(?m)^Issues:", strip_comments(body))) > 1:
        print("run.py: warning: the report has more than one `Issues:` field; write a single `Issues:` field, one "
              "finding per line", file=sys.stderr)
    if problems:
        print("\n".join(f"run.py: {p}" for p in problems), file=sys.stderr)
        sys.exit(2)
    print("ok")


SUMMARY_PROBLEM = ("a {status} report needs a non-empty `Summary:` line, 1-3 lines of plain words: what behaviour changed, "
                   "as a user or developer would notice it (before -> now); or, for a report that found a problem, what is "
                   "wrong. No statistics, no file lists. The issue comment shows it above the full report")


def report_checks(config, kind):
    """The [report] commands that check-report runs before it accepts a PASS of a task of verify kind `kind`: checks,
    then checks_by_kind[kind]."""
    return list(config["report"]["checks"]) + list(config["report"]["checks_by_kind"].get(kind, []))


CHECK_TAIL_LINES = 20
CHECK_REAP_SECONDS = 5  # how long cleanup waits for a killed check's shell


def descendants(pid):
    """The pids of the processes below `pid`, by `ps` parent links (a child that ran setsid left its process group, so
    only the parent links find it). Empty when ps cannot say."""
    try:
        out = subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True, timeout=10, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    children = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2 and all(p.isdigit() for p in parts):
            children.setdefault(int(parts[1]), []).append(int(parts[0]))
    found, todo = [], [pid]
    while todo:
        for child in children.get(todo.pop(), []):
            if child not in found:
                found.append(child)
                todo.append(child)
    return found


def kill_check(proc):
    """Kill a check's whole tree: its process group, and every descendant that left the group with setsid."""
    below = descendants(proc.pid)
    with contextlib.suppress(OSError):
        os.killpg(proc.pid, signal.SIGKILL)
    for pid in below:
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGKILL)
    with contextlib.suppress(subprocess.SubprocessError, OSError):
        proc.wait(timeout=CHECK_REAP_SECONDS)


def run_check(command, cwd, timeout):
    """Run one check through the shell in `cwd`. (exit code or None for a timeout, the last lines of its output). The output
    goes to a temp file, not a pipe, so a grandchild that keeps it open cannot hold this call: after a timeout, SIGTERM or
    SIGINT the whole tree is killed and the file is read as it is."""
    effect()
    with tempfile.TemporaryFile() as out:
        proc = subprocess.Popen(command, shell=True, cwd=cwd, stdin=subprocess.DEVNULL, stdout=out,
                                stderr=subprocess.STDOUT, start_new_session=True)

        def stop(signum, _frame):
            kill_check(proc)
            if signum == signal.SIGINT:
                raise KeyboardInterrupt
            sys.exit(128 + signum)

        saved = {}
        for signum in (signal.SIGTERM, signal.SIGINT):
            with contextlib.suppress(ValueError):  # not the main thread: no handler
                saved[signum] = signal.signal(signum, stop)
        try:
            try:
                proc.wait(timeout=timeout)
                code = proc.returncode
            except subprocess.TimeoutExpired:
                kill_check(proc)
                code = None
            out.seek(0)
            tail = "\n".join(out.read().decode("utf-8", "replace").rstrip().splitlines()[-CHECK_TAIL_LINES:])
        finally:
            for signum, handler in saved.items():
                signal.signal(signum, handler)
    return code, tail


def dirty_files(cwd):
    """The paths that `git status --porcelain` lists in `cwd` (changed or untracked, not ignored); [] when git cannot say."""
    out = git_ok(cwd, "status", "--porcelain")
    return [line[3:] for line in (out or "").splitlines()]


def check_problems(commands, cwd, timeout):
    """The [report] checks rule of a worker PASS report: each command runs in `cwd` through the shell, with `timeout`
    seconds; the first that exits non-zero or times out is one problem naming it, with the last lines of its output.
    The tree must be clean (`git status --porcelain`) before the checks run, so that they judge committed code, and
    after they ran, so that a check that leaves files behind is named."""
    before = dirty_files(cwd)
    if before:
        return [f"the worktree has uncommitted changes ({files_text(before, 5)}); the report checks judge committed code: "
                "commit them (or remove what is not part of the change), then run check-report again"]
    for command in commands:
        code, tail = run_check(command, cwd, timeout)
        if code is None:
            return [f"report check `{command}` timed out after {timeout} seconds (the project's [report] checks); "
                    "fix the cause and run check-report again, or report ISSUES"]
        if code:
            return [f"report check `{command}` exited {code} (the project's [report] checks); PASS needs "
                    "it to exit 0. Fix the cause, or report ISSUES. Last lines of its output:\n" + tail]
        after = dirty_files(cwd)
        if after:
            return [f"report check `{command}` left files behind in the worktree ({files_text(after, 5)}); a check must "
                    "change nothing that git does not ignore. Fix the check, or add the files to .gitignore, "
                    "then run check-report again"]
    return []


FILES_DIR_LIMIT = 20  # more changed files than this: a directory entry under `Files:` covers the files under it


def ran_problems(body, prefixes):
    """The [report] require_ran rule of a worker PASS report: one problem naming the required prefixes that no `Ran:` line
    starts with. A list marker and backticks in front of a line are ignored."""
    lines = [FOLLOW_UP_BULLET.sub("", raw.strip()).lstrip("`*").strip() for raw in report_field(strip_comments(body or ""), "Ran").splitlines()]
    missing = [p for p in prefixes if not any(line.startswith(p) for line in lines)]
    if not missing:
        return []
    return ["PASS needs a `Ran:` line that starts with each of " + ", ".join(f"`{p}`" for p in prefixes)
            + " (the project's [report] require_ran); missing: " + ", ".join(f"`{p}`" for p in missing)
            + ". Run the step and paste its result as that line, or report ISSUES"]


def own_changed_files(base, target, cwd):
    """The files that the task's own commits changed, in `cwd`: `git diff --name-only <start>...HEAD`, a rename counted
    as its new path and a deletion as the deleted path. <start> is the merge base of HEAD with `target` (what a rebase onto
    the target moved forward), or `base`, whichever is newer: a stacked base that is still unmerged is newer than the
    merge base. None when git cannot say (no repository, an unknown base)."""
    merge = (git_ok(cwd, "merge-base", "HEAD", target) or "").strip() if target else ""
    known = (git_ok(cwd, "rev-parse", "--verify", "-q", f"{base}^{{commit}}") or "").strip()
    if known and merge and git_ok(cwd, "merge-base", "--is-ancestor", merge, known) is not None:
        start = known  # the base is newer than the merge base
    else:
        start = merge or known
    if not start:
        return None
    out = git_ok(cwd, "diff", "--name-only", "-z", "--find-renames", f"{start}...HEAD")
    return None if out is None else [f for f in out.split("\0") if f]


def files_problems(body, changed):
    """The `Files:` rule of a worker PASS report: every file of `changed` is named under `Files:`. With more than
    FILES_DIR_LIMIT changed files, a directory entry (`src/`) names the files under it."""
    text = report_field(strip_comments(body or ""), "Files")
    tokens = {t.rstrip(".").removeprefix("./") for t in SCOPE_TOKEN.findall(text)}
    tokens |= {PATH_LINE_SUFFIX.sub("", t).removeprefix("./") for t in BACKTICKED.findall(text)}
    dirs = {t if t.endswith("/") else t + "/" for t in tokens if t} if len(changed) > FILES_DIR_LIMIT else set()
    left = [f for f in changed if f not in tokens and not any(f.startswith(d) for d in dirs)]
    if not left:
        return []
    shown = ", ".join(f"`{f}`" for f in left[:10]) + (f", and {len(left) - 10} more" if len(left) > 10 else "")
    return [f"`Files:` leaves out {len(left)} file{'s' * (len(left) != 1)} that this task changed "
            f"(`git diff --name-only <base>...HEAD`): {shown}; list each"
            + (f", or name a directory such as `src/` (more than {FILES_DIR_LIMIT} files changed)" if len(changed) > FILES_DIR_LIMIT else "")]


def asked_problems(body, status):
    """The ask-first rule of a worker report: ISSUES and BLOCKED name the asks they relied on, or why none applied."""
    if status not in ("ISSUES", "BLOCKED"):
        return []
    text = strip_comments(body or "")
    asked = (report_fields(text, "Asked") or [""])[0]
    if ASKED_IDS.fullmatch(asked) or ASKED_NONE.match(asked):
        return []
    fix = ("add the line `Asked: #12, #15` (the ids of the asks it relied on) or `Asked: none: <one-line reason>` at "
           "the start of a line; ask first (agents/worker.md, Ask first): report ISSUES or BLOCKED only when one "
           "Manager answer cannot settle it, no ask is left, or the work cannot be finished")
    loose = ASKED_LOOSE.search(text)
    if asked:
        return [f"{status}: `Asked: {asked.splitlines()[0]}` is not `#12, #15` or `none: <reason>`; {fix}"]
    if loose and not text[loose.start():].startswith("Asked:"):
        return [f"{status} needs an `Asked:` line at the start of a line, not `{loose.group(0).strip()}`; {fix}"]
    return [f"{status} needs an `Asked:` line; {fix}"]


def verifier_problems(body, status):
    """The findings rule of a verifier report: ISSUES needs a blocking finding, and every Issues line is one."""
    issues = issue_lines(body)
    found = []
    if status == "ISSUES" and not issues:
        found.append("Status ISSUES needs at least one `blocking:` line under `Issues:`; with only non-blocking "
                     "findings, report PASS and list them under `Follow-ups:` as `nonblocking: <finding>: <why it "
                     "does not block>`")
    if status in ("ISSUES", "PASS"):
        for line in issues:
            if status == "PASS" or not BLOCKING_LINE.match(line):
                fix = ("a PASS report has no blocking finding; report ISSUES, or move a non-blocking finding to "
                       "`Follow-ups:` as `nonblocking: <finding>: <why it does not block>`" if status == "PASS" else
                       "start it with `blocking:` (or `blocking[<category>]:`, the category one of "
                       + ", ".join(BLOCKING_CATEGORIES) + ") and say why it blocks, or move a non-blocking finding to "
                       "`Follow-ups:` as `nonblocking: <finding>: <why it does not block>`")
                found.append(f"Issues line `{line}` {'is not allowed' if status == 'PASS' else 'has no `blocking:` label'}; {fix}")
    return found


def unacked_steers_of(ctx_path):
    """(the steers of a worker's attempt that it has not acked, the task's rows), read through the context file of its
    brief. With no context file, or when Taskgraph cannot be read, there is nothing to name: check-report stays what it
    was."""
    if not ctx_path:
        return [], []
    try:
        return mbx.unacked_steers(mbx.read_ctx(ctx_path))
    except (mbx.Fail, ValueError, KeyError, TypeError, OSError):
        return [], []
