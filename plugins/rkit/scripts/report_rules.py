"""What a session's report says, and what is wrong with it (`check-report`). A check that needs the worktree, a process or
Taskgraph asks for it through `ops` (ReportOps)."""

import re
from dataclasses import dataclass
from typing import Protocol

from brief_reports import PATH_EXTENSIONS, SCOPE_TOKEN
from lifecycle import CHECKPOINT_LINE, files_text, STATUS_LINE, STATUS_VERDICT, strip_comments, VERDICT_LINE
from report_summary import LIST_MARK, sections as report_parse, summary_problem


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
PROOF_KINDS = ("test", "shot", "video", "cli", "before-after", "doc", "url")
PROOF_KIND_LINE = re.compile(r"^(" + "|".join(PROOF_KINDS) + r"):(?:\s|$)")
PROOF_MAX = 3
PROOF_URL = re.compile(r"https?://\S+", re.I)
SUMMARY_PROBLEM = ("a {status} report needs a non-empty `Summary:` line, 1-3 lines of plain words: what behaviour changed, "
                   "as a user or developer would notice it (before -> now); or, for a report that found a problem, what is "
                   "wrong. No statistics, no file lists. The issue comment shows it above the full report")
FILES_DIR_LIMIT = 20  # more changed files than this: a directory entry under `Files:` covers the files under it


@dataclass(frozen=True)
class ReportCheck:
    """What the command line of `check-report` asks for."""
    verifier: bool = False
    acceptance: int | None = None  # the ACCEPTANCE lines of the task
    proof: bool = False  # a PASS needs Proof lines
    proof_dir: str | None = None
    require_ran: tuple[str, ...] = ()
    checks: tuple[str, ...] = ()
    check_timeout: int = 0
    base: str | None = None
    target: str | None = None
    mailbox: str | None = None  # the context file of the worker's brief
    neutral: bool = False  # [merge] neutral_requests: the commit messages are published as they are


class ReportOps(Protocol):
    def changed_files(self, base: str, target: str | None) -> list[str] | None: ...
    def unfit_messages(self, base: str, target: str | None) -> list[str]: ...
    def in_worktree(self, path: str) -> bool: ...
    def in_folder(self, path: str, folder: str) -> bool: ...
    def exists(self, path: str) -> bool: ...
    def ignored(self, path: str) -> bool: ...
    def uncommitted(self) -> list[str]: ...
    def run_check(self, command: str, timeout: int) -> tuple[int | None, str]: ...
    def unacked_steers(self, mailbox: str) -> list[str]: ...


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


def repository_path(token):
    """The path a backticked token names, when it looks like a path of a repository or an absolute path, else None.
    Conservative: a command, a flag, a pattern, a URL, a placeholder and a bare word are not paths."""
    token = PATH_LINE_SUFFIX.sub("", token)
    if (not PATH_CHARS.fullmatch(token) or token.startswith(("-", "~")) or "://" in token
            or any(c in token for c in "<*${")):
        return None
    if token.startswith("/"):
        return token
    if ".." in token.split("/"):
        return None
    if "/" not in token and token.rsplit(".", 1)[-1] not in PATH_EXTENSIONS:
        return None
    return token


def is_missing(path, ops):
    """True for a path of the worktree that is not there. A relative path that git ignores does not count (the main checkout
    holds it, the worktree does not), nor does an absolute path outside the worktree."""
    if path.startswith("/"):
        return ops.in_worktree(path) and not ops.exists(path)
    return not ops.exists(path) and not ops.ignored(path)


def path_problems(body, ops):
    """One problem for each backticked repository path under the PATH_FIELDS of a worker report that is missing. A line that
    says deleted or removed is exempt."""
    found = []
    text = strip_comments(body or "")
    for field in PATH_FIELDS:
        for line in report_field(text, field).splitlines():
            if DELETED_WORD.search(line):
                continue
            for token in BACKTICKED.findall(line):
                path = repository_path(token)
                if path is not None and is_missing(path, ops):
                    found.append(f"`{token}` under {field} is not a path in this worktree (line: {line.strip()}); correct the "
                                 "path, or say on that line that it was deleted or removed")
    return found


def proof_items(body):
    """The lines of a report's Proof field, one item each: a list marker or a `<kind>:` starts an item, any other line
    continues the item before it. A line that says None does not count."""
    items = []
    for raw in report_field(strip_comments(body or ""), "Proof").splitlines():
        line = raw.strip()
        if not line:
            continue
        marked = bool(LIST_MARK.match(line))
        line = LIST_MARK.sub("", line)
        if items and not marked and not PROOF_KIND_LINE.match(line):
            items[-1] += " " + line
        else:
            items.append(line)
    return [i for i in items if i.rstrip(".").lower() != "none"]


def proof_problems(body, required, proof_dir, ops):
    """The problems of the `Proof:` field of a worker PASS (check-report): with `required`, 1 to PROOF_MAX lines; every
    line starts with a kind; a `test:` line names its red and green runs; an absolute path is a file under `proof_dir`
    that exists; a URL is https. Relative paths are looked up with the other PATH_FIELDS by path_problems."""
    items = proof_items(body)
    problems = []
    if required and not 1 <= len(items) <= PROOF_MAX:
        problems.append(f"PASS of a code task needs 1 to {PROOF_MAX} `Proof:` lines, found {len(items)}; pick the 1-{PROOF_MAX} "
                        "that a reviewer opens first, the rest stays under `Evidence:`; each line is "
                        "`<kind>: <path or URL>: <what it shows>`, the kind one of " + ", ".join(PROOF_KINDS))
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
            if proof_dir is None or not path.startswith("/") or not PATH_CHARS.fullmatch(path):
                continue
            if not proof_dir or not ops.in_folder(path, proof_dir):
                problems.append(f"Proof path `{token}` is absolute and not under the proof folder"
                                + (f" `{proof_dir}`" if proof_dir else "") + "; put files you make there, or name a relative worktree path")
            elif not ops.exists(path):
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


