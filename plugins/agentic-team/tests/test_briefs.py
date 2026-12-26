"""The text of the worker, verifier and revision briefs (scripts/briefs.py, scripts/brief_reports.py), from facts written
here: no process, repository or Taskgraph."""

import ast
import dataclasses
import os
import re
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
SCRIPTS = os.path.join(PLUGIN, "scripts")
sys.path.insert(0, SCRIPTS)

import brief_reports  # noqa: E402
import briefs  # noqa: E402
import config  # noqa: E402
import rule_boundaries  # noqa: E402


def read(*path):
    with open(os.path.join(PLUGIN, "templates", *path)) as fh:
        return fh.read()


TEMPLATE = read("task-brief.md")
METHODS = {kind: read(f"verify-{kind}.md").strip() for kind in ("code", "schema", "design-doc")}
HEAD, BASE, ONTO, OLD = "a" * 40, "b" * 40, "c" * 40, "d" * 40
CHECKPOINT = "2026-10-26 10:00 SGT — completed: a; next: b; blocker: none"
REPORT = "/repo/.claude/worktrees/task-1/.agentic-team/report-task-1-1.md"
TG = '"/py" "/tg.py" --db "/tasks.db" --project demo'
MAILBOX = '"/py" "/plugin/mailbox.py" --ctx "/run/inbox/1-1.ctx.json"'


def task(notes="Why: reason.\n- [ ] done", title="Sweep domains", tid=1, **meta):
    return {"id": tid, "title": title, "notes": notes, "meta": {"scope": "src/", "verify": "make test", "estimate": 1, **meta}}


def row(number=1, body="", status="PASS", attempt=1, kind="task"):
    return {"id": number, "body": body, "status": status, "attempt": attempt, "kind": kind}


def role(name="designer", method="Method text.", review="Review text.", skills=()):
    return types.SimpleNamespace(name=name, shown_path=f"/roles/{name}.md", method=method, review=review, skills=list(skills))


COMMON = dict(
    task=task(), attempt=1, session="task-1-1", project="demo", python="/py", tg_path="/tg.py", db="/tasks.db",
    check_script="/plugin/launch.py", mailbox_script="/plugin/mailbox.py", template=TEMPLATE, report_file=REPORT,
    timezone="UTC", forbidden=(), orders="None yet.", role=None, verify_kind="code", carried_report_bytes=3000,
    carried_total_bytes=12000, adjacent=(), summary_lang="en", external_users=False, rounding=False)
WORKER = dict(
    ctx_file="/run/inbox/1-1.ctx.json", mailbox=MAILBOX, ask_file="/repo/.claude/worktrees/task-1/.agentic-team/ask-task-1-1.md",
    asks=3, revisions=False, require_ran=(), checks=(), check_timeout=600, premise=None, own_base=BASE, target="main",
    proof_dir="/run/proof/task-1-1", workflow=None, advisor_mode="off", premise_fresh=False, base=BASE, retry=False,
    previous=None, judged=None, open_thread="", dependencies=(), tier="implementation", override_model="", grant="",
    always_pause=())
VERIFIER = dict(
    ref=HEAD, worker=row(1, f"Task: 1\nStatus: PASS\nHead: {HEAD}\nFiles: out.txt\n"), in_task=False,
    scratch=".agentic-team-scratch", scratch_archive="/run/archive/scratch/verify-1-1", run_dir="/run", base_sha=BASE,
    base_how="the task's base meta", base_fail=None, ci=None, method=METHODS["code"], skill_where=None, skill_place="",
    proof_required=True, edited_tests=())


def build(kind, changes):
    nested = WORKER if kind == "task" else VERIFIER
    part = briefs.WorkerFacts if kind == "task" else briefs.VerifierFacts
    outer = {**COMMON, **{k: v for k, v in changes.items() if k not in nested}}
    if kind == "verify":
        outer["session"] = changes.get("session", "verify-1-1")
    inner = part(**{**nested, **{k: v for k, v in changes.items() if k in nested}})
    return briefs.BriefFacts(**outer, **{"worker" if kind == "task" else "verifier": inner})


def brief(**changes):
    return briefs.render(build("task", changes))


def verify_brief(**changes):
    return briefs.render(build("verify", changes))


def section(text, name):
    match = re.search(rf"(?ms)^## {name}\n\n(.*?)(?=^## |\Z)", text)
    return match.group(1).strip() if match else None


def flat(text):
    return " ".join(text.split())


