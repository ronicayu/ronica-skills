"""The rules of a session's report (scripts/report_rules.py), with scripted answers in place of the worktree, git, the check
commands and Taskgraph: no test here starts a process.
Run: "$PY" plugins/rkit/tests/run_parallel.py (all tests, in parallel)"""

import unittest

import rule_script

import brief_reports  # noqa: E402
import report_rules as rules  # noqa: E402

GOOD = "Status: PASS\nSummary: It works now.\nCheckpoint: done\n"
KINDS = "test, shot, video, cli, before-after, doc, url"
MOVE = "`Follow-ups:` as `nonblocking: <finding>: <why it does not block>`"
FIX = ("add the line `Asked: #12, #15` (the ids of the asks it relied on) or `Asked: none: <one-line reason>` at the start of a "
       "line; ask first (agents/worker.md, Ask first): report ISSUES or BLOCKED only when one Manager answer cannot settle it, no "
       "ask is left, or the work cannot be finished")
SUMMARY = ("a {} report needs a non-empty `Summary:` line, 1-3 lines of plain words: what behaviour changed, as a user or developer "
           "would notice it (before -> now); or, for a report that found a problem, what is wrong. No statistics, no file lists. "
           "The issue comment shows it above the full report")


class Case(rule_script.Case):
    def ops(self, **answers):
        return rule_script.Script({"id": 1}, rules.ReportOps, **answers)


class FieldsTest(unittest.TestCase):
    def test_a_field_runs_to_the_next_label_and_a_later_one_counts_only_right_after_it(self):
        for body, name, found in (
                ("Ran: a\n  b\nFiles: x\n", "Ran", "a\n  b"), ("Files: x\n", "Ran", ""), ("Ran:\nFiles: x\n", "Ran", ""),
                ("Issues: one\nIssues: two\n", "Issues", "one\ntwo"), ("Files: x\nRan: y\nFiles: z\n", "Files", "x"),
                ("Ran: <!-- no --> a\n", "Ran", "a")):
            with self.subTest(body):
                self.assertEqual(rules.report_field(body, name), found)

    def test_the_follow_ups_with_their_labels(self):
        body = ("Follow-ups: None.\n- doc: README: stale\n* found: x\nleftover process 4\n\nweird: y\nplain\n- none\n"
                "<!-- test: hidden -->\ndesign:\ntest:no space\n")
        self.assertEqual(rules.follow_ups(body), [
            ("doc", "- doc: README: stale"), ("found", "* found: x"), ("unlabelled", "weird: y"), ("unlabelled", "plain"),
            ("design", "design:"), ("unlabelled", "test:no space")])
        self.assertEqual((rules.follow_ups(None), rules.follow_ups("Status: PASS\n")), ([], []))

    def test_the_issue_and_evidence_lines_leave_out_none_and_empty_lines(self):
        self.assertEqual(rules.issue_lines("Issues: - blocking: a\n\n* b\nNone.\n"), ["blocking: a", "b"])
        self.assertEqual(rules.evidence_lines("Evidence: - a\n\n  b\nNone.\n"), ["- a", "b"])
        self.assertEqual((rules.issue_lines(None), rules.evidence_lines(None)), ([], []))

    def test_the_design_findings_of_a_worker_and_of_a_verifier(self):
        worker = {"id": 4, "kind": "task", "body": "Follow-ups: doc: a\ndesign: which key?\n"}
        verifier = {"id": 5, "kind": "verify", "body": "Issues: blocking: a\nblocking[design]: b\nblocking[test]: c\ndesign: d\n"}
        self.assertEqual(rules.design_lines(worker), [("4#2", "design: which key?")])
        self.assertEqual(rules.design_lines(verifier), [("5", "blocking[design]: b")])
        self.assertEqual(rules.design_lines({"id": 6, "kind": "task", "body": None}), [])

    def test_a_short_field_is_the_first_line_cut_at_the_limit(self):
        self.assertEqual(rules.short_field("Notes:\n one \n two\n", "Notes"), "one")
        self.assertEqual(rules.short_field("Notes: abcde\n", "Notes", 5), "abcde")
        self.assertEqual(rules.short_field("Notes: abcdef\n", "Notes", 5), "abcd…")
        self.assertEqual(rules.short_field(None, "Notes"), "")

    def test_a_proof_item_starts_at_a_marker_or_a_kind(self):
        body = "Proof: test: a\nmore\n\n- cli: b\n2. free\nurl: https://x\n- None.\n"
        self.assertEqual(rules.proof_items(body), ["test: a more", "cli: b", "free", "url: https://x"])
        self.assertEqual((rules.proof_items(None), rules.proof_items("Proof: None\n")), ([], []))

    def test_the_checks_of_a_verify_kind(self):
        config = {"report": {"checks": ["make"], "checks_by_kind": {"code": ["lint"]}}}
        self.assertEqual((rules.report_checks(config, "code"), rules.report_checks(config, "schema")), (["make", "lint"], ["make"]))


