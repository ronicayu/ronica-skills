"""The facts of a brief and the settings of a worker or verifier session."""

import functools
import json
import os
import re
import sys

import briefs
from brief_reports import outside_scope
import host as codehost
import merge_rules as mrules
import verify_rules as vrules
from attempts import failure_rows, int_meta, premise_now, refuse_unready, verify_kind
from briefs import quote, SCRATCH_DIR
from config import ADJACENT_KINDS, resolve_model
from delivery_rules import Thread
from effects import effect, PLUGIN_ROOT
from lifecycle import (HEAD_LINE, in_round, is_sha, is_worker_result, latest_worker, Refused, REVISE, stored_choice, strip_comments,
                       tail_or_none, verifier_rows, wanted_attempt, task_rows)
from mailfiles import report_path
from report_rules import report_checks, short_field
from roles import choose
from runtime import HOOKS_DIR, INBOX_DIR
from sessions import advisor_mode, attempt_file, lock_file, revision_cap
from standing_orders import current_orders
from task_facts import verify_base, verify_skill
from worktrees import commit_of, diff_output, read_diff, stale_base
import names


def proof_required(run, tid, attempt):
    """True when the worker brief of the attempt passed `--proof` to check-report (a code task of 0.38.0 or later). A brief that
    is missing, or older, did not require the field, so a verifier does not fail its report for lacking one."""
    try:
        with open(os.path.join(run.run_dir, "briefs", f"task-{tid}-{attempt}.md"), encoding="utf-8") as fh:
            return re.search(r"--proof(?![-\w])", fh.read()) is not None
    except (OSError, UnicodeDecodeError):
        return False


def proof_folder(run, tid, attempt):
    """The folder for the files of a worker report's `Proof:` field. It is in the main checkout's run state, so it survives the
    worktree's removal at close, and launch creates it."""
    return os.path.join(run.run_dir, "proof", f"task-{tid}-{attempt}")


def mailbox_script():
    return os.path.join(PLUGIN_ROOT, "scripts", "mailbox.py")


def asks_cap(run, task, tier):
    """The asks a worker may file in one attempt: the task's `asks` meta, else 0 for the mechanical tier, else
    [messaging] asks_per_attempt."""
    value = (task.get("meta") or {}).get("asks")
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        pass
    return 0 if tier == "mechanical" else run.config["messaging"]["asks_per_attempt"]


def mailbox_command(run, tid, attempt, *words):
    """A mailbox.py call of the attempt, with absolute paths, as the brief and the doorbell show it."""
    return " ".join([quote(sys.executable), quote(mailbox_script()), "--ctx", quote(attempt_file(run, tid, attempt, "ctx.json")),
                     *words])


def write_ctx(run, task, attempt, session, cap):
    """Write the attempt's context file for mailbox.py, and drop a socket address that an earlier session of the same
    attempt number left."""
    tid = task["id"]
    checks = [] if in_round(task) else report_checks(run.config, verify_kind(run, task, strict=False))  # frozen with the brief
    ctx = {"python": sys.executable, "tg": run.tg_path, "db": run.db, "project": run.project, "task": tid,
           "report_checks": {"armed": checks},
           "attempt": attempt, "by": session, "asks_cap": cap, "lock": lock_file(run, tid), "run_dir": run.run_dir,
           "scope": str((task.get("meta") or {}).get("scope", "")).strip(),
           "inbox_dir": os.path.join(run.run_dir, INBOX_DIR)}
    path = attempt_file(run, tid, attempt, "ctx.json")
    effect()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(ctx, fh)
    effect()
    if os.path.lexists(attempt_file(run, tid, attempt, "addr")):
        os.remove(attempt_file(run, tid, attempt, "addr"))
    write_hooks_config(run, tid, attempt)


def hooks_dir(run):
    return os.path.join(run.run_dir, HOOKS_DIR)


def hooks_config_file(run, tid, attempt):
    return os.path.join(hooks_dir(run), f"task-{tid}-{attempt}.json")


