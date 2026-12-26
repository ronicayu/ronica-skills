"""`advisor-brief`, `advise` and `triage`."""

import os
import re
import shlex

from attempts import NO_PREMISE, premise_state
from closing import TRIAGE_ROW, TRIAGE_TARGETS
from decision_rules import decided_in_rows, parse_answer
from decisions import decision_rows
from effects import PLUGIN_ROOT
from lifecycle import HEAD_ANY, is_worker_result, Refused, tail_or_none, verdict_of, wanted_attempt
from report_rules import BLOCKING_LINE, follow_ups, issue_lines
from runtime import find_transcript
from sessions import advisor_mode, session_entries
from textutil import read_text
from worktrees import commit_of


ADVISOR_POINTS = (1, 2, 3, 4)
ADVISOR_FIELDS = ("Verdict", "Deciding fact", "Evidence")
ADVISOR_VERDICT = re.compile(r"(proceed|change: \S.*|stop: \S.*)")
ADVISOR_STATUS = {"proceed": "PROCEED", "change": "CHANGE", "stop": "STOP"}
SPEC_PATH = re.compile(r"[\w./-]+\.md\b")
POINT_NAMES = {1: "a second failed fix round", 2: "a re-plan", 3: "a one-way door", 4: "retro proposals"}


def refuse_unless_agent_mode(run, command):
    mode = advisor_mode(run)
    if mode != "agent":
        raise Refused(f'`run.py {command}` works only with [advisor] mode = "agent", and it is "{mode}": set `mode = "agent"` under '
                      "[advisor] in .agentic-team.toml"
                      + ("; in builtin mode the sessions consult the advisor tool themselves" if mode == "builtin" else ""))


def advisor_question(run, task, rows, point, given):
    if given:
        return read_text(given)
    tid = task["id"]
    meta = task.get("meta") or {}
    if point == 1:
        state = premise_state(rows, meta)
        premise = str(meta.get("premise") or "").strip()
        return (f"Is the next fix round of #{tid} aimed at the right premise?"
                + (f" Repeated failure: {state[1]}." if state else "")
                + (f" Premise written: {premise}" if premise and not premise.startswith(NO_PREMISE) else " No premise is written yet.")
                + "\n- proceed: launch or revise with the fix as planned\n- change: a different premise or approach\n"
                "- stop: the task needs the operator")
    if point == 2:
        winner, _, replanned = decided_in_rows(decision_rows(run, tid))
        custom = parse_answer(winner.get("body"))["custom"] if winner else None
        return (f"Does the re-plan of #{tid} follow from what the record holds?"
                + (f" The owner's custom answer: {custom}" if custom else " The dead end is in the notes and results.")
                + "\n- proceed: re-plan as intended\n- change: a different plan\n- stop: ask the operator again")
    if point == 3:
        return (f"Is the plan of #{tid} safe to cross its one-way door? SCOPE: {meta.get('scope') or 'none recorded'}. "
                "Judge the plan, the rehearsal and the rollback.\n- proceed: cross it as planned\n"
                "- change: a different plan, rehearsal or rollback\n- stop: do not cross it")
    return ("Are the retro proposals sound, before the decision cards go to the operator?\n- proceed: send the cards as written\n"
            "- change: reword or drop a proposal\n- stop: send none")


def advisor_heads(rows):
    """[(attempt, head)] of every attempt that filed a worker report with a `Head:` line, newest report of each."""
    found = {}
    for r in rows:
        if is_worker_result(r) and r.get("attempt") is not None and (head := tail_or_none(HEAD_ANY.search(r.get("body") or ""))):
            found[r["attempt"]] = head
    return sorted(found.items())