class ScopeTest(unittest.TestCase):
    def outside(self, scope, *changed):
        return brief_reports.outside_scope(scope, changed)

    def test_a_path_a_directory_and_a_glob_of_scope_are_inside(self):
        for scope, changed in (("src/a.py tests/test_a.py", ("src/a.py", "tests/test_a.py")), ("src/", ("src/deep/a.py",)),
                               ("the module src/calc and `docs/x.md`.", ("src/calc/a.py", "docs/x.md")),
                               ("./src/a.py, Makefile", ("src/a.py", "Makefile")), ("Dockerfile", ("Dockerfile",)),
                               (".github/workflows/", (".github/workflows/ci.yml",)),
                               ("src/**/*.{ts,tsx}", ("src/a/b.ts", "src/c.tsx")), ("**", ("a.py", "deep/b.py")),
                               ("scripts/*.py and tests", ("tests/t.py",)), ("src and its tests", ("src/a.py", "tests/b.py")),
                               ("src/a.py; may also touch src/b.py", ("src/b.py",)), ("src/a.py; also src/b.py", ("src/b.py",))):
            with self.subTest(scope):
                self.assertEqual(self.outside(scope, *changed), [])

    def test_what_scope_does_not_name_is_outside(self):
        for scope, changed, found in (("src/a.py", ("src/a.py", "src/b.py"), ["src/b.py"]),
                                      ("src/", ("srcs/a.py", "src.py"), ["src.py", "srcs/a.py"]),
                                      ("src/*.py", ("src/deep/a.py", "src/a.js"), ["src/a.js", "src/deep/a.py"]),
                                      ("src/; do not change src/api.py", ("src/api.py",), []),
                                      ("src/a.py; tests/b.py stays", ("tests/b.py",), ["tests/b.py"]),
                                      ("Makefile", ("Makefile", "x.py"), ["x.py"]),
                                      ("src/a.py; also not src/b.py", ("src/b.py",), ["src/b.py"]),
                                      ("src/a.py (read-only: src/b.py)", ("src/b.py",), ["src/b.py"]), ("* src/a.py", ("b.py",), ["b.py"]), ("the parser module", ("parser/a.py", "src/b.py"), ["src/b.py"])):
            with self.subTest(scope):
                self.assertEqual(self.outside(scope, *changed), found)

    def test_a_scope_that_names_no_path_is_not_judged(self):
        for scope in (None, "", "the parser module", "."):
            with self.subTest(scope=scope):
                self.assertEqual(self.outside(scope, "src/a.py"), [])


