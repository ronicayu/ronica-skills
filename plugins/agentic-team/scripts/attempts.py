"""Where a task's attempt stands: verify kind, premise, revisions left, readiness, rounds.

Two failures of one task on the same blocking category, or two ISSUES reports, make `record` print a premise-hint. While it is
open, `launch` and `revise` refuse unless the Manager writes down the premise both fixes took for granted (`--premise`), or says
why not (`--no-premise`). The premise is meta: `premise` and `premise_for` (the newest failing row at that time). A fresh attempt
gets it as a PREMISE line in its brief, a revision as the `P0:` line of its finding steer.

A verify-failed verdict of a verifier session, with `blocking:` lines, is fixed by the attempt's own worker session in its
own worktree, and judged again by the same verifier session: a revision. `run.py revise` files a `revise` row; the rows
of the attempt after it are the revision's (current_rows). The worker and the verifier stay idle ("kept") after their
rows, for [verify] keep_sessions_minutes.
"""

import json
import re
import shlex
import sys

from briefs import parse_notes, quote
from lifecycle import (abandon_placeholder, awaiting, CLOSED, GAP_FIX, in_round, is_sha, is_worker_result, latest_worker,
                       OWNER, recorded_sessions, redo_text, Refused, REVISE, revision_of, round_next, round_redo,
                       STATUS_LINE, stored_choice, task_branch, task_phase, task_rows, unmerged, verdict_of, verifier_filed,
                       verifier_rank, VERIFY_KINDS, wanted_attempt)
from report_rules import BLOCKING_LINE, design_lines, follow_ups, issue_lines, report_checks, verifier_problems
from roles import choose
from runtime import stop_order
from sessions import attempt_file, fill_session_ids, kept_reason, revision_cap
from worktrees import commit_of, conflicts_with_target, same_change


def unlabelled_failure(row):
    """The first problem that keeps a verifier row's verify-failed verdict from opening a fix round, or None. The
    findings rule (verifier_problems) holds for the row: an ISSUES report with no `blocking:` line is not a failure.
    A CI row and a Manager row carry no Issues lines and are never judged."""
    if row.get("author") in ("ci", "manager", OWNER) or verdict_of(row) != "verify-failed":
        return None
    body = row.get("body") or ""
    status = STATUS_LINE.search(body)
    found = verifier_problems(body, status.group(1) if status else row.get("status"))
    return found[0] if found else None


def unclosed(task):
    return task["status"] == "in_progress" and bool((task.get("meta") or {}).get("verdict")) and task_phase(task) not in CLOSED


NO_PREMISE = "none:"  # `premise` of a --no-premise: the words after it are the Manager's reason; no brief or steer carries it
RECORD_FILED = "filed by run.py record, not by the worker"  # in the Asked: line of the ISSUES row that recheck_pass files


def int_meta(meta, key):
    try:
        return int(meta.get(key) or 0)
    except (TypeError, ValueError):
        return 0


def timebox_stop(row):
    return any(label == "split" and re.sub(r"^[-*]\s+", "", line).lower().startswith("split: timebox")
               for label, line in follow_ups(row.get("body") or ""))


def failure_rows(rows):
    """[(row id, "verify" or "task", categories)], oldest first: the verify-failed rows of verifier sessions (the categories of
    their blocking lines, `uncategorised` for none), and the ISSUES reports of workers, not a timebox stop and not the row that
    `record` filed when a PASS failed the report checks."""
    found = []
    for r in sorted(rows, key=lambda r: r["id"]):
        if r["kind"] == "verify" and r.get("author") not in ("manager", "ci", OWNER) and verdict_of(r) == "verify-failed":
            cats = {m.group(1) or "uncategorised" for line in issue_lines(r.get("body") or "") if (m := BLOCKING_LINE.match(line))}
            found.append((r["id"], "verify", cats or {"uncategorised"}))
        elif is_worker_result(r) and r["status"] == "ISSUES" and RECORD_FILED not in (r.get("body") or "") and not timebox_stop(r):
            found.append((r["id"], "task", set()))
    return found