class BriefTest(unittest.TestCase):
    def test_the_sections_come_in_order_and_every_placeholder_is_filled(self):
        for text in (brief(), verify_brief()):
            self.assertEqual(re.findall(r"(?m)^## (.*)$", text),
                             ["GOAL", "SCOPE", "CONTEXT", "ACCEPTANCE", "VERIFY", "TIMEBOX", "FORBIDDEN", "AUTONOMY", "ROLE",
                              "STANDING ORDERS", "MAILBOX", "REPORT"])
            self.assertNotIn("{{", text)
            self.assertNotIn("SendMessage", text)
            self.assertLess(text.index("## AUTONOMY"), text.index("## ROLE"))
            self.assertLess(text.index("## ROLE"), text.index("## STANDING ORDERS"))
            self.assertLess(text.index("## STANDING ORDERS"), text.index("## MAILBOX"))
            self.assertLess(text.index("## MAILBOX"), text.index("## REPORT"))
            self.assertTrue(text.startswith("# Task 1 — Sweep domains\n\nProject: demo\nTime zone: UTC\n"), text[:80])
            self.assertIn(f'- Task: `{TG} show 1` (read only)', text)
        self.assertEqual(section(brief(timezone="SGT"), "TIMEBOX"), "2 hours (twice the 1-hour estimate)")
        self.assertIn("Time zone: SGT", brief(timezone="SGT"))
        self.assertEqual(section(brief(task=task(estimate="soon")), "TIMEBOX"), "2 hours (no estimate set)")

    def test_label_lines_stay_in_goal(self):
        notes = "Why: list stale domains.\nServes: the ops team.\nPurpose: tidy up the registry.\n\n- [ ] every domain listed"
        text = brief(task=task(notes))
        self.assertEqual(section(text, "GOAL"),
                         "Sweep domains. Why: list stale domains. Serves: the ops team. Purpose: tidy up the registry.")
        self.assertEqual(section(text, "ACCEPTANCE"), "- every domain listed")

    def test_known_labels_become_acceptance_lines(self):
        notes = ("Why: list stale domains.\nExit test: pytest passes\nexit tests: lint passes\n"
                 "Acceptance: reviewed by a person\n- [x] checked item")
        text = brief(task=task(notes))
        self.assertEqual(section(text, "GOAL"), "Sweep domains. Why: list stale domains.")
        self.assertEqual(section(text, "ACCEPTANCE"),
                         "- pytest passes\n- lint passes\n- reviewed by a person\n- checked item")

    def test_forbidden_lists_the_config_lines_or_says_none(self):
        text = brief(forbidden=("do not touch the lockfile", "send nothing"))
        self.assertEqual(section(text, "FORBIDDEN"), "- do not touch the lockfile\n- send nothing")
        for gone in ("Shared-file rules", "Supplemental plan", "Consultants", "Session:"):
            self.assertNotIn(gone, text)
        self.assertEqual(section(brief(), "FORBIDDEN"), "None beyond the worker rules.")

    def test_scope_names_the_adjacent_kinds_of_the_project(self):
        self.assertEqual(section(brief(), "SCOPE"), "src/")
        self.assertNotIn("Adjacent changes", verify_brief())
        kinds = tuple((k, config.ADJACENT_KINDS[k]) for k in ("lower-ratchet", "own-lint"))
        scope = section(brief(adjacent=kinds), "SCOPE")
        self.assertEqual(scope, "src/\n\nAlso allowed outside SCOPE, nothing more: `lower-ratchet`: "
                         f"{config.ADJACENT_KINDS['lower-ratchet']}; `own-lint`: {config.ADJACENT_KINDS['own-lint']}. List each "
                         "such change under `Deviations:` as `adjacent: <kind>: <path>`.")
        self.assertIn("`lower-ratchet`: only lower a baseline, ratchet or allow-list count; never raise it and never add an entry; "
                      "`own-lint`: fix lint or format errors", scope)
        self.assertNotIn("stale-exemption", scope)
        text = verify_brief(adjacent=kinds)
        self.assertIn("### Adjacent changes\n\nThe project allows these changes outside SCOPE, nothing more: `lower-ratchet`: only lower",
                      text)
        self.assertIn("Check that each `adjacent: <kind>: <path>` line under the worker's `Deviations:` is of an allowed kind and "
                      "the change does only that. Any other change outside SCOPE is a blocking issue.", text)
        self.assertNotIn("stale-exemption", text)

    def test_the_four_scope_kinds_of_an_own_change_go_into_both_briefs(self):
        names = ("own-dependents", "own-registry", "convention-place", "moved-path")
        kinds = tuple((k, config.ADJACENT_KINDS[k]) for k in names)
        scope, text = section(brief(adjacent=kinds), "SCOPE"), verify_brief(adjacent=kinds)
        for kind, words in (("own-dependents", "change a caller, test, fixture, generated file, doc or API sample"),
                            ("own-registry", "never an exemption, a baseline row or an allow-list entry"),
                            ("convention-place", "put new code in the file where the repository's conventions place it"),
                            ("moved-path", "`git grep` finds that code in exactly one other place")):
            with self.subTest(kind=kind):
                for held in (scope, text):
                    self.assertIn(f"`{kind}`: ", held)
                    self.assertIn(words, held)
        self.assertNotIn("lower-ratchet", scope)

    def test_the_base_of_a_first_attempt_and_of_a_retry(self):
        context = section(brief(), "CONTEXT")
        self.assertIn(f"- Base commit: {BASE}. Your worktree is already at the base commit `{BASE}`, on branch "
                      f"`worktree-task-1`. Do not reset it or check out another commit. If `git rev-parse HEAD` is not `{BASE}`, "
                      "report BLOCKED and change nothing.\n- Last checkpoint: None", context)
        retry = section(brief(retry=True, attempt=2), "CONTEXT")
        self.assertIn(f"- Attempt 2. Your worktree is at `{BASE}` on branch `worktree-task-1`. It holds the commits of the "
                      "earlier attempts of this task. Read the previous report under UPSTREAM and build on it; do not redo what "
                      "passed. Do not reset the worktree or check out another commit. If "
                      f"`git rev-parse HEAD` is not `{BASE}`, report BLOCKED and change nothing.", retry)
        self.assertNotIn("Base commit:", retry)
        self.assertNotRegex(brief(retry=True), r"git (reset|checkout(?! -- <file>)|switch)")

    def test_autonomy_names_the_grant_and_the_pauses(self):
        self.assertEqual(section(brief(), "AUTONOMY"),
                         "- Standing grant: None. Report product decisions as BLOCKED.\n- Always pause for: None")
        self.assertEqual(section(brief(grant="ship docs", always_pause=("money", "data")), "AUTONOMY"),
                         "- Standing grant: ship docs\n- Always pause for: money; data")
        self.assertEqual(section(verify_brief(), "AUTONOMY"), "- None. You judge the output; you decide nothing.")

    def test_the_report_names_the_file_and_the_two_commands(self):
        report = section(brief(), "REPORT")
        self.assertTrue(report.startswith("Write your report with the Write tool to this file"), report)
        self.assertIn(f"`{REPORT}`", report)
        check = (f'"/py" "/plugin/launch.py" check-report "{REPORT}" --mailbox "/run/inbox/1-1.ctx.json" --acceptance 1 '
                 f'--base {BASE} --target "main" --proof-dir "/run/proof/task-1-1" --proof')
        self.assertIn(f"\n`{check}`\n", report)
        self.assertLess(report.index("check-report"), report.index("report --status"))
        self.assertIn(f'```sh\n{MAILBOX} report --status <STATUS> --body-file "{REPORT}"\n```', report)
        self.assertNotIn("result add", report)
        self.assertNotIn("<<", report)
        self.assertNotIn("<your report>", report)
        self.assertIn("Then run this one command, once. Replace `<STATUS>` with `PASS`, `ISSUES`, or\n`BLOCKED`.", report)
        self.assertTrue(report.endswith("follow the Report\nsection of your agent instructions."))
        self.assertIn("does not exist in your worktree", report)
        self.assertIn("`Asked:`", report)
        self.assertIn('--acceptance 3 --base ', section(brief(task=task("Why: x.\n- [ ] one\n- [ ] two\n- [ ] three")), "REPORT"))

    def test_the_verifier_report_is_checked_and_filed_by_the_verifier_commands(self):
        report = section(verify_brief(), "REPORT")
        self.assertIn(f'\n`"/py" "/plugin/launch.py" check-report "{REPORT}" --verifier`\n', report)
        self.assertIn(f'"/py" "/plugin/mailbox.py" file-verify --tg "/tg.py" --db "/tasks.db" --project demo --task 1 --attempt 1 '
                      f'--by verify-1-1 --status <STATUS> --body-file "{REPORT}" --run-dir "/run"', report)
        self.assertIn("Add a `Verdict:` line after `Status:`", report)
        self.assertIn("does not start with `blocking:`", report)
        for absent in ("--acceptance", "--proof", "--require-ran", "`Asked:`", "--python", "--mailbox"):
            self.assertNotIn(absent, report)

    def test_the_summary_line_and_its_language(self):
        report = section(brief(), "REPORT")
        self.assertIn("Add a `Summary:` line after `Status:`", report)
        self.assertIn("Write the `Summary:` line in English.", report)
        self.assertNotIn("Chinese", report)
        self.assertIn("Write the `Summary:` line in Chinese.", section(brief(summary_lang="zh"), "REPORT"))
        verify = section(verify_brief(summary_lang="zh"), "REPORT")
        self.assertIn("Add a `Summary:` line after `Verdict:`", verify)
        self.assertIn("Write the `Summary:` line in Chinese.", verify)

    def test_the_check_command_has_the_ran_prefixes_and_the_checks(self):
        command = section(brief(require_ran=("reuse:", "mutation:")), "REPORT")
        self.assertIn(' --require-ran "reuse:" --require-ran "mutation:"', command)
        command = section(brief(checks=("make lint",), check_timeout=90), "REPORT")
        self.assertIn(' --check="make lint" --check-timeout 90', command)
        command = section(brief(checks=("make lint", "python docs/check_refs.py"), check_timeout=90), "REPORT")
        self.assertIn(' --check="make lint" --check="python docs/check_refs.py" --check-timeout 90', command)
        self.assertNotIn("--check=", brief())
        self.assertNotIn("--require-ran", brief())

    def test_the_bash_timeout_of_the_checks(self):
        text = flat(brief(checks=("a", "b"), check_timeout=100))
        self.assertIn("Run this command with a Bash timeout of at least 260 seconds (the sum of the check timeouts, 200, "
                      "plus 60 seconds of margin), or in the background and watch it with Monitor.", text)
        self.assertNotIn("the foreground at most", text)
        text = flat(brief(checks=("a",), check_timeout=600))
        self.assertIn("a Bash timeout of at least 660 seconds", text)
        self.assertIn("Bash allows 600 seconds in the foreground at most, so use the background here", text)
        self.assertNotIn("the foreground at most", flat(brief(checks=("a",), check_timeout=540)))
        self.assertNotIn("Bash timeout", brief())

    def test_the_base_and_target_of_check_report(self):
        self.assertNotIn("--target", brief(target=""))
        self.assertIn(f" --base {BASE} --proof-dir ", brief(target=""))
        self.assertNotIn("--base", section(brief(own_base=""), "REPORT"))
        self.assertNotIn("--target", section(brief(own_base=""), "REPORT"))

    def test_proof_is_for_a_code_task_and_the_folder_for_every_kind(self):
        report = section(brief(), "REPORT")
        self.assertIn(' --proof-dir "/run/proof/task-1-1" --proof`\n', report.split("check-report", 1)[1])
        self.assertIn("Put the files for `Proof:` in `/run/proof/task-1-1` and write their absolute path.", report)
        self.assertIn("a `PASS` report of a code task with no valid `Proof:` line, ", flat(report).replace("  ", " "))
        for kind in ("design-doc", "schema"):
            report = section(brief(verify_kind=kind), "REPORT")
            self.assertIn(' --proof-dir "/run/proof/task-1-1"`\n', report)
            self.assertNotIn(" --proof`", report)

    def test_a_premise_has_its_line_and_requires_a_premise_ran_line(self):
        text = brief(premise="the cause is the cache")
        self.assertIn("\n- PREMISE: Test this premise before any fix: the cause is the cache Make the one observation that would "
                      "come out differently if it were false, before you change anything, and report `premise: held|false: "
                      "<evidence>` under `Ran:` (read `principles:attack-the-premise`). If it is false, do "
                      "not fix on it: report ISSUES with the evidence.\n", text)
        self.assertIn(' --require-ran "premise:"', section(text, "REPORT"))
        self.assertNotIn("PREMISE", brief())

    def test_the_advisor_line_of_builtin_mode(self):
        self.assertNotIn("ADVISOR", brief(advisor_mode="builtin"))
        high = brief(advisor_mode="builtin", task=task(risk="high"))
        self.assertIn("\n- ADVISOR: Consult the advisor (the advisor tool) on the plan, the rehearsal and the rollback before the "
                      "irreversible step; report `advisor: <verdict in one line>` under `Ran:`.", high)
        fresh = brief(advisor_mode="builtin", premise_fresh=True)
        self.assertIn("\n- ADVISOR: Consult the advisor (the advisor tool) before your first change; report `advisor: <verdict in "
                      "one line>` under `Ran:`. If your verdict differs from the advice, say why under `Deviations:`.\n", fresh)
        self.assertIn("before your first change and on the plan", brief(advisor_mode="builtin", premise_fresh=True,
                                                                       task=task(risk="high")))
        for mode in ("off", "agent"):
            self.assertNotIn("ADVISOR", brief(advisor_mode=mode, premise_fresh=True, task=task(risk="high")))
        self.assertNotIn("ADVISOR", verify_brief(task=task(risk="high")))

    def test_the_compat_line_of_a_code_task(self):
        text = brief()
        self.assertIn("\n- COMPAT: no external users: apply principles:no-compat-layers everywhere (read "
                      "`principles:no-compat-layers`)\n", text)
        for text in (brief(external_users=True), verify_brief(external_users=True)):
            self.assertIn("- COMPAT: the documented public interface keeps the old form for one release; everything else "
                          "follows principles:no-compat-layers (read", text)
            self.assertNotIn("no external users", text)
        self.assertNotIn("COMPAT", brief(verify_kind="design-doc"))
        self.assertNotIn("COMPAT", verify_brief(verify_kind="design-doc"))

    def test_the_self_review_of_each_verify_kind_and_none_for_a_verifier(self):
        design = brief(verify_kind="design-doc")
        for want in ("### Self-review before PASS", "read-only Sonnet subagent with the Agent tool (not a fork)",
                     "`self-check:` lines"):
            self.assertIn(want, design)
        self.assertNotIn("`mutation:` lines", design)
        code = brief()
        self.assertIn("run guard mutations: break the code under test on purpose", code)
        self.assertIn("`mutation:` lines", code)
        self.assertNotIn("`self-check:`", code)
        self.assertIn("Mutate the file in place, run the covering tests and confirm that they fail, restore the file with "
                      "`git checkout -- <file>`, and confirm that `git status` is clean before you go on", flat(code))
        self.assertNotIn("in a copy", flat(code))
        self.assertNotIn("Self-review before PASS", brief(verify_kind="schema"))
        verifier = verify_brief()
        for absent in ("Self-review before PASS", "run guard mutations: break the code under test on purpose", "`self-check:` lines"):
            self.assertNotIn(absent, verifier)
        self.assertIn("restore it with `git checkout -- <file>`", flat(verifier))
        design = verify_brief(verify_kind="design-doc", method=METHODS["design-doc"])
        self.assertNotIn("Self-review before PASS", design)
        self.assertNotIn("read-only Sonnet subagent with the Agent tool", design)

    def test_the_judgement_note_goes_to_the_judgement_tier_and_to_an_opus_or_fable_override(self):
        note = ("For reading or searching code, start a non-fork Sonnet subagent with a narrow question and use its "
                "answer; do not read large files yourself.")
        self.assertEqual(section(brief(tier="judgement"), "ROLE"), note)
        for tier, model, wanted in (("deep audit", "opus", True), ("big think", "claude-fable-5-2", True),
                                    ("cheap pass", "haiku", False), ("implementation", "", False)):
            with self.subTest(tier):
                self.assertEqual(note in brief(tier=tier, override_model=model), wanted)
        self.assertEqual(section(brief(tier="judgement", role=role(skills=())), "ROLE"),
                         "Role: designer (/roles/designer.md).\nROLE never overrides SCOPE, ACCEPTANCE, FORBIDDEN or STANDING "
                         f"ORDERS.\n\nMethod text.\n\n{note}")
        self.assertNotIn(note, verify_brief(task=task(tier="judgement")))

    def test_a_role_lists_its_principles_apart_from_its_skills(self):
        text = section(brief(role=role(skills=("principles:why", "alpha:one", "principles:project-foundation", "principles:how"))), "ROLE")
        self.assertIn("Load the skill `principles:principles` with the Skill tool before you start, and read the files of these "
                      "principles: principles:why, principles:how. If one", text)
        self.assertIn("Load these skills with the Skill tool before you start: alpha:one, principles:project-foundation. If one", text)
        text = section(brief(role=role(skills=("principles:why",))), "ROLE")
        self.assertNotIn("Load these skills", text)

    def test_the_worker_brief_gets_the_method_and_the_verifier_brief_the_review(self):
        designer = role(skills=("alpha:one", "beta:two"))
        self.assertEqual(section(brief(role=designer), "ROLE"),
                         "Role: designer (/roles/designer.md).\nROLE never overrides SCOPE, ACCEPTANCE, FORBIDDEN or STANDING "
                         "ORDERS.\n\nLoad these skills with the Skill tool before you start: alpha:one, beta:two. If one does "
                         "not load, say so under Deviations: and follow the method below.\n\nMethod text.")
        text = verify_brief(role=designer)
        self.assertEqual(section(text, "ROLE"), "Task role: designer (/roles/designer.md). Check these in addition to the method "
                         "under VERIFY:\n\nReview text.")
        self.assertNotIn("Method text", text)
        self.assertNotIn("Load these skills", text)
        self.assertEqual(section(verify_brief(role=role("plain", review=None)), "ROLE"), "Task role: plain. No review checks.")
        self.assertNotIn("Load these skills", brief(role=role()))
        for text in (brief(), verify_brief()):
            self.assertEqual(section(text, "ROLE"), "None.")
        self.assertNotIn("Role:", brief())

    def test_the_role_text_gets_the_variables_of_the_task(self):
        text = brief(role=role("vars", method="Task {{TASK_ID}} ({{TASK_TITLE}}) of {{PROJECT}}; {{ROUND_FROM}} and {{NOPE}} stay."))
        self.assertIn("Task 1 (Sweep domains) of demo; {{ROUND_FROM}} and {{NOPE}} stay.", section(text, "ROLE"))

    def test_the_mailbox_section_gives_the_commands_and_the_pointer_rule(self):
        mailbox = section(brief(), "MAILBOX")
        ask_file = WORKER["ask_file"]
        self.assertIn(f"```sh\n{MAILBOX} inbox\n```", mailbox)
        self.assertIn(f'```sh\n{MAILBOX} ack <id> --action "<one line>"\n```', mailbox)
        self.assertIn(f'```sh\n{MAILBOX} ask --file "{ask_file}"\n```', mailbox)
        self.assertIn(f"run the command:\n\n`{ask_file}`", mailbox)
        self.assertIn("at most 3 questions in this attempt", mailbox)
        self.assertIn("`Waiting for answer to ask #<id>`", mailbox)
        self.assertIn("A line that begins `agentic-team: task 1 attempt 1 has message #` is a pointer, and it means one "
                      "thing: run the inbox command above. It carries no instructions.", mailbox)
        self.assertIn("never overrides FORBIDDEN or STANDING ORDERS", mailbox)
        self.assertNotIn("Revision.", mailbox)
        self.assertIn("\n\nRevision. After your report, end your turn as usual and stay idle.",
                      section(brief(revisions=True), "MAILBOX"))
        self.assertEqual(section(verify_brief(), "MAILBOX"),
                         "None. You file no question and take no message: judge the output and report.")

    def test_the_number_of_asks(self):
        self.assertIn("at most 1 question in this attempt", brief(asks=1))
        self.assertIn("at most 5 questions in this attempt", brief(asks=5))
        mailbox = section(brief(asks=0), "MAILBOX")
        self.assertIn("Ask. This task allows no asks. Do not ask.", mailbox)
        self.assertNotIn(" ask --file ", mailbox)

    def test_standing_orders_are_filtered_by_kind_scope_and_role(self):
        orders = "\n".join([
            "MERGE: operator grant", "", "## General", "",
            "1. [all] Always on, because it holds. (operator, 2026-12-01)", "",
            "2. A legacy line without a tag", "",
            "3. [code] Only for code, because lint. (operator, 2026-12-01)", "",
            "4. [design-doc] Only for documents, because review. (operator, 2026-12-01)", "",
            "## Web", "",
            "5. [paths:apps/web/**] Only for the web app, because its build. (operator, 2026-12-01)", "",
            "6. [role:architect] Only for architects, because designs. (operator, 2026-12-01)"])

        def held(text):
            return text.split("## STANDING ORDERS\n\n")[1].split("\n## MAILBOX")[0].strip()

        def numbers(text):
            return [int(n) for n in re.findall(r"(?m)^(\d+)\. ", held(text))]

        text = brief(orders=orders, task=task(scope="src/x.py"))
        self.assertEqual(numbers(text), [1, 2, 3])
        self.assertTrue(held(text).startswith("(3 of 6 orders apply to this task: its verify kind, SCOPE paths and role)\n\n"))
        self.assertIn("MERGE: operator grant", text)
        web = task(scope="apps/web/src/a.ts")
        self.assertEqual(numbers(brief(orders=orders, task=web)), [1, 2, 3, 5])
        self.assertEqual(numbers(brief(orders=orders, task=task(scope="docs/design/x.md"), verify_kind="design-doc")), [1, 2, 4])
        self.assertEqual(numbers(brief(orders=orders, verify_kind="design-doc", role=role("architect"))), [1, 2, 4, 6])
        verifier = verify_brief(orders=orders, task=web)
        self.assertEqual(numbers(verifier), [1, 2, 3, 5])
        self.assertIn("(4 of 6 orders apply to this task", verifier)
        unscoped = "1. one\n\n2. two\n\nMERGE: x"
        text = brief(orders=unscoped)
        self.assertEqual(held(text), unscoped)
        self.assertNotIn("orders apply", text)

    def test_the_workflow_lines_of_a_stage_task(self):
        record = {"workflow": "feature", "stages": [{"id": "spec"}, {"id": "build"}]}
        stage = {**task(stage="build", workflow_notes="one\ntwo"), "parent": 9}
        flow = briefs.Workflow(record, (("spec", 3, "did it", "a.md", "f" * 40), ("other", 4, "", "", "")))
        self.assertIn("\n- Workflow: feature #9, stage build (2 of 2)\n- Upstream spec #3: did it; Files: a.md; Head fffffff\n"
                      "- Workflow notes: one\n  two\n", brief(task=stage, workflow=flow))
        self.assertIn("\n- Workflow: feature #9, stage elsewhere\n",
                      brief(task={**task(stage="elsewhere"), "parent": 9}, workflow=briefs.Workflow(record, ())))
        self.assertNotIn("Workflow", brief())