class PathsTest(Case):
    def test_which_backticked_words_are_paths(self):
        for token, path in (
                ("src/a.py", "src/a.py"), ("src/a.py:12", "src/a.py"), ("src/a.py:12-14", "src/a.py"), ("a.py", "a.py"), ("src/", "src/"),
                ("/tmp/x", "/tmp/x"), ("/tmp/../x", "/tmp/../x"), ("/tmp", "/tmp"),
                ("word", None), ("a.unknown", None), ("make test", None), ("--flag/x", None), ("~/x", None), ("https://x/y", None),
                ("src/*.py", None), ("<id>/a", None), ("$HOME/x", None), ("a/{b}", None), ("../x", None), ("a/../b", None)):
            with self.subTest(token):
                self.assertEqual(rules.repository_path(token), path)

    def test_when_a_path_is_missing(self):
        for name, path, answers, missing in (
                ("there", "a/b", dict(exists=True), False), ("ignored", "a/b", dict(exists=False, ignored=True), False),
                ("missing", "a/b", dict(exists=False, ignored=False), True), ("elsewhere", "/a/b", dict(in_worktree=False), False),
                ("absolute and there", "/a/b", dict(in_worktree=True, exists=True), False),
                ("absolute and missing", "/a/b", dict(in_worktree=True, exists=False), True)):
            with self.subTest(name):
                ops = self.ops(**answers)
                self.assertIs(rules.is_missing(path, ops), missing)
                self.assertEqual(ops.log, [(ask, path) for ask in answers])

    def test_the_problem_names_the_word_the_field_and_the_line(self):
        ops = self.ops(exists=False, ignored=False)
        body = ("Files: `src/a.py:3` and `word`\n`src/b.py` deleted\n`src/c.py` was Removed\nProof: `p/x`\nEvidence: `e/x`\nRan:  `r/x` \n"
                "Issues: `i/x`\n")
        tail = "correct the path, or say on that line that it was deleted or removed"
        self.assertEqual(rules.path_problems(body, ops), [
            f"`src/a.py:3` under Files is not a path in this worktree (line: `src/a.py:3` and `word`); {tail}",
            f"`p/x` under Proof is not a path in this worktree (line: `p/x`); {tail}",
            f"`e/x` under Evidence is not a path in this worktree (line: `e/x`); {tail}",
            f"`r/x` under Ran is not a path in this worktree (line: `r/x`); {tail}"])
        self.assertEqual(rules.path_problems(None, self.ops()), [])


class ProofTest(Case):
    def problems(self, body, required=False, proof_dir="/p", **answers):
        return rules.proof_problems(body, required, proof_dir, self.ops(**answers))

    def test_a_required_proof_has_one_to_three_lines(self):
        def problem(n):
            return [f"PASS of a code task needs 1 to 3 `Proof:` lines, found {n}; pick the 1-3 that a reviewer opens first, the rest stays "
                    "under `Evidence:`; each line is `<kind>: <path or URL>: <what it shows>`, the kind one of " + KINDS]
        for n in range(5):
            body = "Proof:\n" + "cli: a\n" * n
            with self.subTest(n):
                self.assertEqual(self.problems(body, required=True), [] if 1 <= n <= 3 else problem(n))
                self.assertEqual(self.problems(body), [])

    def test_the_form_of_a_line(self):
        for line, found in (
                ("- free text", [f"Proof line with no kind: `free text`; start it with one of {KINDS} and a colon"]),
                ("test: fails at base, passes at head", []), ("cli: red", []), ("url: https://x", []),
                ("url: http://x", ["Proof line `url: http://x` has an http:// URL; use https://"]),
                ("url: HTTP://x", ["Proof line `url: HTTP://x` has an http:// URL; use https://"]),
                ("doc: `docs/a.md`", []), ("doc: `/p/a b`", [])):
            with self.subTest(line):
                self.assertEqual(self.problems(f"Proof: {line}\n"), found)

    def test_an_absolute_path_is_a_file_under_the_proof_folder(self):
        body, put = "Proof: shot: `/p/a.png:3`\n", "put files you make there, or name a relative worktree path"
        self.assertEqual(self.problems(body, in_folder=True, exists=True), [])
        self.assertEqual(self.problems(body, in_folder=True, exists=False),
                         ["Proof file `/p/a.png:3` does not exist; write it before you report"])
        self.assertEqual(self.problems(body, in_folder=False),
                         [f"Proof path `/p/a.png:3` is absolute and not under the proof folder `/p`; {put}"])
        self.assertEqual(self.problems(body, proof_dir=""), [f"Proof path `/p/a.png:3` is absolute and not under the proof folder; {put}"])
        self.assertEqual(self.problems(body, proof_dir=None), [])
        ops = self.ops(in_folder=True, exists=True)
        rules.proof_problems(body, False, "/p", ops)
        self.assertEqual(ops.log, [("in_folder", "/p/a.png", "/p"), ("exists", "/p/a.png")])