def advisor_findings(rows):
    """[(row, line)] quoted as recorded: the blocking lines of every verify-failed verify row, the Issues lines of every worker
    ISSUES report, and the first lines of a failed CI row."""
    found = []
    for r in sorted(rows, key=lambda r: r["id"]):
        body = r.get("body") or ""
        if r["kind"] == "verify" and r.get("author") == "ci" and r["status"] not in ("PASS", "OK"):
            found += [(r, line.strip()) for line in body.splitlines()[:10] if line.strip()]
        elif r["kind"] == "verify" and verdict_of(r) == "verify-failed":
            found += [(r, line) for line in issue_lines(body) if BLOCKING_LINE.match(line)]
        elif is_worker_result(r) and r["status"] == "ISSUES":
            found += [(r, line) for line in issue_lines(body)]
    return found


def advisor_brief_text(run, task, point, question_file, leaning):
    tid = task["id"]
    rows = run.results_for(tid)
    attempt = wanted_attempt(task)
    tg = f'"{os.path.join(PLUGIN_ROOT, "scripts", "tg")}" --project {shlex.quote(run.project)}'
    meta = task.get("meta") or {}
    out = [f"# Advisor brief: task #{tid} {task['title']}, point {point} ({POINT_NAMES[point]})", "",
           "You are an advisor. Read the record below yourself; it is an index, not a summary. Change nothing.", "",
           "## QUESTION", "", advisor_question(run, task, rows, point, question_file), "", "## RECORD", "",
           f"- Task, notes, decisions and every result row: `{tg} show {tid}` and `{tg} result ls {tid}`"]
    heads = advisor_heads(rows)
    base = commit_of(run, str(meta.get("base") or "")) if meta.get("base") else None
    target = str(meta.get("target") or "") or run.config["merge"]["base"]
    out.append(f"- Base commit: {base or f'none recorded; the target branch is {target}'}")
    for number, head in heads:
        out.append(f"- Attempt {number} head: {head}; change: `git diff {base or target} {head}`")
    if not heads:
        out.append("- Attempt heads: none recorded")
    shown = 0
    for entry, s in session_entries(run, tid, task, attempt):
        sid = entry["id"]
        full = entry.get("sessionId") or (s.row.get("sessionId") if s else None)
        role = "verifier" if entry.get("kind") == "verify" else "worker"
        try:
            path, why = find_transcript(run, os.path.join(run.wt_dir, entry.get("worktree") or f"task-{tid}"), sid,
                                        s.row if s else {"sessionId": full})
        except Refused as exc:
            path, why = None, str(exc)
        label = f"{role} {entry.get('name') or sid}, attempt {entry.get('attempt')}"
        out.append(f"- Transcript of {label}: `{path}` (read the end with `tail -n 200 {shlex.quote(path)}`)" if path
                   else f"- Transcript of {label}: none ({why})")
        shown += 1
    if not shown:
        out.append("- Session transcripts: none recorded")
    notes = " ".join(str(v) for v in (task.get("notes"), meta.get("workflow_notes"), meta.get("scope")) if v)
    specs = list(dict.fromkeys(m.rstrip(".") for m in SPEC_PATH.findall(notes)))
    out.append("- Spec or design doc the task cites: " + (", ".join(f"`{p}`" for p in specs) if specs else "none cited"))
    out.append(f"- Standing orders: `{os.path.join(run.run_dir, 'standing-orders.md')}`")
    out += ["", "## EVIDENCE", ""]
    findings = advisor_findings(rows)
    out += [f"- result #{r['id']} ({r['kind']} {r['status']}, attempt {r.get('attempt')}): {line}" for r, line in findings] or ["- none recorded"]
    if leaning and point in (1, 3):
        out += ["", "## CALLER'S LEANING (the caller's view, not evidence)", "", leaning.strip()]
    return "\n".join(out) + "\n"


def cmd_advisor_brief(run, args):
    """Print the index brief that the Manager gives the `agentic-team:advisor` subagent (docs/design/advisor.md, section 4)."""
    refuse_unless_agent_mode(run, "advisor-brief")
    task = run.show(args.id)
    run.text = advisor_brief_text(run, task, args.point, args.question_file, args.leaning)