def premise_state(rows, meta):
    """(newest failing row id, what repeated, the kind of the newest failing row: "verify" or "task") while a premise-hint is open, else None. Open: the newest verify-failed row shares a
    category other than `uncategorised` with an earlier one, or the newest worker ISSUES row follows an earlier one, and the
    newest such row is newer than `premise_for`."""
    fails = failure_rows(rows)
    verify = [f for f in fails if f[1] == "verify"]
    work = [f for f in fails if f[1] == "task"]
    found = []
    if verify:
        for earlier in reversed(verify[:-1]):
            shared = sorted((earlier[2] & verify[-1][2]) - {"uncategorised"})
            if shared:
                found.append((verify[-1][0], f"blocking[{shared[0]}] failed twice (verify #{earlier[0]}, #{verify[-1][0]})"))
                break
    if len(work) >= 2:
        found.append((work[-1][0], f"ISSUES reported twice (reports #{work[-2][0]}, #{work[-1][0]})"))
    if not found:
        return None
    newest, text = max(found)
    return (newest, text, fails[-1][1]) if newest > int_meta(meta, "premise_for") else None


def premise_now(task, rows):
    """The premise that the brief of the next attempt carries: the stored one, when it was written for the newest failing row."""
    meta = task.get("meta") or {}
    text = str(meta.get("premise") or "").strip()
    if not text or text.startswith(NO_PREMISE):
        return None
    newest = max((f[0] for f in failure_rows(rows)), default=0)
    return text if int_meta(meta, "premise_for") == newest else None


def premise_gate(run, task, rows, args):
    """The meta that `launch` or `revise` writes for the premise ({} when none was given). Refused (exit 2) while a premise-hint
    is open and neither --premise nor --no-premise was given; a `--dry-run` is not refused (it writes nothing): it prints a `warn`
    line that a real run would be."""
    given, declined = getattr(args, "premise", None), getattr(args, "no_premise", None)
    if given is not None and declined is not None:
        raise Refused("--premise and --no-premise exclude each other: give the premise, or why there is none")
    for flag, text in (("--premise", given), ("--no-premise", declined)):
        if text is not None and not text.strip():
            raise Refused(f'{flag} needs words: --premise "<the one sentence both failed fixes took for granted>", or --no-premise "<why none applies>"')
    newest = max((f[0] for f in failure_rows(rows)), default=0)
    if given is not None:
        return {"premise": " ".join(given.split()), "premise_for": newest}
    if declined is not None:
        return {"premise": f"{NO_PREMISE} {' '.join(declined.split())}", "premise_for": newest}
    state = premise_state(rows, task.get("meta") or {})
    if state:
        tid, command = task["id"], getattr(args, "command", "launch")
        text = (f"#{tid} has an open premise-hint ({state[1]}): write the one sentence that both failed fixes took for granted and "
                f'run `run.py {command} {tid} --premise "<sentence>"` (principle attack-the-premise), or say why there is none with '
                f'`run.py {command} {tid} --no-premise "<why>"`')
        if getattr(args, "dry_run", False):
            run.emit("warn", tid, None, None, f"dry run: a real {command} is refused. {text}")
            return {}
        raise Refused(text)
    return {}


def revise_findings(task, rows):
    """(the verify row, its blocking lines) of a verifier session's verify-failed verdict in the current revision, or
    (None, why not)."""
    attempt = wanted_attempt(task)
    judged = [r for r in task_rows(rows, attempt, "verify") if verdict_of(r)]
    if not judged:
        return None, "the revision has no verify row with a verdict"
    row = judged[-1]
    if row.get("author") in ("manager", "ci"):
        return None, f"the verdict is by {row.get('author')} (result #{row['id']}), not by a verifier session"
    if verdict_of(row) != "verify-failed":
        return None, f"result #{row['id']} says {verdict_of(row)}, not verify-failed"
    problem = unlabelled_failure(row)
    if problem:
        return None, f"result #{row['id']}: {problem}"
    lines = [line for line in issue_lines(row.get("body") or "") if BLOCKING_LINE.match(line)]
    if not lines:
        return None, f"result #{row['id']} has no blocking: line"
    return row, lines


def owner_sent_back(rows, task):
    row, _ = revise_findings(task, rows)
    return row is not None and row.get("author") == OWNER