class FieldRulesTest(unittest.TestCase):
    def test_the_required_ran_lines(self):
        body = "Ran: - `make test` ok\n**lint** clean\nmy build\n"
        self.assertEqual(rules.ran_problems(body, ("make", "lint")), [])
        self.assertEqual(rules.ran_problems(body, ("make", "build", "x")), [
            "PASS needs a `Ran:` line that starts with each of `make`, `build`, `x` (the project's [report] require_ran); missing: `build`, "
            "`x`. Run the step and paste its result as that line, or report ISSUES"])
        self.assertEqual(len(rules.ran_problems(None, ("make",))), 1)

    def test_the_changed_files_that_files_leaves_out(self):
        lead = "that this task changed (`git diff --name-only <base>...HEAD`): "
        for body, changed, found in (
                ("Files: src/a.py, `./b c.txt:3`, ./d.py.\n", ["src/a.py", "b c.txt", "d.py"], []),
                ("Files: src/\n", ["src/a.py"], [f"`Files:` leaves out 1 file {lead}`src/a.py`; list each"]),
                (None, ["a", "b"], [f"`Files:` leaves out 2 files {lead}`a`, `b`; list each"]),
                ("Files: none\n", [f"f{i}" for i in range(10)],
                 [f"`Files:` leaves out 10 files {lead}" + ", ".join(f"`f{i}`" for i in range(10)) + "; list each"]),
                ("Files: none\n", [f"f{i}" for i in range(20)],
                 [f"`Files:` leaves out 20 files {lead}" + ", ".join(f"`f{i}`" for i in range(10)) + ", and 10 more; list each"]),
                ("Files: src/\n", [f"src/{i}" for i in range(20)],
                 [f"`Files:` leaves out 20 files {lead}" + ", ".join(f"`src/{i}`" for i in range(10)) + ", and 10 more; list each"]),
                ("Files: src/ `lib`\n", [f"src/{i}" for i in range(20)] + ["lib/a"], []),
                ("Files: src/\n", [f"src/{i}" for i in range(20)] + ["lib/a"],
                 [f"`Files:` leaves out 1 file {lead}`lib/a`; list each, or name a directory such as `src/` (more than 20 files changed)"])):
            with self.subTest(body, files=len(changed)):
                self.assertEqual(rules.files_problems(body, changed), found)

    def test_issues_and_blocked_name_their_asks(self):
        for body in ("Asked: #12\n", "Asked: #12, #15\n", "Asked: #12 #15 (both answered)\n", "Asked: #1 — late\n", "Asked: none: no choice\n",
                     "Asked: NONE: x\n"):
            for status in ("ISSUES", "BLOCKED"):
                with self.subTest(body, status=status):
                    self.assertEqual(rules.asked_problems(body, status), [])
        for body, problem in (
                ("Asked: 12\nmore\n", "BLOCKED: `Asked: 12` is not `#12, #15` or `none: <reason>`; "),
                ("Asked: none\n", "BLOCKED: `Asked: none` is not `#12, #15` or `none: <reason>`; "),
                ("Files: a\n  - **Asked**: #12 \n", "BLOCKED needs an `Asked:` line at the start of a line, not `- **Asked**: #12`; "),
                ("Asked:\n", "BLOCKED needs an `Asked:` line; "), (None, "BLOCKED needs an `Asked:` line; ")):
            with self.subTest(body):
                self.assertEqual(rules.asked_problems(body, "BLOCKED"), [problem + FIX])
        self.assertEqual((rules.asked_problems("", "PASS"), rules.asked_problems("", None)), ([], []))

    def test_the_findings_of_a_verifier(self):
        for body, status, found in (
                ("Issues: blocking: a\nblocking[claim]: b\n", "ISSUES", []), ("Issues: None\n", "PASS", []), ("Issues: x\n", "BLOCKED", []),
                ("Issues: None\n", "ISSUES", ["Status ISSUES needs at least one `blocking:` line under `Issues:`; with only non-blocking "
                                              f"findings, report PASS and list them under {MOVE}"]),
                ("Issues: blocking[x]: a\n", "ISSUES", [
                    "Issues line `blocking[x]: a` has no `blocking:` label; start it with `blocking:` (or `blocking[<category>]:`, the "
                    "category one of stale-ref, claim, test, scope, shots, behaviour, evidence, design) and say why it blocks, or move a "
                    f"non-blocking finding to {MOVE}"]),
                ("Issues: blocking: a\n", "PASS", [
                    "Issues line `blocking: a` is not allowed; a PASS report has no blocking finding; report ISSUES, or move a non-blocking "
                    f"finding to {MOVE}"])):
            with self.subTest(body, status=status):
                self.assertEqual(rules.verifier_problems(body, status), found)

    def test_the_verdict_agrees_with_the_status(self):
        for body, status, want in (("Verdict: test-verified\n", "ISSUES", "verify-failed"), ("Verdict: verify-failed\n", "BLOCKED", "verify-blocked")):
            self.assertEqual(rules.verdict_problems(body, status), [
                f"Status {status} needs `Verdict: {want}`, not {body.split()[1]}; a report with blocking issues has not verified the work"])
        for body, status in (("Verdict: verify-failed\n", "ISSUES"), ("", "ISSUES"), ("Verdict: verify-failed\n", "PASS"),
                             ("Verdict: verify-failed\n", None)):
            with self.subTest(body, status=status):
                self.assertEqual(rules.verdict_problems(body, status), [])

    def test_a_second_issues_field_of_a_verifier_is_a_warning(self):
        body = "Issues: a\nIssues: b\n"
        self.assertEqual(rules.report_warning(body, True), "the report has more than one `Issues:` field; write a single `Issues:` field, one "
                                                           "finding per line")
        self.assertIsNone(rules.report_warning(body, False))
        self.assertIsNone(rules.report_warning("Issues: a\n<!--\nIssues: b\n-->\n", True))