class UpstreamTest(unittest.TestCase):
    """CONTEXT of a worker: the earlier attempt, the verifier on it, the open thread and the dependencies."""

    def test_the_previous_attempt_and_its_checkpoint(self):
        previous = row(3, f"Task: 2\nIssues: broken\nCheckpoint: {CHECKPOINT}\n", "ISSUES")
        context = section(brief(previous=previous), "CONTEXT")
        self.assertIn("### Previous attempt (result #3, ISSUES, attempt 1)\n\nStart from this report. Fix what it lists; do "
                      "not redo what passed.\n\nTask: 2\nIssues: broken\n", context)
        self.assertIn(f"Last checkpoint: {CHECKPOINT}", context)
        self.assertIn(f"[full report, with any Ran log: result #3; print it with `{TG} result ls 1 --kind task --attempt 1`]", context)
        self.assertIn("Last checkpoint: None", brief(previous=row(3, "Status: ISSUES\nCheckpoint:\n", "ISSUES")))

    def test_the_verifier_report_on_the_previous_attempt(self):
        judged = row(4, "Task: 1\nStatus: ISSUES\nVerdict: verify-failed\nRan:\n- VRAN `make`\nIssues: blocking: x\n",
                     "ISSUES", kind="verify")
        context = section(brief(previous=row(3, "Status: PASS\n"), judged=judged), "CONTEXT")
        self.assertIn("### Verifier report on the previous attempt (result #4, ISSUES, attempt 1)\n\nThe verifier's findings on "
                      "that attempt. Fix each blocking one.\n\nStatus: ISSUES\nVerdict: verify-failed\nIssues: blocking: x\n", context)
        self.assertNotIn("VRAN", context)
        self.assertIn(f"result ls 1 --kind verify --attempt 1`]", context)

    def test_dependencies_are_a_report_a_decision_or_nothing(self):
        report = row(1, "Task: 7\nStatus: PASS\nFiles: base.txt\n")
        deps = (briefs.Dependency(7, "Build base", "done", False, report=report),
                briefs.Dependency(8, "Which API?", "done", True, "Options: REST or RPC. <!-- hidden -->"),
                briefs.Dependency(9, "Empty", "open", True),
                briefs.Dependency(10, "Silent", "done", False))
        context = section(brief(dependencies=deps), "CONTEXT")
        self.assertIn("### Upstream #7: Build base (done)\n\nresult #1, PASS, attempt 1\n\nStatus: PASS\nFiles: base.txt\n", context)
        self.assertIn(f"result ls 7 --kind task --attempt 1", context)
        self.assertIn("### Decision #8: Which API? (done)\n\nOptions: REST or RPC.\n", context)
        self.assertNotIn("hidden", context)
        self.assertIn("### Decision #9: Empty (open)\n\nNo notes on file.", context)
        self.assertIn("### Upstream #10: Silent (done)\n\nNo report on file.", context)

    def test_an_open_thread_comes_between_the_reports_and_the_dependencies(self):
        context = section(brief(previous=row(3, "Status: ISSUES\n", "ISSUES"), open_thread="### Open thread of attempt 1\n\nx",
                                dependencies=(briefs.Dependency(10, "Silent", "done", False),)), "CONTEXT")
        self.assertLess(context.index("### Previous attempt"), context.index("### Open thread of attempt 1\n\nx"))
        self.assertLess(context.index("### Open thread"), context.index("### Upstream #10"))

    def test_a_round_tells_the_worker_the_commits_and_carries_the_verified_attempt(self):
        meta = dict(round="rebase", round_from=HEAD, round_onto=ONTO, round_verdict="test-verified")
        rebase = role("rebase", method="Run `{{ROUND_REBASE}}`. Kind {{ROUND_KIND}}, from {{ROUND_FROM}}, onto {{ROUND_ONTO}}, "
                      "old {{ROUND_OLD_BASE}}, verdict {{ROUND_VERDICT}}. Files that both sides changed: {{ROUND_OVERLAP}}.",
                      review="Run `git range-diff {{ROUND_OLD_BASE}}..{{ROUND_FROM}} {{ROUND_ONTO}}..<head>`.")
        judged = row(4, "Status: PASS\nVerdict: test-verified\nIssues: none\n", kind="verify")
        changes = dict(task=task("Why: domains drift.\n\nStart from origin/old-base.\n- [ ] match", **meta), rounding=True, attempt=2,
                       round_old_base=OLD, round_overlap=("f.txt",), role=rebase)
        text = brief(**changes, previous=row(1, "Status: PASS\nCheckpoint: c\n"), judged=judged, premise="p", base=HEAD,
                     retry=True, tier="judgement")
        self.assertIn(f"Run `git rebase {ONTO}`. Kind rebase, from {HEAD}, onto {ONTO}, old {OLD}, verdict test-verified. "
                      "Files that both sides changed: `f.txt`.", section(text, "ROLE"))
        self.assertTrue(section(text, "ROLE").endswith("`f.txt`."))  # no judgement note in a round
        goal = section(text, "GOAL")
        self.assertTrue(goal.startswith(
            f"This attempt is a `rebase` round: the change passed at `{HEAD}`; ROLE says what this round does to it. The task "
            "text below says what the change is for. Any branch, base, target or commit it names comes from an earlier attempt "
            "and does not apply: ROLE's commits win.\n\nSweep domains. Why: domains drift."), goal)
        self.assertLess(goal.index("ROLE's commits win"), goal.index("origin/old-base"))
        self.assertIn(f"Attempt 2, a `rebase` round. Your worktree is at `{HEAD}` on branch `worktree-task-1`: the head that "
                      f"passed. If `git rev-parse HEAD` is not `{HEAD}`, report BLOCKED and change nothing. ROLE names the one "
                      "command that moves the branch in this round; run it as ROLE says, and nothing else that moves the branch. "
                      "Do not push.", text)
        self.assertIn(f"### The verified attempt (result #1, PASS, attempt 1)\n\nThis change passed with verdict test-verified at "
                      f"`{HEAD}`. Keep it as it is.", text)
        self.assertIn("### Verifier report on the verified attempt (result #4, PASS, attempt 1)\n\nStatus: PASS\n"
                      "Verdict: test-verified\nIssues: none\n", text)
        self.assertIn("Last checkpoint: c", text)
        for absent in ("{{ROUND_", "--proof", "valid `Proof:` line", "Put the files for `Proof:`", "Self-review before PASS",
                       "PREMISE"):
            self.assertNotIn(absent, text)
        verifier = verify_brief(**changes)
        self.assertEqual(section(verifier, "ROLE"), "Task role: rebase (/roles/rebase.md). Check these in addition to the method "
                         f"under VERIFY:\n\nRun `git range-diff {OLD}..{HEAD} {ONTO}..<head>`.")

    def test_the_rebase_command_of_a_round(self):
        meta = dict(round_from=HEAD, round_onto=ONTO)
        values = briefs.round_values(meta, "", (), "")
        self.assertEqual((values["ROUND_REBASE"], values["ROUND_OLD_BASE"], values["ROUND_OVERLAP"], values["ROUND_VERDICT"],
                          values["ROUND_KIND"]), (f"git rebase {ONTO}", "unknown", "none", "unknown", ""))
        self.assertEqual(briefs.round_values(meta, OLD, (), BASE)["ROUND_REBASE"], f"git rebase --onto {ONTO} {BASE}")
        lost = briefs.round_values({"round_from": HEAD}, "", (), "")
        self.assertEqual((lost["ROUND_ONTO"], lost["ROUND_REBASE"]), ("unknown", "git rebase unknown"))
        many = tuple(f"f{i}" for i in range(31))
        self.assertTrue(briefs.round_values(meta, OLD, many, "")["ROUND_OVERLAP"].endswith("`f29`, and 1 more"))
        self.assertNotIn("more", briefs.round_values(meta, OLD, many[:30], "")["ROUND_OVERLAP"])

    def test_an_upstream_report_is_ranked_by_the_files_that_scope_names(self):
        def dep(number, files):
            body = f"Status: PASS\nFiles: {files}\nIssues: blocking: " + str(number) * 700
            return briefs.Dependency(number, f"Base {number}", "done", False, report=row(number, body))

        context = section(brief(dependencies=(dep(1, "docs/a.md"), dep(2, "docs/b.md"), dep(3, "src/api/shared.py")),
                                carried_report_bytes=1000, carried_total_bytes=1200,
                                task=task(scope="Write src/api/. Do not touch docs/.")), "CONTEXT")
        self.assertIn("3" * 700, context)
        self.assertNotIn("1" * 700, context)
        omitted = context[context.index("### Reports not shown"):]
        self.assertIn("Upstream #1: Base 1: result #1, PASS, attempt 1", omitted)
        self.assertNotIn("Upstream #3: Base 3: result", omitted)