def write_hooks_config(run, tid, attempt):
    """The file that the worker hooks read ([hooks] and the attempt's files); nothing when hooks are off. It is written
    again at each start of the attempt, and a rowless resume writes it when it is gone."""
    cfg = run.config["hooks"]
    if not cfg["enabled"]:
        return
    path = hooks_config_file(run, tid, attempt)
    effect()
    os.makedirs(hooks_dir(run), exist_ok=True)
    data = {"layered": cfg["layered"], "compact_pins": cfg["compact_pins"], "summarize_fallback": cfg["summarize_fallback"],
            "passthrough_chars": cfg["passthrough_chars"], "large_chars": cfg["large_chars"], "summarize_seconds": cfg["summarize_seconds"], "commands": cfg["commands"],
            "task": tid, "attempt": attempt, "worktree": os.path.join(run.wt_dir, f"task-{tid}"), "brief": os.path.join(run.run_dir, "briefs", f"task-{tid}-{attempt}.md"),
            "ctx": attempt_file(run, tid, attempt, "ctx.json"), "saved_dir": os.path.join(run.wt_dir, f"task-{tid}", SCRATCH_DIR, "hook-output")}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)


def hook_entry(script, *args, timeout):
    return {"type": "command", "command": sys.executable, "args": ["-S", os.path.join(PLUGIN_ROOT, "scripts", "hooks", script), *args],
            "timeout": timeout}


def owner_file_rules(run):
    """The permission rules of every task session: no edit of the files whose values or rules the owner sets."""
    # an Edit rule covers every file-editing tool; `//` is an absolute path
    paths = dict.fromkeys(p for path in owner_files(run) for p in (os.path.abspath(path), os.path.realpath(path)))
    return {"deny": [f"Edit(/{path})" for path in paths]}


def verifier_settings(run):
    """A verifier gets the deny rules and no hooks: it must see the raw output it judges."""
    return json.dumps({"permissions": owner_file_rules(run)}, separators=(",", ":"))


def worker_settings(run, tid, attempt):
    """The --settings JSON of a worker: the SessionStart hook that writes its socket address, and, for a worker in
    bypassPermissions, crossSessionInbound accept (that mode holds a peer message for approval otherwise; a doorbell
    has no authority, so accepting it is safe). Commands are in exec form with absolute paths. With [hooks] enabled it
    adds the worker hooks (scripts/hooks/): the output reducer and the compaction pins. A resume passes them
    again (session_options), and the SessionStart source of the copy that it starts is `fork`."""
    script, py = mailbox_script(), sys.executable
    settings = {"hooks": {
        "SessionStart": [{"matcher": "startup|resume|fork", "hooks": [{"type": "command", "command": py, "args": [
            script, "--ctx", attempt_file(run, tid, attempt, "ctx.json"), "checkin"]}]}]}}
    hooks = run.config["hooks"]
    if hooks["enabled"]:
        cfg = ["--config", hooks_config_file(run, tid, attempt)]
        if hooks["layered"]:
            settings["hooks"]["PreToolUse"] = [{"matcher": "Bash", "hooks": [hook_entry("layered.py", "pre", *cfg, timeout=10)]}]
        if hooks["compact_pins"]:
            settings["hooks"]["PreCompact"] = [{"hooks": [hook_entry("compact.py", *cfg, timeout=30)]}]
            settings["hooks"]["SessionStart"].append({"matcher": "compact", "hooks": [hook_entry("compact.py", *cfg, timeout=30)]})
    settings["permissions"] = owner_file_rules(run)
    if run.config["sessions"]["permission_mode"] == "bypassPermissions":
        settings["crossSessionInbound"] = "accept"
    return json.dumps(settings, separators=(",", ":"))


def gather_round(run, task):
    """(OLD_BASE, OVERLAP, the stale stacked base) of a task in a round: where the verified change forked from the
    target, the files that both the change and the target changed since then, and the base that has merged ("" when
    none has)."""
    meta = task["meta"]
    start, onto = str(meta["round_from"]), str(meta.get("round_onto") or "")
    old = run.git("merge-base", start, onto, check=False).stdout.strip() if onto else ""
    files = []
    if old:
        theirs = set(run.git("diff", "--name-only", old, onto, check=False).stdout.splitlines())
        files = [f for f in run.git("diff", "--name-only", old, start, check=False).stdout.splitlines() if f and f in theirs]
    stale = stale_base(run, task, start) if onto else None  # a stacked base that merged: replay the own commits only
    return old, tuple(files), stale[0] if stale else ""


def verified_report(rows, task):
    """The worker report of the attempt that passed before the round: the newest one whose Head is round_from, else the
    newest one of an earlier attempt. None when there is none."""
    start, attempt = str(task["meta"]["round_from"]), wanted_attempt(task)
    found = [r for r in rows if is_worker_result(r) and (h := tail_or_none(HEAD_LINE.search(r.get("body") or "")))
             and start.startswith(h)]
    return found[-1] if found else latest_worker([r for r in rows if (r.get("attempt") or 0) < (attempt or 0)])