class FormTest(unittest.TestCase):
    def test_what_every_report_needs(self):
        for body, status, acceptance, found in (
                (GOOD, "PASS", None, []),
                ("", None, 3, ["no `Status:` line that says PASS, ISSUES or BLOCKED", "no `Checkpoint:` line"]),
                ("Checkpoint: x\n", "ISSUES", None, [SUMMARY.format("ISSUES")]),
                (GOOD + "Follow-ups: doc: a\nodd\n", "PASS", None, [
                    "Follow-ups line with no label: `odd`; start it with one of caller, doc, test, other, found, split, flake, decision, "
                    "nonblocking, design, as `<label>: <path or question>: <why>`"]),
                (GOOD + "Evidence: a\nb\n", "PASS", 2, []),
                (GOOD + "Evidence: a\nb\n", "PASS", 3, ["PASS needs one `Evidence:` line per ACCEPTANCE line: found 2, ACCEPTANCE has 3"]),
                (GOOD, "ISSUES", 3, [])):
            with self.subTest(body, status=status):
                self.assertEqual(rules.form_problems(body, status, acceptance), found)

    def test_a_long_summary_is_one_problem(self):
        found = rules.form_problems("Summary: a\nb\nc\nd\nCheckpoint: x\n", "PASS", None)
        self.assertEqual(found, [rules.summary_problem("a\nb\nc\nd")])
        self.assertIn("lines", found[0])


class ChecksTest(Case):
    def check(self, *commands, **answers):
        ops = self.ops(**answers)
        return rules.check_problems(commands, 9, ops), ops.log

    def test_the_commands_run_in_order_on_a_clean_tree(self):
        self.assertEqual(self.check("a", "b", uncommitted=[], run_check=(0, "")),
                         ([], [("uncommitted",), ("run_check", "a", 9), ("uncommitted",), ("run_check", "b", 9), ("uncommitted",)]))

    def test_a_dirty_tree_runs_nothing(self):
        self.assertEqual(self.check("a", uncommitted=[f"f{i}" for i in range(6)]), ([
            "the worktree has uncommitted changes (f0, f1, f2, f3, f4, and 1 more); the report checks judge committed code: commit them (or "
            "remove what is not part of the change), then run check-report again"], [("uncommitted",)]))

    def test_the_first_failure_ends_the_checks(self):
        lead = "report check `a` "
        for answer, problem in (
                ((None, ""), "timed out after 9 seconds (the project's [report] checks); fix the cause and run check-report again, or report ISSUES"),
                ((3, "last"), "exited 3 (the project's [report] checks); PASS needs it to exit 0. Fix the cause, or report ISSUES. Last lines of "
                              "its output:\nlast")):
            with self.subTest(answer):
                self.assertEqual(self.check("a", "b", uncommitted=[], run_check=answer), ([lead + problem], [("uncommitted",), ("run_check", "a", 9)]))

    def test_a_check_that_leaves_files_behind_is_named(self):
        left = iter([[], ["out"]])
        self.assertEqual(self.check("a", "b", uncommitted=lambda: next(left), run_check=(0, ""))[0], [
            "report check `a` left files behind in the worktree (out); a check must change nothing that git does not ignore. Fix the check, or "
            "add the files to .gitignore, then run check-report again"])