class VerifierTest(unittest.TestCase):
    def test_goal_scope_and_the_output_under_review(self):
        text = verify_brief()
        self.assertEqual(section(text, "GOAL"), "Judge whether the output of task 1 (Sweep domains) meets every ACCEPTANCE line. "
                         "Check the real artifact, not the worker's report. Do not fix anything.")
        self.assertEqual(section(text, "SCOPE"), "Read only. You run in your own worktree. Change nothing: do not edit, commit, "
                         "or delete anything. You may write only your report file, which REPORT names, and new files and folders "
                         "in .agentic-team-scratch/; delete nothing there either.")
        context = section(text, "CONTEXT")
        self.assertIn(f"Output under review: {HEAD}. Your worktree is already at `{HEAD}`. Do not check out another commit. "
                      f"If `git rev-parse HEAD` is not `{HEAD}`, report BLOCKED.", context)
        self.assertNotRegex(text, r"git checkout(?! -- <file>)")
        self.assertIn("### Worker report (result #1, PASS, attempt 1)", context)
        self.assertIn("Files: out.txt", context)
        self.assertIn("Last checkpoint: None", context)

    def test_the_task_seat_is_read_only_in_the_task_worktree(self):
        scratch = "/run/scratch/verify-1-1"
        text = verify_brief(in_task=True, scratch=scratch)
        self.assertEqual(section(text, "SCOPE"), "Read only. You run in the task worktree, where the task session waits. Change "
                         "nothing there: do not edit, commit, stash or delete anything; a change to a tracked file, or a new "
                         "file that git does not ignore, is your error, and run.py puts it aside before the task session "
                         "resumes. You may write only your report file, which REPORT names, and new files and folders in "
                         f"`{scratch}/` (outside the repository, so the task's test runner never collects them); delete "
                         "nothing there either.")
        context = section(text, "CONTEXT")
        self.assertIn(f"Output under review: {HEAD}. You run in the task worktree `.claude/worktrees/task-1`, at `{HEAD}`, while "
                      "the task session that made the change is idle there and waits for your verdict. Read only: do not edit, "
                      "check out, reset, stash, commit or delete anything, and run every git command as `git "
                      "--no-optional-locks ...`, so that you leave no index lock for the worker. If "
                      f"`git --no-optional-locks rev-parse HEAD` is not `{HEAD}`, report BLOCKED.", context)
        self.assertIn(f"in `{scratch}/base`: `run` checked it out for you as a git worktree", context)
        self.assertIn(f"`run` removes `{scratch}` after the task's worktree is removed", context)
        self.assertIn("in `/run/archive/scratch/verify-1-1`. ", context)
        self.assertNotIn("removes it with the worktree", context)
        for absent in ("mkdir -p", ".agentic-team-scratch/base"):
            self.assertNotIn(absent, context)

    def test_the_base_commit_and_the_checkout_of_it(self):
        context = section(verify_brief(), "CONTEXT")
        self.assertIn(f"\n- Base commit: {BASE} (the task's base meta). Head commit: {HEAD}. The change under review is "
                      f"`git diff {BASE} {HEAD}`; `git log --oneline {BASE}..{HEAD}` lists its commits. To run anything at the "
                      "base commit, first run every check of the head commit (the head's own test suites and the VERIFY "
                      "commands). Only then run the base-side checks, and only those, "
                      f"in `.agentic-team-scratch/base`: `run` checked it out for you as a git worktree at `{BASE}`, so git "
                      "commands work there. Do not edit its tracked files. Install what the run needs there", context)
        self.assertLess(context.index("first run every check of the head commit"), context.index("Only then run the base-side"))
        for want in ("Leave it in place", "`run` removes it with the worktree. ", "Never check out, reset, or add a worktree."):
            self.assertIn(want, context)
        for absent in ("git archive", "&&", "mkdir -p", "Delete the export", "mktemp"):
            self.assertNotIn(absent, context)
        self.assertNotRegex(verify_brief(), r"git (reset|checkout(?! -- <file>)|switch)")

    def test_a_base_that_could_not_be_checked_out_is_exported(self):
        text = verify_brief(base_fail="no room")
        self.assertIn("`run` could not check the base out for you (no room), so export it read only: run "
                      "`mkdir -p .agentic-team-scratch/base` in one call, then "
                      f"`git archive {BASE} | tar -x -C .agentic-team-scratch/base` in the next (the pipe is fine). The export has "
                      "no `.git`, so a check that calls git cannot run there: say so under Ran:. ", text)

    def test_no_base_commit(self):
        context = section(verify_brief(base_sha=None, base_how="no merge base"), "CONTEXT")
        self.assertIn(f"\n- Base commit: unknown (no merge base). Head commit: {HEAD}. Judge the head against ACCEPTANCE alone; "
                      "skip the steps that need the base commit and say so under Ran:.", context)
        context = section(verify_brief(ref="sums.txt abc", base_sha=None), "CONTEXT")
        self.assertIn("Output under review: sums.txt abc. If it is a list of checksums, the output is outside git: compare the "
                      "files against the checksums and check nothing out.", context)
        self.assertIn("\n- Base commit: none; the output is outside git. Skip the steps that need the base commit and say so "
                      "under Ran:.", context)
        self.assertNotIn("Head commit:", context)
        self.assertNotIn("Your worktree is already", context)

    def test_verify_holds_the_commands_the_skill_the_method_and_the_findings_rule(self):
        text = verify_brief()
        verify = section(text, "VERIFY")
        self.assertTrue(verify.startswith("make test\n\n### Project verify skill\n\nNone: no"), verify[:80])
        self.assertIn("Then exercise the real output", verify)
        self.assertIn("### Method: code", verify)
        self.assertIn("A behaviour change you did not drive is `check-only`", flat(verify))
        self.assertLess(verify.index("### Project verify skill"), verify.index("### Method: code"))
        self.assertEqual(text.count("### Findings"), 1)
        for want in ("Each line under `Issues:` starts with `blocking:`", "`nonblocking: <finding>: <why it does not block>`",
                     "`real-tree instances: 0`", "report `PASS` and list them under `Follow-ups:`",
                     "neither the conclusion, the acceptance verdict, nor what the coders who follow would build",
                     "A finding that fits neither list is blocking.", "a category is optional: `blocking[stale-ref]:`",
                     "A category on a `blocking:` line is optional"):
            self.assertIn(want, text)
        self.assertNotIn("downstream scope", text)
        for kind in ("schema", "design-doc"):
            with self.subTest(kind):
                verify = section(verify_brief(verify_kind=kind, method=METHODS[kind]), "VERIFY")
                self.assertIn(f"### Method: {kind}", verify)
                self.assertIn(f"This is the only level that closes a {kind} task", flat(verify))
                self.assertLess(verify.index("make test"), verify.index("### Method"))
                self.assertNotIn("Then exercise the real output: run it, open it", verify)
                self.assertNotIn("### Method: code", verify)
                for want in (("--rm", "leftover container:") if kind == "schema" else
                             ("decision: <the question, one line>", "does not lower the verdict")):
                    self.assertIn(want, verify)

    def test_the_code_method_runs_the_checks_at_base_and_head_and_names_ci_and_mutations(self):
        verify = section(verify_brief(), "VERIFY")
        method = verify[verify.index("### Method: code"):]
        for want in ("Run every command of the project verify skill's `Checks` section at the\n   head commit, and at the base commit",
                     "A problem that only the head has is a miss, and\n   the change fails that check",
                     "has goes under `Follow-ups:` as `found:`",
                     "`doc: .claude/skills/verify/SKILL.md: no <kind> check; ask the user to add one`"):
            self.assertIn(want, method)
        method = flat(verify)
        for line in ("A change that only CI runs (a CI workflow or job file, such as `.github/workflows/*.yml` or "
                     "`.gitlab-ci.yml`) is proved by a CI run of its head.",
                     "With no CI ref, report `check-only` and say under `Ran:` that only a CI run proves the change; "
                     "the Manager then runs `run.py verify <id> --again --ci-ref`.",
                     "Also `test-verified`: a green CI run on the CI ref that exercises the changed workflow or job.",
                     "Guard mutations are test evidence. When you break the code under test on purpose and every "
                     "break turns the covering tests red, the tests prove that code",
                     "that is `test-verified`, not `check-only`, also for a behaviour change those tests cover.",
                     "`check-only`: static checks or a read-through only, with no test, mutation or CI run that proves "
                     "the change."):
            self.assertIn(line, method)
        self.assertNotIn("CI ref: run.py pushed", verify_brief())

    def test_where_the_project_verify_skill_is(self):
        head = section(verify_brief(skill_where="head", skill_place=".claude/skills/verify/SKILL.md"), "VERIFY")
        for want in ("### Project verify skill",
                     "`.claude/skills/verify/SKILL.md`, in your worktree. Read it by that path before you run anything.",
                     "collect the evidence they name for each ACCEPTANCE line", "never lifts a rule"):
            self.assertIn(want, head)
        self.assertLess(head.index("make test"), head.index("### Project verify skill"))
        self.assertNotIn("None: no", head)
        root = section(verify_brief(skill_where="root", skill_place="/repo/SKILL.md"), "VERIFY")
        self.assertIn("`/repo/SKILL.md` (the main checkout; the output under review has none). Read it by that path, read only, "
                      "before you run anything; write nothing there.", root)
        self.assertNotIn("in your worktree", root.split("### Method")[0])
        none = flat(section(verify_brief(), "VERIFY"))
        for want in ("None: no `.claude/skills/verify/SKILL.md` at the output under review or in the main checkout.",
                     "highest level you can prove", "which step of the method you could not carry out without the skill",
                     "/agentic-team:setup"):
            self.assertIn(want, none)

    def test_a_missing_proof_is_not_a_finding_when_the_worker_brief_did_not_require_it(self):
        note = "The worker's brief did not require `Proof:`; a missing one is not a finding."
        self.assertNotIn(note, verify_brief())
        self.assertIn(f"### Proof\n\n{note} A `Proof:` line that is present is checked as the method says.",
                      verify_brief(proof_required=False))

    def test_only_a_risk_high_task_names_the_blast_radius_principle(self):
        for risk, wanted in (("high", True), ("low", False)):
            verify = section(verify_brief(task=task(risk=risk)), "VERIFY")
            self.assertEqual("### Blast radius" in verify, wanted, risk)
            self.assertEqual("Read `principles:blast-radius` and apply it" in verify, wanted, risk)
            self.assertNotIn("blast-radius/SKILL.md", verify, risk)

    def test_edited_tests_are_questioned(self):
        context = section(verify_brief(edited_tests=("t/a.py", "t/b.py")), "CONTEXT")
        self.assertIn("\n- Existing tests and test configuration that this change edits: `t/a.py`, `t/b.py`. For each, say under "
                      "`Ran:` whether the task's change justifies the edit. One that weakens a check or switches a test off is a "
                      "`blocking[test]:` finding.", context)
        self.assertNotIn("Existing tests", verify_brief())

    def test_the_ci_runs_of_a_scratch_branch(self):
        ci = briefs.CiRun("ci-1-1", HEAD, False, "origin")
        context = flat(section(verify_brief(ci=ci), "CONTEXT"))
        self.assertIn(f"CI ref: run.py pushed the head `{HEAD}` to the scratch branch `ci-1-1` on `origin`, not to the request's "
                      "branch", context)
        self.assertIn(f"`gh run list --branch ci-1-1 --commit {HEAD} --json", context)
        self.assertIn("`gh run watch <run id> --exit-status`, and read a failed job with `gh run view <run id> --log-failed`", context)
        for rule in ("a green run that exercises the changed workflow or job is `test-verified`",
                     "a red run is `verify-failed`, with a `blocking:` line for each failed job",
                     "no run of that commit on that branch, or no run that exercises the change, is `check-only` with "
                     "the reason", "Put the URL of each run you judged under `Ran:`.",
                     "A run can take a few minutes to show up: list again every 30 seconds for at least 5 minutes "
                     "before you decide that there is none.",
                     "A watch can outlast the 10-minute limit of one Bash call: run it in the background, or run it "
                     "again until the run has finished."):
            self.assertIn(rule, context)
        gitlab = flat(verify_brief(ci=dataclasses.replace(ci, gitlab=True)))
        self.assertIn("`glab ci list --ref ci-1-1`, wait for each with `glab ci status --branch ci-1-1 --live`, and read a "
                      "failed job with `glab ci trace <job id>`", gitlab)

    def test_the_worker_report_keeps_its_deviations_and_drops_its_ran_log(self):
        lines = "".join(f"- adjacent: own-lint: src/f{i}.py\n" for i in range(150))
        body = f"Status: PASS\nRan:\n- RANLINE\nFiles: a.py\nDeviations:\nOther changes:\n{lines}"
        context = section(verify_brief(worker=row(1, body), carried_report_bytes=600), "CONTEXT")
        self.assertIn("- adjacent: own-lint: src/f149.py", context)
        self.assertIn("Other changes:", context)
        self.assertNotIn("RANLINE", context)
        small = "Status: PASS\nRan:\n- RANLINE\nEvidence:\n- criterion: `make test` printed OK\nFiles: a.py\n"
        context = section(verify_brief(worker=row(1, small)), "CONTEXT")
        self.assertIn("criterion: `make test` printed OK", context)
        self.assertIn("Files: a.py", context)
        self.assertIn("[full report, with any Ran log: result #1; print it with `", context)
        self.assertNotIn("RANLINE", context)
        self.assertNotIn("\nRan:", context)

    def test_the_previous_attempt_and_the_upstream_report_drop_the_ran_log_and_end_with_the_print_command(self):
        body = "Status: PASS\nRan:\n- RANLINE\nEvidence:\n- criterion: `make test` printed OK\nFiles: a.py\n"
        context = section(brief(previous=row(1, body), dependencies=(briefs.Dependency(2, "Base", "done", False,
                                                                                     report=row(3, body)),)), "CONTEXT")
        self.assertNotIn("RANLINE", context)
        self.assertNotIn("Ran:\n", context)
        previous = context[context.index("### Previous attempt"):context.index("### Upstream")].rstrip()
        self.assertIn("criterion: `make test` printed OK", previous)
        self.assertIn("Evidence:", previous)
        self.assertTrue(previous.splitlines()[-1].startswith("[full report, with any Ran log: result #1;"), previous)
        self.assertIn("result ls 1 --kind task --attempt 1`]", previous)
        upstream = context[context.index("### Upstream"):].split("\n\n- Last")[0].rstrip()
        self.assertTrue(upstream.splitlines()[-1].startswith("[full report, with any Ran log: result #3;"), upstream)