def revision_possible(run, task, rows=None):
    """(True, "") when a verify-failed verdict can be fixed in place by `run.py revise`, else (False, why). The guard of
    revise and the switch of the verify-failed hint: below the cap, a verifier session's verdict with blocking lines only,
    verify_mode session, both sessions kept (kept_reason), no STOP order, not abandoned. When the finding is the owner's (a held change sent back), no cap applies and only the
    worker's conversation is needed, however long ago it was stopped."""
    meta = task.get("meta") or {}
    cap = revision_cap(run, task)
    if meta.get("verdict") == "verify-failed" and not meta.get("abandoned"):
        rows = run.results_for(task["id"]) if rows is None else rows
        if owner_sent_back(rows, task):
            fill_session_ids(run, task)
            why = kept_reason(run, task, "task", rows, stopped_too=True)
            if not why and stop_order(run):
                why = "the standing orders say STOP"
            return not why, why or ""
    if cap <= 0:
        return False, "revisions are off ([verify] revisions_per_attempt = 0, or the task's revisions = 0)"
    if revision_of(task) >= cap:
        return False, f"attempt {wanted_attempt(task)} has had {revision_of(task)} of {cap} revisions"
    if meta.get("abandoned"):
        return False, "the task is abandoned"
    if meta.get("verdict") != "verify-failed":
        return False, "the verdict is not verify-failed"
    if str(meta.get("verify_mode") or "session") != "session":
        return False, "verify_mode is not session: a CI verdict takes the old path"
    rows = run.results_for(task["id"]) if rows is None else rows
    fill_session_ids(run, task)
    row, why = revise_findings(task, rows)
    if row is None:
        return False, why
    for kind in ("task", "verify"):
        why = kept_reason(run, task, kind, rows)
        if why:
            return False, why
    if stop_order(run):
        return False, "the standing orders say STOP"
    return True, ""


def readiness(run, task):
    """What the task lacks before a worker can take it: one line per missing item (GOAL, ACCEPTANCE, SCOPE, VERIFY),
    each with the command that adds it. Empty when the task is ready. launch refuses on it before any side effect, render
    refuses on it, and record lists a task that fails it under `needs-refine` instead of `ready`."""
    tid, meta = task["id"], task.get("meta") or {}
    edit = f"{quote(sys.executable)} {quote(run.tg_path)} --db {quote(run.db)} --project {shlex.quote(run.project)} edit {tid}"
    why, acceptance = parse_notes(task.get("notes"))
    missing = []
    if not why:
        missing.append(f"GOAL: add a sentence on why the task is needed to its notes ({edit} --notes ...)")
    if not acceptance:
        missing.append(f"ACCEPTANCE: add `- [ ]` items or an `Exit test:` line to its notes ({edit} --notes ...)")
    if not str(meta.get("scope", "")).strip():
        missing.append(f'SCOPE: {edit} --meta scope="<paths it may write; paths it may not>"')
    if not str(meta.get("verify", "")).strip():
        missing.append(f'VERIFY: {edit} --meta verify="<exact commands or checks>"')
    return missing


def refuse_unready(run, task):
    if missing := readiness(run, task):
        raise Refused(f"task {task['id']} is not scoped; fix it in Taskgraph, then rerun:\n  " + "\n  ".join(missing))


def refuse_unmerged_deps(run, task, holds, way):
    """The stacked check of launch and adopt: refuse unless `holds` (the commit the work builds on) contains the commit
    of each dependency that is closed and not merged. `way` is the last way out of the refusal."""
    for dep in task.get("depends_on") or []:
        if dep["derived_status"] == "done" or dep["status"] in ("done", "in_progress"):
            found = run.show(dep["id"])
            dmeta = found.get("meta") or {}
            if unmerged(found):
                if holds and run.git("merge-base", "--is-ancestor", str(dmeta["verdict_ref"]), holds, check=False).returncode == 0:
                    continue  # the work builds on the dependency's branch
                dep_branch = (dmeta.get("pr_branch") if run.pr_mode else None) or task_branch(dep["id"])
                raise Refused(f"#{task['id']} depends on #{dep['id']}, whose branch {dep_branch} is not merged; merge it and run "
                              f"run.py merged {dep['id']} --by operator, wait, or {way}")


def waiting_for(run, task):
    """The open dependencies that refuse a launch or adopt. A task that waits for its merge is left to the stacked check
    (refuse_unmerged_deps): a base that holds its commit passes."""
    blockers = []
    for wid in task.get("waits_for") or []:
        node = run.show(wid)
        if node["derived_status"] != "done" and not (node["type"] == "task" and unmerged(node)):
            blockers.append(f"#{wid}" + (f" ({node['type']})" if node["type"] != "task" else " (dropped)" if node["status"] == "dropped" else ""))
    return blockers