def cmd_advise(run, args):
    """Record the advisor's answer as a `check` row (author `advisor`) after `run.py advisor-brief` and the subagent."""
    refuse_unless_agent_mode(run, "advise")
    task = run.show(args.id)
    text = read_text(args.file)
    fields = {}
    for line in text.splitlines():
        match = re.match(r"(Verdict|Deciding fact|Evidence):[ \t]*(.*?)\s*$", line)
        if match and match.group(1) not in fields:
            fields[match.group(1)] = match.group(2)
    missing = [f for f in ADVISOR_FIELDS if not fields.get(f)]
    if missing:
        raise Refused(f"{args.file} lacks {', '.join(f + ':' for f in missing)} (each with text): write `Verdict: proceed | change: <what "
                      "to do instead> | stop: <why>`, `Deciding fact: <the one fact, with path:line, a commit or a result row>` and "
                      "`Evidence: <what you read>`; ask the advisor again if it did not answer in this form")
    if not ADVISOR_VERDICT.fullmatch(fields["Verdict"]):
        raise Refused(f"`Verdict: {fields['Verdict']}` is not `proceed`, `change: <what to do instead>` or `stop: <why>`")
    word = fields["Verdict"].split(":")[0]
    row = run.add_result(args.id, "check", wanted_attempt(task) or 1, "advisor", ADVISOR_STATUS[word],
                         f"Check: advisor\nPoint: {args.point}\n\n{text}\n")
    run.emit("advised", args.id, wanted_attempt(task) or 1, None, f"point {args.point}: {fields['Verdict']} (result #{row['id']})",
             None if word == "proceed" else "follow it, or say why not in one line (a report's Deviations:, or the decision row)")


def cmd_triage(run, args):
    """Record where a Follow-ups line of a result went, as a `triage` row: a new task, a GitHub issue, or dismissed with
    a reason. The row names the result and the line, so that a retro joins a follow-up to its outcome."""
    match = TRIAGE_ROW.fullmatch(args.row)
    if not match:
        raise Refused(f"--row takes <result id>#<line>, for example 3352#2 (the second Follow-ups line of result 3352), not {args.row!r}")
    result_id, number = int(match.group(1)), int(match.group(2))
    kind, *rest = args.to
    if kind not in TRIAGE_TARGETS or len(rest) != (kind != "dismissed"):
        raise Refused("--to takes `task <id>`, `issue <n>` or `dismissed`")
    if rest and not rest[0].isdigit():
        raise Refused(f"--to {kind} takes a number, not {rest[0]!r}")
    why = (args.why or "").strip()
    if kind == "dismissed" and not why:
        raise Refused('--to dismissed needs --why "<the reason>"')
    source = next((r for r in run.results_for(args.id) if r["id"] == result_id), None)
    if source is None:
        raise Refused(f"#{args.id} has no result #{result_id}; run.py status or tg result ls {args.id} lists them")
    lines = follow_ups(source.get("body"))
    if not 1 <= number <= len(lines):
        raise Refused(f"result #{result_id} has {len(lines)} Follow-ups line{'s' * (len(lines) != 1)}; --row {result_id}#{number} names none")
    if kind == "task":
        target = run.show(int(rest[0]))
        if target["type"] != "task":
            raise Refused(f'#{rest[0]} is a {target["type"]}, not a task')
    row = run.add_result(args.id, "triage", source.get("attempt"), "manager", kind.upper(),
                         f"Row: {result_id}#{number}\nLine: {lines[number - 1][1]}\nTo: {' '.join([kind, *rest])}\n"
                         + (f"Why: {why}\n" if why else ""))
    run.emit("triaged", args.id, source.get("attempt"), None,
             f"result #{result_id} line {number} -> {' '.join([kind, *rest])} (result #{row['id']})")