class RevisionTest(unittest.TestCase):
    def text(self, **changes):
        facts = dict(task=task(), attempt=1, revision=1, name="verify-1-1", folder="task-1", old=HEAD, new=BASE,
                     worker=row(3, "Status: PASS\nFiles: a.py\n"),
                     findings=row(2, "Status: ISSUES\nIssues: blocking: src/a.py:1: a check fails\n", "ISSUES", kind="verify"),
                     project="demo", python="/py", tg_path="/tg.py", db="/tasks.db", run_dir="/run", check_script="/plugin/launch.py",
                     mailbox_script="/plugin/mailbox.py", report_file=REPORT, carried_report_bytes=3000, carried_total_bytes=12000,
                     edited_tests=(), ci=None, summary_lang="en")
        return briefs.render_revision(briefs.RevisionFacts(**{**facts, **changes}))

    def test_the_heads_the_diff_and_the_scope_of_the_recheck(self):
        text = self.text()
        self.assertTrue(text.startswith("# Task 1, attempt 1, revision 1: verify again\n"))
        self.assertIn(f"Old head: `{HEAD}`. New head: `{BASE}`. You run in the task worktree; it is read only, as before.", text)
        self.assertIn(f"`git --no-optional-locks rev-parse HEAD` is not `{BASE}`, report BLOCKED.", text)
        self.assertIn(f"git --no-optional-locks diff {HEAD} {BASE}", text)
        self.assertIn("blocking: src/a.py:1: a check fails", text)
        self.assertIn("### The worker's new report (result #3, PASS, attempt 1)", text)
        self.assertIn("### Your findings on revision 0 (result #2, ISSUES, attempt 1)", text)
        self.assertIn("Rerun every VERIFY command and every `Checks` command of the project verify skill "
                      "(`.claude/skills/verify/SKILL.md`: lint, type check, tests) at the new head. Then check that each of "
                      "your findings below is fixed, and check the code that the diff above touched. Do not run the rest of "
                      "the method again", flat(text))
        self.assertNotIn("run the full method", text)
        self.assertIn("## ACCEPTANCE\n\n- done\n", text)
        self.assertIn("## VERIFY\n\nmake test\n", text)
        self.assertIn(f"`{REPORT}`", text)
        self.assertIn("(Write the `Summary:` line in English.)", text)
        self.assertIn(f'`"/py" "/plugin/launch.py" check-report "{REPORT}" --verifier`', text)
        self.assertIn(f'file-verify --tg "/tg.py" --db "/tasks.db" --project demo --task 1 --attempt 1 --by verify-1-1 '
                      f'--status <STATUS> --body-file "{REPORT}" --run-dir "/run"', text)
        self.assertNotIn("Existing tests", text)
        self.assertNotIn("CI ref:", text)

    def test_its_own_folder_no_findings_and_no_commit_range(self):
        text = self.text(folder="verify-1-1", findings=None, old="")
        self.assertIn("Old head: `unknown`.", text)
        self.assertIn("your folder `.claude/worktrees/verify-1-1`, which run.py moved to the new head", text)
        self.assertIn("`(no commit range: compare the output again)`", text)
        self.assertNotIn("Your findings", text)
        self.assertIn("(no commit range", self.text(new="sums.txt abc"))

    def test_a_ci_ref_and_edited_tests(self):
        text = flat(self.text(ci=briefs.CiRun("ci-1-1", BASE, False, "origin"), edited_tests=("t/a.py",), summary_lang="zh"))
        self.assertIn(f"CI ref: run.py pushed the head `{BASE}` to the scratch branch `ci-1-1`", text)
        self.assertIn(f"gh run list --branch ci-1-1 --commit {BASE}", text)
        self.assertNotIn(f"--commit {HEAD}", text)
        self.assertIn(f"A CI run counts only for the commit it ran on: a run of the old head, or of any commit but `{BASE}`, "
                      "proves nothing about the new head.", text)
        self.assertIn("that this change edits: `t/a.py`.", text)
        self.assertIn("in Chinese.", text)