def verify_kind(run, task, strict=True):
    """"code", "schema" or "design-doc": the task's verify_kind meta, else the kind that launch or adopt stored for the
    attempt, else its role's, else verify.kind from the config. The meta is read live, so the Manager can change it after a
    launch; the stored kind stands in for the role, so a role file that changed or went away cannot fail a later command.
    strict refuses a bad meta value; record passes strict=False and passes it over. A role problem is never refused here:
    it reads as no role, with one warn event."""
    value = (task.get("meta") or {}).get("verify_kind")
    if value not in (None, ""):
        if str(value) in VERIFY_KINDS:
            return str(value)
        if strict:
            raise Refused(f'#{task["id"]} verify_kind must be "code", "schema" or "design-doc", not {value}')
    stored = stored_choice(task)
    if stored and stored.get("verify_kind") in VERIFY_KINDS:
        return stored["verify_kind"]
    return choose(run, task, strict=False, kind_strict=False).verify_kind


def refuse_closed(run, task):
    """Refuse a command that would start or change an attempt of a task that was closed and waits for its merge."""
    if not awaiting(task):
        return
    tid = task["id"]
    if task_phase(task) == "merged":
        raise Refused(f"#{tid} is merged and not yet done; run.py record finishes it")
    rounds = round_next(task, run.config["rounds"]["cap"])
    raise Refused(f"#{tid} is closed and waits for the merge of its change; run.py record follows the merge, "
                  f"run.py merged {tid} --by operator records one done by hand, run.py abandon {tid} {abandon_placeholder()} --why \"<one line>\" drops it; "
                  + (f"on a conflict: {rounds}; " if rounds else "") + redo_text(task))


def refuse_unless_running(run, task):
    tid = task["id"]
    meta = task.get("meta") or {}
    if task["status"] != "in_progress" or wanted_attempt(task) is None:
        raise Refused(f"#{tid} is not in progress with an attempt")
    if meta.get("abandoned"):
        raise Refused(f"#{tid} is abandoned ({meta['abandoned']})")
    refuse_closed(run, task)
    refuse_revision_gap(run, task)
    return wanted_attempt(task)


def revision_gap(run, task):
    """(attempt, wanted, have) when the task's `revision` meta counts revisions that this machine has no `revise` row for,
    else None: the rows of the attempt would read as one revision, with the old verify-failed report as the current
    verdict. It happens when the Taskgraph GitHub backend keeps `revise` local (results.local) and the cache is lost or
    another machine ran the revise."""
    attempt, wanted = wanted_attempt(task), revision_of(task)
    if not wanted or attempt is None:
        return None
    have = len([r for r in task_rows(run.results_for(task["id"]), attempt, REVISE, history=True) if r.get("author") == "manager"])
    return (attempt, wanted, have) if have < wanted else None


def refuse_revision_gap(run, task):
    """Refuse a task with a revision gap (revision_gap)."""
    if gap := revision_gap(run, task):
        attempt, wanted, have = gap
        raise Refused(f"#{task['id']} attempt {attempt} is in revision {wanted}, but this machine has {have} `revise` row(s): {GAP_FIX}")


def worker_for(run, tid, attempt, result_id=None, task=None):
    rows = run.results_for(tid)
    if result_id is not None:
        found = [r for r in rows if r["id"] == result_id and r["kind"] == "task"]
        worker = found[0] if found else None
    else:
        worker = latest_worker(rows, attempt)
    if worker is None:
        raise Refused(f"#{tid} has no worker result for attempt {attempt}; run run.py record")
    if worker["status"] != "PASS":
        raise Refused(f"#{tid} attempt {attempt} reported {worker['status']}, not PASS; "
                      + (round_redo(task) if task is not None and in_round(task) else f"a fix round is run.py launch {tid}"))
    return rows, worker