def check_target(run, task):
    """The branch that the worker's change merges into, as a ref its worktree can read, for check-report --target: the
    fetched remote branch in pr mode, else the branch of the main checkout. "" when none is known (a detached main
    checkout, a host that did not answer)."""
    try:
        if run.pr_mode:
            return run.target_ref(task)
    except (Refused, codehost.HostError):
        return ""
    return run.git("branch", "--show-current", check=False).stdout.strip()


def task_own_base(run, task, base):
    """The commit for check-report --base: the task's base meta, else the attempt's start `base`. check-report takes the
    newer of it and the merge base of HEAD with the target, so a rebase onto the target moves the start forward and a
    stacked base that is still unmerged keeps it. "" in a round (its commits are the verified change, replayed onto the
    target) and when none is known."""
    if in_round(task):
        return ""
    return str((task.get("meta") or {}).get("base") or base or "")


def gather_workflow(run, task):
    """The Workflow of a stage task; None for any other task."""
    meta = task.get("meta") or {}
    parent = task.get("parent")
    if not meta.get("stage") or parent is None:
        return None
    record = (run.show(parent).get("meta") or {}).get("workflow_record")
    if not isinstance(record, dict):
        return None
    upstream = []
    for dep in task.get("depends_on") or []:
        node = run.show(dep["id"])
        if (node.get("meta") or {}).get("stage") is None or node.get("parent") != parent:
            continue
        found = [r for r in run.results_for(dep["id"]) if is_worker_result(r)]
        if not found:
            continue
        body = found[-1].get("body") or ""
        upstream.append((node["meta"]["stage"], dep["id"], short_field(body, "Summary"), short_field(body, "Files"),
                         short_field(body, "Head")))
    return briefs.Workflow(record, tuple(upstream))


def gather_dependencies(run, task):
    found = []
    for dep in task.get("depends_on") or []:
        node = run.show(dep["id"])
        if node["type"] == "decision":
            found.append(briefs.Dependency(dep["id"], dep["title"], dep["status"], True, node.get("notes") or ""))
            continue
        rows = [r for r in run.results_for(dep["id"]) if is_worker_result(r)]
        found.append(briefs.Dependency(dep["id"], dep["title"], dep["status"], False, report=rows[-1] if rows else None))
    return tuple(found)


def gather_ci(run, task, attempt, head):
    entry = vrules.ci_ref_for(task, attempt, head)
    if not entry:
        return None
    return briefs.CiRun(entry["ref"], entry["head"], run.host_class()[0].name == "gitlab", run.config["merge"]["remote"])


def adjacent_kinds(config):
    return tuple((kind, ADJACENT_KINDS[kind]) for kind in config["scope"]["adjacent"])


def render(run, task, kind, attempt, session, ref=None, worker=None, base=None, retry=False, cap=0, role=None, seat=None,
           tier=None, vbase=None, base_fail=None):
    """The brief text. Taskgraph is the only source of task content. `role` is the task's role, or the round kind's role
    in a round: its Method goes into a worker brief and its Review into a verifier brief, with the {{NAME}} variables of
    the task and the round filled in. `seat` is the verifier's folder: its own (the default, the session name), or the
    task worktree (#127), where it is read only and keeps its scratch files in the run directory. `tier` is the tier
    of a worker attempt that launch has chosen; without it, the tier that the task names. A verifier brief takes the base as
    `vbase` ((sha, how) from verify_base; computed when None) and, in `base_fail`, why run.py could not check the base out
    (the brief then tells the verifier to export it)."""
    return briefs.render(gather_brief(run, task, kind, attempt, session, ref, worker, base, retry, cap, role, seat, tier, vbase,
                                   base_fail))