class CarriedReportTest(unittest.TestCase):
    CUT = ("[cut]", "[full]")

    def test_a_section_of_many_lines_runs_to_the_next_label(self):
        body = ("Task: 1\nStatus: PASS\nRan:\n- first `cmd`\n  - nested line\n\nStill the log, after a blank line\n"
                "Acceptance evidence:\n- one\n- two\nIssues: blocking: a\n  continues here\n- and here\nOdd label: kept in Issues\n")
        self.assertEqual([label for label, _ in brief_reports.report_sections(body)],
                         ["Task", "Status", "Ran", "Acceptance evidence", "Issues"])
        out = brief_reports.carried_body(body, self.CUT, 10_000)
        for gone in ("first", "nested", "Still the log", "Ran:"):
            self.assertNotIn(gone, out)
        for kept in ("Acceptance evidence:\n- one\n- two", "Issues: blocking: a\n  continues here\n- and here",
                     "Odd label: kept in Issues"):
            self.assertIn(kept, out)
        self.assertNotIn("[cut]", out)
        only = brief_reports.carried_body(body, self.CUT, 10_000, only=("Status", "Issues"), always=True)
        self.assertEqual(only, "Status: PASS\nIssues: blocking: a\n  continues here\n- and here\nOdd label: kept in Issues\n[full]")

    def test_an_upstream_report_is_a_summary_with_the_command_that_prints_it(self):
        body = (f"Task: 1\nStatus: PASS\nBranch: worktree-task-1\nHead: {HEAD}\nRan:\n- x\nEvidence:\n- criterion\nFiles: base.txt\n"
                f"Issues: blocking: slow\nFollow-ups: none\nRemarks: UNKNOWN-NOTE\nCheckpoint: {CHECKPOINT}\n")
        context = section(brief(dependencies=(briefs.Dependency(2, "Base", "done", False, report=row(1, body)),)), "CONTEXT")
        upstream = context[context.index("### Upstream"):]
        for kept in ("result #1, PASS, attempt 1", "Status: PASS", f"Head: {HEAD}", "Branch: worktree-task-1",
                     "Files: base.txt", "Issues: blocking: slow", "Follow-ups: none", "Remarks: UNKNOWN-NOTE",
                     "result ls 2 --kind task --attempt 1", "[full report, with any Ran log: result #1; print it with `"):
            self.assertIn(kept, upstream)
        for left in ("Task: 1", "criterion", f"Checkpoint: {CHECKPOINT}", "[cut:"):
            self.assertNotIn(left, upstream)

    def test_a_decision_note_stays_whole(self):
        note = "Options: REST or RPC.\n" + "\n".join(f"Line {i} of the answer." for i in range(400))
        context = section(brief(dependencies=(briefs.Dependency(2, "Which API?", "done", True, note),)), "CONTEXT")
        self.assertIn("Line 399 of the answer.", context)
        self.assertNotIn("the full report is", context)

    def test_a_report_over_the_per_report_cap_is_cut_at_a_line_and_ends_with_the_pointer(self):
        files = "\n".join(f"  - `src/module{i}/file_with_a_long_name.py`" for i in range(60))
        body = f"Status: PASS\nHead: {HEAD}\nFiles: \n{files}\nIssues: None\n"
        context = section(brief(dependencies=(briefs.Dependency(2, "Base", "done", False, report=row(1, body)),),
                                carried_report_bytes=600), "CONTEXT")
        block = context[context.index("### Upstream"):]
        self.assertIn("result ls 2 --kind task --attempt 1`]", block)
        self.assertIn("[cut: the full report is result #1;", block)
        lines = block.splitlines()
        self.assertTrue(lines[-1].startswith("[cut:"))
        kept = [line for line in lines if line.startswith("  - `src/module")]
        self.assertTrue(kept and all(line.endswith(".py`") for line in kept))
        self.assertNotIn("module59", block)
        self.assertLessEqual(len(block[block.index("Status:"):].encode()), 600)

    def test_the_previous_attempts_issues_findings_and_checkpoint_are_never_cut(self):
        issues = "blocking: " + "\n".join(f"- ISSUE-{i} " + "i" * 40 for i in range(30))
        findings = "\n".join(f"- FINDING-{i} " + "f" * 40 for i in range(30))
        body = ("Task: 2\nStatus: ISSUES\nEvidence:\n" + "\n".join(f"- EVID-{i} " + "e" * 40 for i in range(30))
                + f"\nIssues: {issues}\nFindings:\n{findings}\nCheckpoint: {CHECKPOINT}\n")
        context = section(brief(previous=row(1, body, "ISSUES"), carried_report_bytes=300), "CONTEXT")
        self.assertIn("ISSUE-29 " + "i" * 40, context)
        self.assertIn("FINDING-29 " + "f" * 40, context)
        self.assertIn(f"Checkpoint: {CHECKPOINT}", context)
        self.assertNotIn("EVID-", context)
        self.assertIn("[cut: the full report is result #", context)

    def test_the_verifiers_issues_and_findings_are_never_cut(self):
        issues = "\n".join(f"- blocking: VISSUE-{i} " + "v" * 40 for i in range(20))
        findings = "\n".join(f"- VFINDING-{i} " + "w" * 40 for i in range(20))
        judged = row(3, f"Status: ISSUES\nVerdict: verify-failed\nIssues:\n{issues}\nFindings:\n{findings}\nFollow-ups: none\n",
                     "ISSUES", kind="verify")
        context = section(brief(previous=row(1, "Status: PASS\n"), judged=judged, carried_report_bytes=300), "CONTEXT")
        self.assertIn("VISSUE-19 " + "v" * 40, context)
        self.assertIn("VFINDING-19 " + "w" * 40, context)

    def test_the_never_cut_sections_have_a_hard_cap(self):
        body = "Status: ISSUES\nIssues:\n" + "\n".join(f"- issue {i:04d} " + "x" * 20 for i in range(3000)) + "\nCheckpoint: c\n"
        out = brief_reports.carried_body(body, self.CUT, 300, keep=("Issues", "Findings", "Checkpoint"), hard=2000)
        self.assertLessEqual(brief_reports.utf8(out), 2000)
        self.assertTrue(out.endswith("[cut]"))
        self.assertIn("- issue 0000", out)
        self.assertNotIn("- issue 2999", out)
        context = section(brief(previous=row(1, body, "ISSUES"), carried_report_bytes=300, carried_total_bytes=2000), "CONTEXT")
        previous = context[context.index("### Previous attempt"):]
        self.assertLess(brief_reports.utf8(previous), 2400)
        self.assertIn("[cut: the full report is result #", previous)

    def test_a_brief_shaped_like_task_646_2_stays_under_the_total_cap(self):
        def report(number, ran, files, issues, evidence):
            log = "\n".join(f"- RANLINE{i}: `make step{i}` printed ok" for i in range(ran))
            return (f"Task: {number}\nStatus: PASS\nHead: {HEAD}\nRan:\n{log}\nEvidence:\n{evidence}\nFiles: {files}\n"
                    f"Issues: {issues}\nFollow-ups: none\nCheckpoint: {CHECKPOINT}\n")

        files = "\n" + "\n".join(f"  - `apps/api/app/modules/generation/part{i}.py`" for i in range(40))
        evidence = "\n".join(f"- 验收 {j}: `make test-pg` 输出 \"1152 passed\" 并且没有失败" for j in range(40))
        deps = tuple(briefs.Dependency(i + 2, f"Base {i}", "done", False,
                                       report=row(i + 1, report(i + 1, 60, files, "None", evidence))) for i in range(14))
        previous = row(99, report(99, 80, "out.txt", "blocking: broken", "- 验收: " + "测试" * 200), "ISSUES")
        text = brief(previous=previous, dependencies=deps, task=task(scope="apps/api/app/modules/generation/"))
        context = section(text, "CONTEXT")
        carried = context[context.index("### Previous attempt"):]
        self.assertNotIn("RANLINE", text)
        self.assertLess(carried.count("### Upstream #"), 14)
        shown = carried[:carried.index("### Reports not shown")]
        self.assertLessEqual(len(shown.encode()), 12000)
        self.assertIn("brief.carried_total_bytes", carried)
        self.assertIn("result ls <task id> --kind task --attempt <attempt>", carried)
        self.assertLess(len(text.encode()), 12000 + 14 * 200 + 20000)

    def test_a_word_and_colon_line_in_a_section_does_not_start_a_section(self):
        issues = "Issues:\n- test_a fails\nNote: flaky\n- test_b fails\n- test_c fails\n"
        out = brief_reports.carried_body("Status: ISSUES\n" + issues + "Checkpoint: c\n", self.CUT, 120, keep=("Issues", "Checkpoint"))
        self.assertIn("- test_c fails", out)
        self.assertIn("Note: flaky", out)
        files = "Status: PASS\nFiles:\nNew: a/b.py\nChanged: apps/x/y.py\nIssues: None\n"
        summary = brief_reports.carried_body(files, self.CUT, 10_000, only=brief_reports.UPSTREAM_FIELDS)
        self.assertIn("Changed: apps/x/y.py", summary)
        self.assertTrue(brief_reports.shares_scope(files, "Write apps/x/."))
        self.assertFalse(brief_reports.shares_scope(files, "Write docs/."))

    def test_a_ran_block_with_a_label_like_line_and_a_fence_is_dropped_whole(self):
        body = "Status: PASS\nRan:\nmake test\nExit code: 0\n```\nStatus: 200\nbody\n```\nafter fence\nFiles: a.py\n"
        self.assertEqual([label for label, _ in brief_reports.report_sections(body)], ["Status", "Ran", "Files"])
        out = brief_reports.carried_body(body, self.CUT, 10_000)
        self.assertEqual(out, "Status: PASS\nFiles: a.py")

    def test_a_cut_keeps_status_files_and_issues_before_evidence(self):
        body = ("Status: PASS\nEvidence:\n" + "\n".join(f"- evidence line {i} " + "e" * 40 for i in range(40))
                + "\nFiles: a.py\nIssues: blocking: real\nFollow-ups: none\n")
        out = brief_reports.carried_body(body, self.CUT, 400)
        for kept in ("Status: PASS", "Files: a.py", "Issues: blocking: real", "Follow-ups: none"):
            self.assertIn(kept, out)
        self.assertLess(out.index("Status:"), out.index("Evidence:"))
        self.assertLess(out.index("Evidence:"), out.index("Files:"))
        self.assertTrue(out.endswith("[cut]"))
        self.assertLess(out.count("evidence line"), 40)

    def test_the_pointer_of_a_result_without_an_attempt_has_no_attempt_option(self):
        command, cut, full = brief_reports.result_pointer("TG", 7, {"id": 12, "kind": "task", "attempt": None})
        self.assertEqual(command, "TG result ls 7 --kind task")
        self.assertIn("result #12", cut)
        self.assertTrue(full.startswith("[full report, with any Ran log: result #12;"))
        self.assertEqual(brief_reports.result_pointer("TG", 7, {"id": 12, "kind": "task", "attempt": 2})[0],
                         "TG result ls 7 --kind task --attempt 2")

    def test_the_caps_count_utf8_bytes(self):
        line = "这是一个中文检查行的内容"  # 12 characters, 36 bytes
        body = "Status: PASS\nIssues:\n" + "\n".join(f"- {line}{i:03d}" for i in range(100))
        self.assertLess(len(body), 3000)
        self.assertGreater(len(body.encode()), 3000)
        self.assertEqual(brief_reports.utf8(line), 36)
        out = brief_reports.carried_body(body, self.CUT, 3000)
        self.assertEqual(brief_reports.carried_body(body, self.CUT, 10_000).count("\n"), body.count("\n"))
        self.assertTrue(out.endswith("[cut]"))
        self.assertLessEqual(len(out.encode()), 3000)
        self.assertGreater(len(out), 1000)
        for line_out in out.splitlines()[:-1]:
            self.assertIn(line_out, body.splitlines())

    def test_a_label_after_the_ran_block_and_a_blank_line_is_kept(self):
        body = ("Status: PASS\nRan:\n- `make test`: ok\nExit code: 0\n\nRoot cause: the cache key missed the locale\n"
                "  and the second line of it\n\n根因：缓存键\nFiles: a.py\n")
        out = brief_reports.carried_body(body, self.CUT, 10_000, always=True)
        self.assertEqual(out, "Status: PASS\nRoot cause: the cache key missed the locale\n  and the second line of it\n\n"
                              "根因：缓存键\nFiles: a.py\n[full]")
        fenced = "Status: PASS\nRan:\n```\n\nStatus: 200\n```\nFiles: a.py\n"
        self.assertEqual(brief_reports.carried_body(fenced, self.CUT, 10_000), "Status: PASS\nFiles: a.py")
        chinese = "Status: PASS\nRan:\n- `make`: ok\n\n根因：缓存键没有区分语言\nFiles: a.py\n"
        self.assertEqual(brief_reports.carried_body(chinese, self.CUT, 10_000), "Status: PASS\n根因：缓存键没有区分语言\nFiles: a.py")
        listed = "Status: PASS\nRan:\n- one\n\n- `pytest`: 3 passed\n\n  Note: indented\nFiles: a.py\n"
        self.assertEqual(brief_reports.carried_body(listed, self.CUT, 10_000), "Status: PASS\nFiles: a.py")

    def test_evidence_is_cut_after_the_priority_sections_and_before_the_others(self):
        self.assertIn("Evidence", brief_reports.PRIORITY)
        self.assertNotIn("Evidence", brief_reports.UPSTREAM_FIELDS)
        body = ("Status: PASS\nWorktree: /w\n" + "\n".join(f"  WT{i} " + "w" * 24 for i in range(10))
                + "\nEvidence:\n- criterion: `make test` printed OK\nFiles: a.py\nIssues: None\n")
        out = brief_reports.carried_body(body, self.CUT, 140)
        self.assertIn("- criterion: `make test` printed OK", out)
        self.assertNotIn("WT9", out)
        self.assertTrue(out.endswith("[cut]"))

    def test_a_cut_report_keeps_its_asked_line(self):
        body = ("Status: BLOCKED\nWorktree: /w\n" + "\n".join(f"  WT{i} " + "w" * 24 for i in range(10))
                + "\nAsked: #41, #42\nFiles: a.py\nIssues: src/b.py is outside SCOPE\nDeviations: None\n")
        out = brief_reports.carried_body(body, self.CUT, 120)
        self.assertIn("Asked: #41, #42", out)
        self.assertNotIn("WT9", out)
        self.assertTrue(out.endswith("[cut]"))

    def test_a_long_term_concern_on_a_two_way_door_is_non_blocking_and_correctness_is_not(self):
        findings = briefs.VERIFIER_FINDINGS
        nonblocking = findings.split("Non-blocking:", 1)[1].split("A finding that fits neither list", 1)[0]
        self.assertIn("not `risk=high` (a two-way door, `principles:one-way-door`)", nonblocking)
        self.assertIn("works today and can be reverted", nonblocking)
        blocking = findings.split("Blocking:", 1)[1].split("Non-blocking:", 1)[0]
        self.assertIn("a real defect", blocking)
        self.assertIn("data-correctness risk", blocking)