def escalation_hint(run, task, attempt, row):
    """record: a worker's `design:` follow-up, or a verifier's `blocking[design]:` finding, on a stage task of a workflow instance
    is the hint to put a spec stage in front of the stage (section 8). The Manager runs the command itself, with no question to
    the owner. Past `max_adjustments`, or when a spec was escalated already, the line says to put it in the report."""
    meta, parent = task.get("meta") or {}, task.get("parent")
    if not meta.get("stage") or parent is None or not row:
        return
    found = design_lines(row)
    if not found:
        return
    record = (run.show(parent).get("meta") or {}).get("workflow_record")
    if not isinstance(record, dict) or record.get("ended"):
        return
    ref, line = found[0]
    where = f"{'verifier' if row['kind'] == 'verify' else 'worker'} row #{row['id']} of stage {meta['stage']}: {line}"
    limit = run.config["workflow_policy"]["max_adjustments"]
    if len(adjustment_rows(record)) >= limit:
        run.emit("escalation-hint", task["id"], attempt, None, f"{where}; instance #{parent} used its {limit} adjustments, so it is not escalated",
                 "put the design question in the report; the owner is not asked")
    elif any(a.get("kind") == "escalate" and a.get("type") == "spec" for a in record.get("adjustments") or []):
        run.emit("escalation-hint", task["id"], attempt, None, f"{where}; instance #{parent} escalated a spec stage already, so it is not escalated again",
                 "put the design question in the report; the owner is not asked")
    else:
        run.emit("escalation-hint", task["id"], attempt, None, where,
                 f"run.py stage {parent} escalate spec --before {meta['stage']} --from-row {ref} --why \"<one line>\" (the Manager runs it)")


def frozen_checks(run, task, attempt):
    """The report checks of the attempt as its brief froze them (the `report_checks` of its context file), so a check added to
    [report] since the launch applies from the next launch only. Today's checks when the file has none."""
    try:
        with open(attempt_file(run, task["id"], attempt, "ctx.json"), encoding="utf-8") as fh:
            return list(json.load(fh)["report_checks"]["armed"])
    except (OSError, ValueError, KeyError, TypeError):
        return report_checks(run.config, verify_kind(run, task, strict=False))


def round_carry(run, task, head):
    """In a round, why the PASS head `head` keeps the verdict of round_from with no verifier: it carries the same change
    as round_from (same_change against round_onto); None when it does not, or outside a round."""
    meta = task.get("meta") or {}
    if not in_round(task) or not is_sha(head) or not commit_of(run, head) or not meta.get("round_onto"):
        return None
    start, onto = str(meta["round_from"]), str(meta["round_onto"])
    if commit_of(run, head) == commit_of(run, start):
        return f"the head is {start[:7]} itself"
    return f"the same change on {onto[:7]}" if same_change(run, task, start, head, ref=onto)[0] else None


def pending_verifier(task, rows):
    """The newest verifier session recorded for the current attempt when the results do not cover it, else None.
    `status` uses it; it reads Taskgraph only, so it cannot say whether the session still runs."""
    attempt = wanted_attempt(task)
    entries = [e for e in recorded_sessions(task) if e.get("kind") == "verify" and e.get("attempt") == attempt
               and (e.get("revision") or 0) >= revision_of(task)]
    if not entries:
        return None
    newest = max(entries, key=lambda e: ((e.get("revision") or 0), verifier_rank(e.get("name") or e.get("worktree"))))
    return None if verifier_filed(rows, attempt, newest.get("name") or newest.get("worktree"), newest.get("id")) else newest


def landed_in_batch(run, task, p):
    """The merged batch that brought the member request `p` into its target, else None. The host leaves a member open, or a person
    closes it, and a squash leaves no trace of its head in the target. The proof is the mark: `pr-merge` writes it only
    after the batch's tree was what its members give, and the batch merged at that head. A batch that can no longer do that
    takes the mark with it, so that later commands do not ask for it again."""
    mark = task["meta"].get("merge_requested")
    batch = mark.get("batch") if isinstance(mark, dict) else None
    if not isinstance(batch, dict) or p.state == "MERGED" or p.head != mark.get("head"):
        return None
    number = int(batch["number"])
    b = run.batches[number] = run.batches.get(number) or run.host().pr(number)
    if b.state == "MERGED" and b.head == batch.get("head") and b.base_branch == p.base_branch:
        return b
    if b.state in ("CLOSED", "MERGED") and not run.dry_run:  # a host may also give a state that run.py does not know
        run.unset_meta(task, "merge_requested")
    return None


def rebase_round(run, task, head, p=None):
    return conflicts_with_target(run, task, head, p, checked=True)


ROUND_KINDS = {"rebase": rebase_round}
ADJUSTMENTS = ("escalate", "downgrade")


def ref_ids(rows):
    """The ids of `depends_on` or `blocks` entries, which are dicts or numbers."""
    return [r["id"] if isinstance(r, dict) else r for r in rows or []]


def adjustment_rows(record):
    return [a for a in record.get("adjustments") or [] if a.get("kind") in ADJUSTMENTS]