def gather_brief(run, task, kind, attempt, session, ref, worker, base, retry, cap, role, seat, tier, vbase, base_fail):
    """The BriefFacts of one brief: every read of the config, git, files and Taskgraph that it needs, and the refusals."""
    tid = task["id"]
    meta = task.get("meta") or {}
    refuse_unready(run, task)
    config = run.config
    forbidden = tuple(item for item in config["constraints"]["forbidden"] if item.strip())
    orders = current_orders(run)
    in_task = kind == "verify" and seat == f"task-{tid}"
    report = report_path(run, (seat or session) if kind == "verify" else f"task-{tid}", session)
    scratch = os.path.join(run.run_dir, "scratch", session) if in_task else SCRATCH_DIR
    rounding = in_round(task)
    worker_rows = run.results_for(tid) if kind != "verify" else []
    require_ran, checks, premise, own_base, target = [], [], None, "", ""
    if kind != "verify":
        if not rounding:
            require_ran = config["report"]["require_ran"].get(verify_kind(run, task, strict=False), [])
            checks = report_checks(config, verify_kind(run, task, strict=False))
            premise = premise_now(task, worker_rows)
        if own_base := task_own_base(run, task, base):
            target = check_target(run, task)
    round_facts = gather_round(run, task) if rounding else ("", (), "")
    vkind = verify_kind(run, task, strict=False)
    workflow = gather_workflow(run, task) if kind != "verify" else None
    edited = tuple(test_edits(run, task, ref)) if kind == "verify" else ()
    builder = functools.partial(
        briefs.BriefFacts, task=task, attempt=attempt, session=session, project=run.project, python=sys.executable,
        tg_path=run.tg_path, db=run.db, check_script=os.path.join(PLUGIN_ROOT, "scripts", "launch.py"),
        mailbox_script=mailbox_script(), report_file=report,
        timezone=config["sessions"]["timezone_label"] or config["sessions"]["timezone"], forbidden=forbidden,
        orders=orders.text, role=role, verify_kind=vkind,
        carried_report_bytes=config["brief"]["carried_report_bytes"],
        carried_total_bytes=config["brief"]["carried_total_bytes"], adjacent=adjacent_kinds(config),
        summary_lang=config["report"]["summary_lang"], external_users=bool(config["compat"]["external_users"]),
        one_command=config["sessions"]["permission_mode"] not in ("auto", "bypassPermissions"),
        rounding=rounding, round_old_base=round_facts[0], round_overlap=round_facts[1], round_stale_base=round_facts[2])
    if kind == "verify":
        vkind = verify_kind(run, task)
        base_sha, how = None, ""
        if is_sha(ref):
            base_sha, how = vbase or verify_base(run, task, ref)
        ci = gather_ci(run, task, attempt, ref)
        with open(os.path.join(PLUGIN_ROOT, "templates", f"verify-{vkind}.md")) as fh:
            method = fh.read().strip()
        where, place = verify_skill(run, ref)
        verifier = briefs.VerifierFacts(
            ref=ref, worker=worker, in_task=in_task, scratch=scratch,
            scratch_archive=os.path.join(run.run_dir, "archive", "scratch", session), run_dir=run.run_dir, base_sha=base_sha,
            base_how=how, base_fail=base_fail, ci=ci, method=method, skill_where=where, skill_place=place,
            proof_required=proof_required(run, tid, attempt), edited_tests=edited)
        return builder(template=brief_template(), verifier=verifier)
    rows = worker_rows
    previous = verified_report(rows, task) if rounding else latest_worker(rows)
    judged = verifier_rows(rows, previous.get("attempt"), history=True) if previous else []
    open_thread = carried_text(rows, task, attempt)
    dependencies = gather_dependencies(run, task)
    tier = tier or (stored_choice(task) or {}).get("tier") or choose(run, task, strict=False).tier
    override = ""
    if any(k.strip().lower() == str(tier).strip().lower() for k in config["models"]["overrides"]):
        override = str(resolve_model(config, tier).get("model") or "")
    mode = advisor_mode(run)
    newest = max((f[0] for f in failure_rows(rows)), default=0)
    worker_facts = briefs.WorkerFacts(
        neutral=run.config["merge"]["neutral_requests"],
        ctx_file=attempt_file(run, tid, attempt, "ctx.json"), mailbox=mailbox_command(run, tid, attempt),
        ask_file=os.path.join(run.wt_dir, f"task-{tid}", names.state_folder(os.path.join(run.wt_dir, f"task-{tid}")), f"ask-{session}.md"), asks=cap,
        revisions=revision_cap(run, task) > 0, require_ran=tuple(require_ran), checks=tuple(checks),
        check_timeout=config["report"]["check_timeout_seconds"], premise=premise, own_base=own_base, target=target,
        proof_dir=proof_folder(run, tid, attempt), workflow=workflow, advisor_mode=mode,
        premise_fresh=bool(str(meta.get("premise") or "").strip() and newest and int_meta(meta, "premise_for") == newest),
        base=base, retry=retry, previous=previous, judged=judged[-1] if judged else None, open_thread=open_thread,
        dependencies=dependencies, tier=tier, override_model=override, grant=config["autonomy"]["grant"],
        always_pause=tuple(config["autonomy"]["always_pause"]))
    return builder(template=brief_template(), worker=worker_facts)