def labels(mark, ran=1):
    """A report with a line under every label that a brief carries or drops."""
    return (f"Task: 1\nStatus: ISSUES\nVerdict: verify-failed\nAsked: #4\nRevision: 1\nBranch: worktree-task-1\nHead: {HEAD}\n"
            + "Ran:\n" + "- `make`\n" * ran + f"Evidence:\n- {mark} evidence\nFiles: src/{mark}.py\nProof: /p/{mark}\n"
            f"Issues: blocking: {mark} issue\nFindings:\n- {mark} finding\nFollow-ups: {mark} follow-up\n"
            f"Deviations: {mark} deviation\nRemarks: {mark} remark\nCheckpoint: {mark} checkpoint\n")


def padded(mark):
    """`labels` behind a section that no cap leaves room for."""
    return "Worktree: /w\n" + f"  {mark} filler line\n" * 40 + labels(mark)


# Each placeholder of the brief template under its name: the whole briefs hold what the code writes, not the template.
SLOTS = "".join(f"[{name}]\n{{{{{name}}}}}\n" for name in dict.fromkeys(briefs.PLACEHOLDER.findall(TEMPLATE)))


def golden_briefs():
    """{file name: text} of whole briefs, which between them reach every fixed sentence of the brief modules."""
    record = {"workflow": "feature", "stages": [{"id": "spec"}, {"id": "build"}]}
    notes = "Why: reason.\n# heading\n- [ ] one\nExit test: two"
    stage = {**task(notes, stage="build", workflow_notes="one\ntwo", risk="high", scope="src/x.py"), "parent": 9}
    dependencies = (briefs.Dependency(7, "Base", "done", False, report=row(7, labels("base"))),
                    briefs.Dependency(8, "Which API?", "done", True, "REST."), briefs.Dependency(9, "Empty", "open", True),
                    briefs.Dependency(10, "Silent", "done", False))
    orders = "1. [all] Always, because. (operator, 2026-12-01)\n\n2. [design-doc] Documents, because. (operator, 2026-12-01)"
    adjacent = (("lower-ratchet", "lower only"), ("own-lint", "lint only"))
    everything = dict(
        template=SLOTS, task=stage, forbidden=("no lockfile", "send nothing"), orders=orders, adjacent=adjacent, timezone="SGT",
        role=role("vars", "Task {{TASK_ID}} {{TASK_TITLE}} {{PROJECT}}.", "Review {{TASK_ID}}.", ("a:one", "b:two")))
    meta = dict(round="rebase", round_from=HEAD, round_onto=ONTO, round_verdict="test-verified")
    values = role("round", "{{ROUND_KIND}} {{ROUND_FROM}} {{ROUND_ONTO}} {{ROUND_REBASE}} {{ROUND_OLD_BASE}} "
                  "{{ROUND_OVERLAP}} {{ROUND_VERDICT}}", None)
    ci = briefs.CiRun("ci-1-1", HEAD, False, "origin")
    judged = row(4, labels("judged"), kind="verify")
    def work(**changes):
        return brief(**{"template": SLOTS, **changes})

    def judge(**changes):
        return verify_brief(**{"template": SLOTS, "method": "METHOD", **changes})

    out = {
        "worker-full": work(**everything, tier="judgement", grant="ship docs", always_pause=("money", "data"), revisions=True,
                             require_ran=("reuse:",), checks=("make lint", "make test"), premise="the cache.",
                             advisor_mode="builtin", premise_fresh=True, workflow=briefs.Workflow(record, (
                                 ("spec", 3, "did it", "a.md", "f" * 40),)), previous=row(1, labels("previous")),
                             judged=judged, open_thread="### Open thread\n\ntext", dependencies=dependencies),
        "worker-retry": work(retry=True, attempt=2, asks=0, verify_kind="design-doc", own_base="", external_users=True,
                              task=task("Why: x.\n- [ ] one", estimate="soon"), summary_lang="zh"),
        "worker-round": work(task=task(**meta), rounding=True, attempt=2, retry=True, role=values, round_old_base=OLD,
                              round_overlap=("a", "b"), previous=row(1, labels("previous")), judged=judged, base=HEAD),
        "worker-cut": work(previous=row(1, padded("previous")), judged=row(4, padded("judged"), kind="verify"),
                            dependencies=tuple(briefs.Dependency(n, f"Base {n}", "done", False, report=row(n, padded(f"d{n}")))
                                               for n in (7, 8)),
                            carried_report_bytes=250, carried_total_bytes=1500),
        "verify-task": judge(**everything, in_task=True, scratch="/run/scratch/verify-1-1", ci=ci, skill_where="head",
                                    skill_place="SKILL.md", edited_tests=("t/a.py", "t/b.py"), proof_required=False,
                                    worker=row(1, labels("worker"))),
        "verify-export": judge(base_fail="no room", ci=dataclasses.replace(ci, gitlab=True), skill_where="root",
                                      skill_place="/repo/SKILL.md", external_users=True),
        "verify-own": judge(worker=row(1, padded("worker")), carried_report_bytes=200),
        "verify-no-base": judge(base_sha=None, base_how="no merge base"),
        "verify-no-git": judge(ref="sums.txt abc", base_sha=None),
    }
    revision = RevisionTest()
    out["revision"] = revision.text(worker=row(3, labels("worker")), findings=row(2, labels("findings"), kind="verify"),
                                    ci=ci, edited_tests=("t/a.py",))
    out["revision-own-folder"] = revision.text(folder="verify-1-1", findings=None, old="", revision=2,
                                               worker=row(3, padded("worker")), carried_report_bytes=200)
    return out


class GoldenTest(unittest.TestCase):
    """Whole briefs, byte for byte. After a deliberate change of wording, run this file with UPDATE_GOLDEN=1 and read the diff."""

    def test_whole_briefs(self):
        folder = os.path.join(HERE, "golden_briefs")
        texts = golden_briefs()
        if os.environ.get("UPDATE_GOLDEN"):
            os.makedirs(folder, exist_ok=True)
            for name, text in texts.items():
                with open(os.path.join(folder, f"{name}.txt"), "w") as fh:
                    fh.write(text)
        self.assertEqual(sorted(os.listdir(folder)), sorted(f"{name}.txt" for name in texts))
        for name, text in texts.items():
            with self.subTest(name), open(os.path.join(folder, f"{name}.txt")) as fh:
                self.assertEqual(text, fh.read())