def report_checks(config, kind):
    """The [report] commands that check-report runs before it accepts a PASS of a task of verify kind `kind`: checks,
    then checks_by_kind[kind]."""
    return list(config["report"]["checks"]) + list(config["report"]["checks_by_kind"].get(kind, []))


def check_problems(commands, timeout, ops):
    """The [report] checks rule of a worker PASS report: each command runs in the worktree through the shell, with `timeout`
    seconds; the first that exits non-zero or times out is one problem naming it, with the last lines of its output.
    The tree must be clean (`git status --porcelain`) before the checks run, so that they judge committed code, and
    after they ran, so that a check that leaves files behind is named."""
    before = ops.uncommitted()
    if before:
        return [f"the worktree has uncommitted changes ({files_text(before, 5)}); the report checks judge committed code: "
                "commit them (or remove what is not part of the change), then run check-report again"]
    for command in commands:
        code, tail = ops.run_check(command, timeout)
        if code is None:
            return [f"report check `{command}` timed out after {timeout} seconds (the project's [report] checks); "
                    "fix the cause and run check-report again, or report ISSUES"]
        if code:
            return [f"report check `{command}` exited {code} (the project's [report] checks); PASS needs "
                    "it to exit 0. Fix the cause, or report ISSUES. Last lines of its output:\n" + tail]
        after = ops.uncommitted()
        if after:
            return [f"report check `{command}` left files behind in the worktree ({files_text(after, 5)}); a check must "
                    "change nothing that git does not ignore. Fix the check, or add the files to .gitignore, "
                    "then run check-report again"]
    return []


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


def status_of(body):
    found = STATUS_LINE.search(body)
    return found.group(1) if found else None


def form_problems(body, status, acceptance):
    """What every report needs: a Status: line that STATUS_LINE reads, a Checkpoint: line, a short Summary, a label on each
    Follow-ups line, and for a PASS with `acceptance` that many Evidence lines."""
    problems = []
    if not status:
        problems.append("no `Status:` line that says PASS, ISSUES or BLOCKED")
    if not CHECKPOINT_LINE.search(body):
        problems.append("no `Checkpoint:` line")
    if status and not report_field(body, "Summary"):
        problems.append(SUMMARY_PROBLEM.format(status=status))
    elif status and (long := summary_problem(report_field(body, "Summary"))):
        problems.append(long)
    if acceptance is not None and status == "PASS":
        found = len(evidence_lines(body))
        if found < acceptance:
            problems.append(f"PASS needs one `Evidence:` line per ACCEPTANCE line: found {found}, ACCEPTANCE has {acceptance}")
    for label, line in follow_ups(body):
        if label == "unlabelled":
            problems.append(f"Follow-ups line with no label: `{line}`; start it with one of "
                            f"{', '.join(FOLLOW_UP_LABELS)}, as `<label>: <path or question>: <why>`")
    return problems


def verdict_problems(body, status):
    """The Verdict line of a verifier report must agree with its status."""
    verdict, want = VERDICT_LINE.search(body), STATUS_VERDICT.get(status)
    if verdict and want and verdict.group(1) != want:
        return [f"Status {status} needs `Verdict: {want}`, not {verdict.group(1)}; "
                "a report with blocking issues has not verified the work"]
    return []


def worker_problems(body, status, check, ops):
    """The rules of a worker report. The paths are looked up in a PASS and an ISSUES; the rest holds for a PASS."""
    problems = asked_problems(body, status)
    if status == "PASS":
        if check.require_ran:
            problems += ran_problems(body, check.require_ran)
        if check.base and (changed := ops.changed_files(check.base, check.target)):
            problems += files_problems(body, changed)
        problems += proof_problems(body, check.proof, check.proof_dir, ops)
        if check.neutral and check.base:
            problems += [f"{text}: reword it (`git commit --amend`, or for an earlier commit of this attempt "
                         "`git reset --soft <the commit before it>` and commit again), then run check-report again"
                         for text in ops.unfit_messages(check.base, check.target)]
    if status in ("PASS", "ISSUES"):
        problems += path_problems(body, ops)
    return problems


def report_problems(body, check, ops):
    """Every problem of a report, one text each, in the order in which check-report prints them. The check commands run only
    for a worker PASS that has no other problem."""
    status = status_of(body)
    problems = form_problems(body, status, check.acceptance)
    if check.verifier:
        problems += verifier_problems(body, status) + verdict_problems(body, status)
    else:
        problems += worker_problems(body, status, check, ops)
        if check.checks and status == "PASS" and not problems:
            problems += check_problems(check.checks, check.check_timeout, ops)
    if check.mailbox:
        problems += [f"{text}: run the inbox command in MAILBOX, act on it and ack it, then list it under Deviations"
                     for text in ops.unacked_steers(check.mailbox)]
    return problems


def report_warning(body, verifier):
    """A warning about a report that stays valid, or None."""
    if verifier and len(re.findall(r"(?m)^Issues:", strip_comments(body))) > 1:
        return "the report has more than one `Issues:` field; write a single `Issues:` field, one finding per line"
    return None