def brief_template():
    path = os.path.join(PLUGIN_ROOT, "templates", "task-brief.md")
    with open(path) as fh:
        template = fh.read()
    assert "{{RESULT_COMMAND}}" in template, f"{path} has no RESULT_COMMAND; the worker could not report"
    return template


def write_brief(run, name, text):
    effect()
    path = os.path.join(run.run_dir, "briefs", name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)
    return path


def render_revision(run, task, attempt, revision, name, folder, old, new, worker, findings, role):
    """The brief of a resumed verifier: the old and the new head, the diff, the worker's new report, the verifier's own
    earlier findings, and the order to recheck: the fixed findings, every VERIFY command and the code the diff touched."""
    report = report_path(run, folder, name)
    edited = tuple(test_edits(run, task, new))
    return briefs.render_revision(briefs.RevisionFacts(
        task=task, attempt=attempt, revision=revision, name=name, folder=folder, old=old, new=new, worker=worker,
        findings=findings, project=run.project, python=sys.executable, tg_path=run.tg_path, db=run.db, run_dir=run.run_dir,
        check_script=os.path.join(PLUGIN_ROOT, "scripts", "launch.py"), mailbox_script=mailbox_script(), report_file=report,
        carried_report_bytes=run.config["brief"]["carried_report_bytes"],
        carried_total_bytes=run.config["brief"]["carried_total_bytes"], edited_tests=edited,
        ci=gather_ci(run, task, attempt, new), summary_lang=run.config["report"]["summary_lang"],
        dropped=tuple(line[len("Dropped: "):] for row in task_rows(run.results_for(task["id"]), attempt, REVISE, history=True)
                      for line in (row.get("body") or "").splitlines() if line.startswith("Dropped: "))))


def carried_text(rows, task, attempt):
    """The text that CONTEXT pastes for the attempt just before this one: each ask with no answer or with an answer that
    no ack settles, the answers to those asks, and the steers with no ack. Settled or open comes from the rows, not from
    the meta (which `launch` prunes), so a settled ask never shows as open. "" when there is none."""
    earlier = sorted({r["attempt"] for r in rows if isinstance(r.get("attempt"), int) and r["attempt"] < attempt})
    if not earlier:
        return ""
    th = Thread(rows, task, earlier[-1], durable=True)
    unacked = {r["id"] for r in th.unacked()}
    parts = []
    for ask in th.asks:
        answer = th.answer_of(ask["id"])
        if answer is None or answer["id"] in unacked:
            parts.append(f"Ask #{ask['id']} ({'OPEN' if answer is None else 'answered, not acked'}):\n"
                         + strip_comments(ask["body"]).strip())
            if answer is not None:
                parts.append(f"Answer #{answer['id']} by {answer['author']}:\n" + strip_comments(answer["body"]).strip())
    parts += [f"Steer #{r['id']} by {r['author']} (not acked):\n" + strip_comments(r["body"]).strip() for r in th.steers
              if r["id"] in unacked]
    if not parts:
        return ""
    return (f"### Open thread of attempt {earlier[-1]}\n\nThese messages were not settled when that attempt ended. "
            "Apply the answers and the steers to this attempt: they are the Manager's. The asks are the earlier worker's own words.\n\n" + "\n\n".join(parts))


def test_edits(run, task, head):
    """The test files of merge_rules.test_edits in the change under review, with the merge rules on. The change is the one that
    the verifier's brief names."""
    rules = current_orders(run).rules
    if not rules["enabled"] or not is_sha(head) or not commit_of(run, head):
        return []
    base, how = verify_base(run, task, head)
    if not base:
        return [f"not known ({how})"]
    return mrules.test_edits(rules, *read_diff(run, base, head),
                             lambda paths: diff_output(run, base, head, "-U0", "--no-color", paths=paths))


def scope_overrun(run, task, head):
    """The files that the change under review writes outside the task's SCOPE. A rename writes both its names."""
    scope = (task.get("meta") or {}).get("scope")
    if not scope or not is_sha(head) or not commit_of(run, head):
        return []
    base, how = verify_base(run, task, head)
    if not base:
        return [f"not known ({how})"]
    entries = mrules.parse_names(diff_output(run, base, head, "--name-status"))
    return outside_scope(scope, [path for status, old, new in entries for path in ((old, new) if status == "R" else (new,))])


def owner_files(run):
    """The files whose values or rules the owner sets; a worker's settings deny edits of them."""
    return [os.path.join(run.run_dir, "standing-orders.md"),
            names.path(run.root, "config"), names.path(run.root, "local")]