class EdgeTest(unittest.TestCase):
    def test_a_path_in_a_command_is_quoted_for_the_shell(self):
        self.assertEqual(briefs.quote('a "b" $c `d` \\e'), '"a \\"b\\" \\$c \\`d\\` \\\\e"')

    def test_missing_notes_role_text_and_advice_add_nothing(self):
        self.assertEqual(section(brief(task=task(None)), "GOAL"), "Sweep domains.")
        self.assertEqual(briefs.fill("", {}), "")
        self.assertEqual(briefs.fill(None, {}), "")
        self.assertEqual(brief(advisor_mode="builtin"), brief())
        self.assertIn(f'--body-file "{REPORT}"\n```', verify_brief(run_dir=""))

    def test_no_line_of_a_brief_ends_in_blanks(self):
        self.assertEqual(section(brief(forbidden=("one  \t", "two")), "FORBIDDEN"), "- one\n- two")

    def test_a_revision_lists_each_acceptance_line(self):
        changed = RevisionTest().text(task=task("Why: x.\n- [ ] one\n- [ ] two"))
        self.assertIn("## ACCEPTANCE\n\n- one\n- two\n\n## VERIFY\n\nmake test\n\n", changed)
        bare = {**task(), "meta": {"scope": "src/"}}
        self.assertIn("## VERIFY\n\n\n\n", RevisionTest().text(task=bare))

    def test_the_sections_that_no_cap_cuts_in_each_carried_report(self):
        def kept(text, head):
            block = text.split(head, 1)[1].split("[cut:")[0]
            return [line.split(":")[0] for line in block.splitlines() if re.match(r"[A-Z][\w -]*:", line)]

        report, judged = row(1, labels("x")), row(4, labels("y"), kind="verify")
        tiny = dict(carried_report_bytes=1, carried_total_bytes=100_000)
        text = brief(previous=report, judged=judged, **tiny)
        self.assertEqual(kept(text, "### Previous attempt"), ["Issues", "Findings", "Checkpoint"])
        self.assertEqual(kept(text, "### Verifier report"), ["Status", "Verdict", "Issues", "Findings"])
        meta = dict(round="rebase", round_from=HEAD, round_onto=ONTO)
        text = brief(task=task(**meta), rounding=True, previous=report, judged=judged, **tiny)
        self.assertEqual(kept(text, "### The verified attempt"), ["Deviations", "Remarks"])  # an unknown label stays with its section
        self.assertEqual(kept(text, "### Verifier report"), ["Status", "Verdict"])
        self.assertEqual(kept(verify_brief(worker=report, **tiny), "### Worker report"), ["Deviations", "Remarks"])
        text = RevisionTest().text(worker=report, findings=judged, **tiny)
        self.assertEqual(kept(text, "### The worker's new report"), ["Deviations", "Remarks"])
        self.assertEqual(kept(text, "### Your findings"), ["Status", "Verdict", "Issues", "Findings"])


class CarriedEdgeTest(unittest.TestCase):
    def test_each_section_of_priority_is_kept_before_the_others(self):
        other = "Checkpoint: " + "c" * 30 + "\n"  # a label with no priority, and earlier in the report
        for label in ("Status", "Asked", "Head", "Branch", "Files", "Issues", "Findings", "Follow-ups", "Deviations", "Proof",
                      "Evidence"):
            with self.subTest(label):
                out = brief_reports.carried_body(f"{other}{label}: value\n", ("[cut]", "[full]"), 52)
                self.assertEqual(out, f"{label}: value\n[cut]")

    def test_no_body_and_blank_lines_around_a_cut(self):
        self.assertEqual(brief_reports.carried_body(None, ("[cut]", "[full]"), 100), "")
        body = "Status: PASS\n\nWorktree: " + "w" * 80
        self.assertEqual(brief_reports.carried_body(body, ("[cut]", "[full]"), 30), "Status: PASS\n[cut]")
        body = "w" * 80 + "\nStatus: PASS"
        self.assertEqual(brief_reports.carried_body("\n" + body, ("[cut]", "[full]"), 40), "Status: PASS\n[cut]")

    def test_a_result_is_described_with_its_attempt_if_it_has_one(self):
        self.assertEqual(brief_reports.describe_result({"id": 3, "status": "PASS", "attempt": None}), "result #3, PASS")

    def test_reports_that_do_not_fit_are_listed_one_on_a_line(self):
        def part(number, rank, attempt=None):
            return {"head": f"### {number}", "row": {**row(number, "Status: PASS\n" + "x" * 400), "attempt": attempt},
                    "task": number, "rank": rank, "keep": (), "only": None, "always": True, "label": f"Upstream #{number}"}

        shown = brief_reports.fit_carried([part(1, 1), part(2, 2, 3)], 1000, 10, "TG")
        self.assertEqual(shown, ["### Reports not shown\n\nThe carried reports reach `brief.carried_total_bytes` (10 bytes). "
                                 "Print one with `TG result ls <task id> --kind task --attempt <attempt>`:\n\n"
                                 "- Upstream #1: result #1, PASS\n- Upstream #2: result #2, PASS, attempt 3"])

    def test_a_report_takes_the_room_that_is_left_or_is_left_out(self):
        def part(rank, body):
            return {"head": "### h", "row": row(5, body), "task": 5, "rank": rank, "keep": (), "only": None, "always": True,
                    "label": "Upstream #5"}

        body = "Status: PASS\n" + "line\n" * 100
        whole = brief_reports.fit_carried([part(1, body)], 1000, 1000, "TG")[0]
        self.assertIn("[full report", whole)
        cut = brief_reports.fit_carried([part(1, body)], 1000, 400, "TG")[0]
        self.assertTrue(cut.startswith("### h\n\nStatus: PASS\n") and "[cut:" in cut, cut)
        self.assertLessEqual(len(cut), 400)
        for total in (300, 10):
            self.assertIn("### Reports not shown", brief_reports.fit_carried([part(1, body)], 1000, total, "TG")[0])
        first = brief_reports.fit_carried([part(0, body)], 1000, 10, "TG")[0]
        self.assertIn("[full report", first)
        nothing = brief_reports.fit_carried([part(0, "x" * 400)], 10, 1000, "TG")[0]
        self.assertEqual(nothing, "### h\n\n" + brief_reports.result_pointer("TG", 5, row(5))[1])

    def test_a_short_report_that_fits_the_room_left_is_shown(self):
        part = {"head": "### h", "row": row(5, "Status: PASS"), "task": 5, "rank": 1, "keep": (), "only": None, "always": True,
                "label": "Upstream #5"}
        self.assertEqual(brief_reports.fit_carried([part], 1000, 200, "TG"),
                         ["### h\n\nStatus: PASS\n" + brief_reports.result_pointer("TG", 5, row(5))[2]])

    def test_the_paths_that_a_scope_lets_the_task_write(self):
        for stop in (";", "；", "不改", "不要改", " do not ", " never ", " not: "):
            with self.subTest(stop):
                self.assertEqual(brief_reports.write_paths(f"a/b.py{stop}c/d.py"), {"a/b.py"})
        self.assertEqual(brief_reports.write_paths(",./src/, docs/x.md. .github/ and / web/"),
                         {"src", "docs/x.md", ".github", "web"})
        self.assertEqual(brief_reports.write_paths("x.swift, y.py, word, z.other"), {"x.swift", "y.py"})
        self.assertEqual(brief_reports.write_paths(None), set())
        self.assertEqual(brief_reports.scope_files(None), set())

    def test_the_files_of_a_report_share_the_scope_by_path_not_by_prefix(self):
        for files, scope, wanted in (("src/api/x.py", "src/api/", True), ("src/api/", "src/api/x.py", True),
                                     ("srcx/a.py", "src/", False), ("src/a", "src/ab", False), ("src/ab", "src/a", False),
                                     ("a.py\nFiles: src/b.py", "src/b.py", True)):
            with self.subTest(files=files, scope=scope):
                self.assertEqual(brief_reports.shares_scope(f"Files: {files}\n", scope), wanted)
        self.assertFalse(brief_reports.shares_scope(None, "x/"))


class BoundaryTest(unittest.TestCase):
    def test_the_brief_modules_reach_nothing_outside_and_take_no_run(self):
        for module in ("briefs", "brief_reports"):
            self.assertIn(module, rule_boundaries.RULE_MODULES)
            name = f"{module}.py"
            with open(os.path.join(SCRIPTS, name)) as fh:
                self.assertLess(len(fh.readlines()), 900, name)
            for node in ast.walk(rule_boundaries.tree(module)):
                names = ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                         else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
                self.assertFalse({n.split(".")[0] for n in names} & rule_boundaries.OUTSIDE, f"{name} imports {names}")
                if isinstance(node, ast.FunctionDef):
                    self.assertNotIn("run", [arg.arg for arg in node.args.args], f"{name}: {node.name} takes run")


class SparseFactsTest(unittest.TestCase):
    def test_blank_lines_of_the_notes_are_no_goal_lines(self):
        self.assertEqual(briefs.parse_notes("a\n\nb"), briefs.parse_notes("a\nb"))

    def test_a_role_text_needs_no_variables(self):
        self.assertIn("Run {{X}}.", briefs.role_section(role(method="Run {{X}}."), "task"))

    def test_the_result_command_of_a_verifier_names_the_task_then_the_attempt(self):
        for text in (verify_brief(task=task(tid=7), attempt=3), RevisionTest().text(task=task(tid=7), attempt=3)):
            self.assertIn("--task 7 --attempt 3 ", text)

    def test_a_stage_of_a_workflow_record_with_no_stage_list_has_no_place(self):
        t = {**task(stage="impl"), "parent": 9}
        text = briefs.workflow_context(t, briefs.Workflow({"workflow": "feature"}, ()))
        self.assertEqual(text, "\n- Workflow: feature #9, stage impl")

    def test_a_round_with_no_earlier_report_carries_none(self):
        facts = build("task", {"rounding": True, "task": task(round="rebase", round_from=HEAD)})
        self.assertEqual(briefs.upstream_parts(facts), [])

    def test_checksums_under_review_are_never_in_the_task_seat(self):
        self.assertIn("If it is a list of checksums", verify_brief(ref="0f out.txt", in_task=True))

    def test_a_ran_block_that_ends_in_a_blank_line_is_dropped_whole(self):
        sections = [(None, "x"), ("Ran", "Ran:\n- make\n\n")]
        self.assertEqual(brief_reports.without_ran(sections), [(None, "x")])

    def test_the_blank_lines_at_the_end_of_a_selected_section_are_left_off(self):
        text = brief_reports.carried_body("Issues: a\n\n\nHead: abc1234", ("[cut]", "[full]"), 1000, only=("Issues",), always=True)
        self.assertEqual(text, "Issues: a\n[full]")

    def part(self, body, rank, keep=()):
        return {"head": "H", "row": row(2, body), "task": 1, "rank": rank, "keep": keep, "only": None, "always": False,
                "label": "L"}

    def test_a_ranked_report_with_no_room_for_one_line_is_left_out(self):
        done = brief_reports.fit_carried([self.part("Status: PASS\nNotes: " + "n" * 100, 1)], 10, 1000, "tg")
        self.assertEqual(len(done), 1)
        self.assertTrue(done[0].startswith("### Reports not shown"))

    def test_a_ranked_report_whose_kept_sections_pass_the_room_left_is_left_out(self):
        first = self.part("Status: PASS\n" + "a" * 30 + ("\n" + "a" * 30) * 20, 0)
        second = self.part("Issues: x" + ("\n" + "b" * 40) * 20, 1, ("Issues",))
        done = brief_reports.fit_carried([first, second], 700, 1200, "tg")
        self.assertEqual(len(done), 2)
        self.assertTrue(done[1].startswith("### Reports not shown"))


if __name__ == "__main__":
    unittest.main()