class ReportProblemsTest(Case):
    """Which rules a report meets, by its status and its author."""

    ALL = dict(proof=True, proof_dir="/p", require_ran=("make",), checks=("ci",), check_timeout=9, base="b" * 7, target="main", mailbox="ctx")
    FULL = GOOD + "Ran: make\nFiles: a.py\nProof: cli: ok\nEvidence: `src/a.py`\n"

    def judge(self, body, answers, **check):
        ops = self.ops(**answers)
        return rules.report_problems(body, rules.ReportCheck(**check), ops), ops.log

    def test_a_pass_with_every_check(self):
        answers = dict(changed_files=["a.py"], exists=True, uncommitted=[], run_check=(0, ""), unacked_steers=[])
        self.assertEqual(self.judge(self.FULL, answers, **self.ALL), ([], [
            ("changed_files", "b" * 7, "main"), ("exists", "src/a.py"), ("uncommitted",), ("run_check", "ci", 9), ("uncommitted",),
            ("unacked_steers", "ctx")]))

    def test_a_pass_with_a_problem_runs_no_command_and_still_names_the_steers(self):
        body = self.FULL.replace("Ran: make\n", "").replace("a.py\n", "none\n", 1).replace("Proof: cli: ok\n", "")
        answers = dict(changed_files=["a.py"], exists=False, ignored=False, unacked_steers=["steer #4 has no ack"])
        found, log = self.judge(body, answers, **self.ALL)
        self.assertEqual([p.split(" ")[0:3] for p in found], [["PASS", "needs", "a"], ["`Files:`", "leaves", "out"], ["PASS", "of", "a"],
                                                              ["`src/a.py`", "under", "Evidence"], ["steer", "#4", "has"]])
        self.assertEqual(found[-1], "steer #4 has no ack: run the inbox command in MAILBOX, act on it and ack it, then list it under Deviations")
        self.assertEqual(log, [("changed_files", "b" * 7, "main"), ("exists", "src/a.py"), ("ignored", "src/a.py"), ("unacked_steers", "ctx")])

    def test_a_pass_with_no_option_asks_nothing_about_git_commands_or_steers(self):
        self.assertEqual(self.judge(GOOD, {}), ([], []))

    def test_changed_files_that_git_cannot_name_are_not_checked(self):
        for changed in (None, []):
            with self.subTest(changed):
                self.assertEqual(self.judge(GOOD, dict(changed_files=changed), base="b"), ([], [("changed_files", "b", None)]))

    def test_an_issues_report_has_its_paths_checked_and_a_blocked_one_has_not(self):
        body = "Status: {}\nSummary: s\nCheckpoint: c\nAsked: #1\nProof: junk\nEvidence: `src/a.py`\n"
        no_mailbox = {**self.ALL, "mailbox": None}
        self.assertEqual(self.judge(body.format("ISSUES"), dict(exists=True), **no_mailbox), ([], [("exists", "src/a.py")]))
        self.assertEqual(self.judge(body.format("BLOCKED"), {}, **no_mailbox), ([], []))
        found, _ = self.judge(body.format("BLOCKED").replace("Asked: #1\n", ""), {})
        self.assertEqual(found, ["BLOCKED needs an `Asked:` line; " + FIX])

    def test_a_report_with_no_status_has_no_path_checked(self):
        self.assertEqual(self.judge("Evidence: `src/a.py`\n", {}, **{**self.ALL, "mailbox": None}),
                         (["no `Status:` line that says PASS, ISSUES or BLOCKED", "no `Checkpoint:` line"], []))

    def test_a_verifier_report_meets_the_verifier_rules_only(self):
        body = "Status: ISSUES\nSummary: s\nCheckpoint: c\nVerdict: test-verified\nIssues: a\nEvidence: `src/a.py`\n"
        found, log = self.judge(body, dict(unacked_steers=[]), verifier=True, **self.ALL)
        self.assertEqual(found, rules.verifier_problems(body, "ISSUES") + rules.verdict_problems(body, "ISSUES"))
        self.assertEqual((len(found), log), (2, [("unacked_steers", "ctx")]))
        self.assertEqual(self.judge(self.FULL, dict(unacked_steers=[]), verifier=True, **self.ALL), ([], [("unacked_steers", "ctx")]))


if __name__ == "__main__":
    unittest.main()
