"""Tests for the ci_speed dimension: ghfacts pr_ci and branch protection, detect speed facts, score levels and gaps.

Run: python -m unittest discover -s plugins/repo-healthcheck/tests
"""

import datetime
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "skills", "repo-healthcheck", "scripts")
sys.path.insert(0, SCRIPTS)


def load(name):
    spec = importlib.util.spec_from_file_location("ci_speed_test_" + name, os.path.join(SCRIPTS, name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


detect = load("detect")
ghfacts = load("ghfacts")
score = load("score")
render = load("render")

NOW = datetime.date(2026, 11, 10)
T0 = datetime.datetime(2025, 1, 5, 10, 0, 0)

FAKE_GH = """#!/bin/sh
printf '%s\\n' "$*" >> "$FAKE_GH_DIR/log"
case "$1 $2" in
  "auth status") exit 0 ;;
  "repo view") name=repo_view ;;
  "run list")
    case "$*" in
      *"--event pull_request"*) name=pr_run_list ;;
      *"--event merge_group"*) name=mg_run_list ;;
      *) name=run_list ;;
    esac ;;
  "pr list") name=pr_list ;;
  *)
    case "$2" in
      */rules/branches/*) name=rules ;;
      */branches/*/protection) name=protection ;;
      */actions/runs/*/jobs*) name=run_jobs ;;
      */actions/workflows/*/runs*) name=wf_runs ;;
      */actions/workflows*) name=wf_list ;;
      */code-scanning/analyses*) name=code_scanning ;;
      *) name=repo_api ;;
    esac ;;
esac
[ -f "$FAKE_GH_DIR/$name.out" ] && cat "$FAKE_GH_DIR/$name.out"
[ -f "$FAKE_GH_DIR/$name.err" ] && cat "$FAKE_GH_DIR/$name.err" >&2
exit "$(cat "$FAKE_GH_DIR/$name.code" 2>/dev/null || echo 0)"
"""


def stamp(seconds):
    return (T0 + datetime.timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


def pr_run(sha, workflow, start, end, run_id, conclusion="success"):
    return {"conclusion": conclusion, "createdAt": stamp(start), "updatedAt": stamp(end), "workflowName": workflow,
            "headSha": sha, "databaseId": run_id}


def job(name, start, end, conclusion="success"):
    return {"name": name, "started_at": stamp(start), "completed_at": stamp(end), "conclusion": conclusion}


class FakeGh(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="speed-repo-")
        self.fake = tempfile.mkdtemp(prefix="speed-fake-")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.addCleanup(shutil.rmtree, self.fake, ignore_errors=True)
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        for args in (["init", "-q"], ["remote", "add", "origin", "git@github.com:acme/widgets.git"]):
            subprocess.run(["git", "-c", "init.defaultBranch=main"] + args, cwd=self.root, env=env, check=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.bin = os.path.join(self.fake, "bin")
        self.data = os.path.join(self.fake, "data")
        os.makedirs(self.bin)
        os.makedirs(self.data)
        with open(os.path.join(self.bin, "gh"), "w") as handle:
            handle.write(FAKE_GH)
        os.chmod(os.path.join(self.bin, "gh"), 0o755)
        saved = dict(os.environ)
        os.environ["PATH"] = self.bin + os.pathsep + os.environ.get("PATH", "")
        os.environ["FAKE_GH_DIR"] = self.data
        self.addCleanup(self.restore, saved)
        self.answer("repo_view", {"visibility": "PUBLIC", "isFork": False, "defaultBranchRef": {"name": "main"},
                                  "stargazerCount": 1})
        self.answer("run_list", [])
        self.answer("pr_run_list", [])
        self.answer("rules", [])
        self.answer("protection", "", err="gh: Branch not protected (HTTP 404)\n", code=1)
        self.answer("wf_list", {"workflows": []})
        self.answer("code_scanning", [])
        self.answer("repo_api", {})
        self.answer("pr_list", [])

    @staticmethod
    def restore(saved):
        os.environ.clear()
        os.environ.update(saved)

    def answer(self, name, out=None, err=None, code=0):
        for suffix, value in (("out", out), ("err", err), ("code", code)):
            path = os.path.join(self.data, "%s.%s" % (name, suffix))
            if value is None:
                if os.path.exists(path):
                    os.remove(path)
                continue
            with open(path, "w") as handle:
                handle.write(value if isinstance(value, str) else json.dumps(value))

    def calls(self):
        path = os.path.join(self.data, "log")
        if not os.path.exists(path):
            return []
        with open(path) as handle:
            return [line.strip() for line in handle if line.strip()]

    def collect(self, **kwargs):
        return ghfacts.collect(self.root, **kwargs)


class PullRequestCi(FakeGh):
    def five_shas(self):
        runs = [
            pr_run("a", "CI", 0, 300, 11),
            pr_run("b", "CI", 0, 540, 21), pr_run("b", "Lint", 5, 600, 22),
            pr_run("c", "CI", 0, 900, 31), pr_run("c", "Lint", 0, 60, 32),
            pr_run("d", "CI", 0, 1200, 41),
            pr_run("e", "CI", 0, 3000, 51),
            pr_run("e", "Nightly", 0, 9000, 52, conclusion="cancelled"),
        ]
        self.answer("pr_run_list", runs)
        self.answer("run_jobs", {"jobs": [job("lint", 0, 60), job("unit tests", 10, 800), job("skipped", 0, 5000, "skipped")]})

    def test_wall_time_is_newest_update_minus_oldest_creation_per_sha(self):
        self.five_shas()
        pr_ci = self.collect()["pr_ci"]
        self.assertEqual(pr_ci["shas"], 5)
        self.assertEqual(pr_ci["median_wall_s"], 900)
        self.assertEqual(pr_ci["p90_wall_s"], 3000)

    def test_a_cancelled_run_does_not_stretch_the_wall_time(self):
        self.five_shas()
        self.assertEqual(self.collect()["pr_ci"]["p90_wall_s"], 3000)

    def test_slowest_job_comes_from_the_longest_run_of_the_sha_nearest_the_median(self):
        self.five_shas()
        pr_ci = self.collect()["pr_ci"]
        self.assertEqual(pr_ci["slowest"], {"workflow": "CI", "job": "unit tests", "duration_s": 790})
        jobs_calls = [c for c in self.calls() if "/actions/runs/" in c]
        self.assertEqual(len(jobs_calls), 1)
        self.assertTrue(jobs_calls[0].startswith("api repos/acme/widgets/actions/runs/31/jobs"))

    def test_the_pull_request_run_list_is_asked_for_pull_request_runs_with_the_run_limit(self):
        self.five_shas()
        self.collect(runs=7)
        asked = [c for c in self.calls() if c.startswith("run list") and "--event pull_request" in c]
        self.assertEqual(len(asked), 1)
        self.assertIn("--limit 7", asked[0])
        self.assertIn("headSha", asked[0])
        self.assertIn("databaseId", asked[0])

    def test_even_count_median_is_the_mean_of_the_middle_two(self):
        self.answer("pr_run_list", [pr_run("a", "CI", 0, 100, 1), pr_run("b", "CI", 0, 300, 2)])
        self.answer("run_jobs", {"jobs": []})
        pr_ci = self.collect()["pr_ci"]
        self.assertEqual((pr_ci["median_wall_s"], pr_ci["p90_wall_s"], pr_ci["slowest"]), (200, 300, None))

    def test_no_pull_request_runs(self):
        self.assertEqual(self.collect()["pr_ci"], {"shas": 0})

    def test_only_unfinished_or_cancelled_runs_count_as_none(self):
        self.answer("pr_run_list", [pr_run("a", "CI", 0, 100, 1, conclusion="cancelled"),
                                    pr_run("b", "CI", 0, 100, 2, conclusion="")])
        self.assertEqual(self.collect()["pr_ci"], {"shas": 0, "counted": 0, "skipped": {
            "reruns": 0, "not_success": 2, "late": 0}})

    def test_reruns_failures_and_late_runs_are_skipped_and_counted_apart(self):
        runs = [pr_run("a", "CI", 0, 600, 1), pr_run("a", "Lint", 30, 120, 2),
                pr_run("a", "CI", 40000, 40900, 3, conclusion="success") | {"attempt": 2},
                pr_run("a", "Zero", 5, 54000, 4, conclusion="failure"),
                pr_run("a", "Labeled", 900, 1000, 5),
                pr_run("b", "CI", 0, 1200, 6), pr_run("b", "CI", 601, 700, 7)]
        self.answer("pr_run_list", runs)
        self.answer("run_jobs", {"jobs": []})
        pr_ci = self.collect()["pr_ci"]
        self.assertEqual((pr_ci["shas"], pr_ci["counted"]), (2, 3))
        self.assertEqual(pr_ci["skipped"], {"reruns": 1, "not_success": 1, "late": 2})
        self.assertEqual((pr_ci["median_wall_s"], pr_ci["p90_wall_s"]), (900, 1200))

    def test_a_run_created_exactly_10_minutes_after_the_first_still_counts(self):
        self.answer("pr_run_list", [pr_run("a", "CI", 0, 100, 1), pr_run("a", "Lint", 600, 700, 2)])
        self.answer("run_jobs", {"jobs": []})
        pr_ci = self.collect()["pr_ci"]
        self.assertEqual((pr_ci["counted"], pr_ci["skipped"]["late"], pr_ci["median_wall_s"]), (2, 0, 700))

    def test_the_run_list_asks_for_attempt_and_started_at(self):
        self.collect()
        asked = [c for c in self.calls() if "--event pull_request" in c][0]
        self.assertIn("attempt", asked)
        self.assertIn("startedAt", asked)

    def test_a_merge_group_call_is_made_only_with_a_merge_queue(self):
        self.collect()
        self.assertFalse([c for c in self.calls() if "--event merge_group" in c])
        self.answer("rules", [{"type": "merge_queue", "parameters": {}}])
        self.answer("mg_run_list", [{"conclusion": "success", "attempt": 1}, {"conclusion": "failure", "attempt": 1},
                                    {"conclusion": "failure", "attempt": 2}, {"conclusion": "cancelled", "attempt": 1}])
        result = self.collect(runs=9)
        asked = [c for c in self.calls() if "--event merge_group" in c]
        self.assertEqual(len(asked), 1)
        self.assertIn("--limit 9", asked[0])
        self.assertEqual(result["merge_group"], {"runs": 3, "completed": 2, "pass_rate": 0.5})

    def test_a_failed_run_list_is_an_error(self):
        self.answer("pr_run_list", "", err="gh: boom\n", code=1)
        self.assertEqual(self.collect()["pr_ci"], {"error": "gh: boom"})

    def test_a_failed_jobs_call_leaves_only_the_slowest_job_out(self):
        self.five_shas()
        self.answer("run_jobs", "", err="gh: boom (HTTP 500)\n", code=1)
        pr_ci = self.collect()["pr_ci"]
        self.assertEqual((pr_ci["median_wall_s"], pr_ci["slowest"]), (900, None))

    def test_the_same_inputs_give_the_same_bytes(self):
        self.five_shas()
        first = json.dumps(self.collect(), sort_keys=True)
        self.assertEqual(first, json.dumps(self.collect(), sort_keys=True))

    def test_every_call_is_read_only(self):
        self.five_shas()
        self.collect()
        for call in self.calls():
            words = call.split()
            self.assertTrue(words[:2] in (["auth", "status"], ["repo", "view"], ["run", "list"], ["pr", "list"])
                            or words[0] == "api", call)
            self.assertFalse({"-X", "--method", "-f", "-F", "--input"} & set(words), call)


class BranchProtectionFlags(FakeGh):
    def protection(self):
        return self.collect()["branch_protection"]

    def test_classic_strict_true(self):
        self.answer("protection", {"required_status_checks": {"strict": True, "contexts": ["t"], "checks": []}})
        self.assertEqual((self.protection()["strict_up_to_date"], self.protection()["merge_queue"]), (True, False))

    def test_classic_strict_false(self):
        self.answer("protection", {"required_status_checks": {"strict": False, "contexts": ["t"], "checks": []}})
        self.assertEqual(self.protection()["strict_up_to_date"], False)

    def test_classic_without_status_checks_is_not_strict(self):
        self.answer("protection", {"enforce_admins": {"enabled": True}})
        self.assertEqual(self.protection()["strict_up_to_date"], False)

    def test_ruleset_strict_policy(self):
        self.answer("rules", [{"type": "required_status_checks", "parameters": {
            "strict_required_status_checks_policy": True, "required_status_checks": [{"context": "t"}]}}])
        self.assertEqual(self.protection()["strict_up_to_date"], True)

    def test_ruleset_without_strict_policy(self):
        self.answer("rules", [{"type": "required_status_checks", "parameters": {
            "strict_required_status_checks_policy": False, "required_status_checks": [{"context": "t"}]}}])
        self.assertEqual(self.protection()["strict_up_to_date"], False)

    def test_merge_queue_rule(self):
        self.answer("rules", [{"type": "merge_queue", "parameters": {}}])
        self.assertEqual(self.protection()["merge_queue"], True)

    def test_merge_queue_depth_and_group_come_from_the_rule(self):
        self.answer("rules", [{"type": "merge_queue", "parameters": {"max_entries_to_build": 10,
                                                                    "max_entries_to_merge": 3}}])
        flags = self.protection()
        self.assertEqual((flags["merge_queue"], flags["merge_queue_depth"], flags["merge_queue_group"]),
                         (True, 10, 3))

    def test_a_queue_without_parameters_has_no_depth(self):
        self.answer("rules", [{"type": "merge_queue"}])
        flags = self.protection()
        self.assertEqual((flags["merge_queue"], flags["merge_queue_depth"], flags["merge_queue_group"]),
                         (True, None, None))

    def test_no_queue_or_no_visibility_has_no_depth(self):
        self.assertEqual((self.protection()["merge_queue_depth"], self.protection()["merge_queue_group"]), (None, None))
        self.answer("rules", "", err="gh: Forbidden (HTTP 403)\n", code=1)
        self.assertIsNone(self.protection()["merge_queue_depth"])

    def test_no_protection_at_all_is_not_strict_and_has_no_queue(self):
        flags = self.protection()
        self.assertEqual((flags["state"], flags["strict_up_to_date"], flags["merge_queue"]), ("none", False, False))

    def test_a_source_the_token_cannot_see_leaves_the_answer_unknown(self):
        self.answer("protection", "", err="gh: Forbidden (HTTP 403)\n", code=1)
        flags = self.protection()
        self.assertEqual((flags["strict_up_to_date"], flags["merge_queue"]), (None, False))
        self.answer("rules", "", err="gh: Forbidden (HTTP 403)\n", code=1)
        flags = self.protection()
        self.assertEqual((flags["strict_up_to_date"], flags["merge_queue"]), (None, None))

    def test_strict_true_in_a_visible_source_wins_over_an_invisible_one(self):
        self.answer("protection", "", err="gh: Forbidden (HTTP 403)\n", code=1)
        self.answer("rules", [{"type": "required_status_checks", "parameters": {
            "strict_required_status_checks_policy": True, "required_status_checks": []}}])
        self.assertEqual(self.protection()["strict_up_to_date"], True)


# --------------------------------------------------------------------------
# detect.py: speed facts of a CI file
# --------------------------------------------------------------------------

class SpeedFacts(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="speed-detect-")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write(textwrap.dedent(text).lstrip("\n"))

    def speed(self, rel=".github/workflows/ci.yml"):
        files = detect.Detector(self.root, 10).run()["ci"]["files"]
        return [f for f in files if f["file"] == rel][0]["speed"]

    def kinds(self, text, rel=".github/workflows/ci.yml"):
        self.write(rel, text)
        return {kind: [(e["line"], e["evidence"]) for e in items] for kind, items in self.speed(rel).items() if items}

    def test_an_empty_workflow_has_all_five_lists_empty(self):
        self.write(".github/workflows/ci.yml", "on: pull_request\njobs:\n  a:\n    steps:\n      - run: echo hi\n")
        self.assertEqual(self.speed(), {"cache": [], "cancel_in_progress": [], "affected_only": [],
                                        "test_parallel": [], "shard": [], "merge_group": []})

    def test_actions_cache_and_rust_cache(self):
        found = self.kinds("""
            on: pull_request
            jobs:
              a:
                steps:
                  - uses: actions/cache@v4
                    with:
                      path: ~/.cache
                  - uses: Swatinem/rust-cache@v2
        """)
        self.assertEqual(found, {"cache": [(5, "actions/cache"), (8, "swatinem/rust-cache")]})

    def test_setup_actions_count_only_with_a_cache_input(self):
        found = self.kinds("""
            on: pull_request
            jobs:
              a:
                steps:
                  - uses: actions/setup-node@v4
                    with:
                      node-version: 20
                      cache: pnpm
                  - uses: actions/setup-python@v5
                    with:
                      python-version: "3.12"
                  - uses: actions/setup-go@v5
                    with:
                      cache-dependency-path: go.sum
        """)
        self.assertEqual(found, {"cache": [(8, "actions/setup-node with cache: pnpm"),
                                           (12, "actions/setup-go (caches by default from v4)"),
                                           (14, "cache-dependency-path")]})

    def test_gitlab_cache_and_interruptible(self):
        found = self.kinds("""
            test:
              script: pytest
              cache:
                paths:
                  - .venv
              interruptible: true
            lint:
              script: ruff check .
              interruptible: false
        """, ".gitlab-ci.yml")
        self.assertEqual(found, {"cache": [(3, "cache:")], "cancel_in_progress": [(6, "interruptible: true")]})

    def test_circleci_save_and_restore_cache(self):
        found = self.kinds("""
            version: 2.1
            jobs:
              build:
                steps:
                  - checkout
                  - restore_cache:
                      key: deps-{{ checksum "go.sum" }}
                  - run: go test ./...
                  - save_cache:
                      key: deps
                      paths: [~/go]
        """, ".circleci/config.yml")
        self.assertEqual(found["cache"], [(6, "restore_cache"), (9, "save_cache")])

    def test_cancel_in_progress_true_but_not_false(self):
        found = self.kinds("""
            on: pull_request
            concurrency:
              group: ci-${{ github.ref }}
              cancel-in-progress: true
            jobs:
              a:
                steps:
                  - run: echo
        """)
        self.assertEqual(found, {"cancel_in_progress": [(4, "cancel-in-progress: true")]})
        found = self.kinds("""
            on: pull_request
            concurrency:
              group: ci
              cancel-in-progress: false
            jobs:
              a:
                steps:
                  - run: echo
        """)
        self.assertEqual(found, {})

    def test_cancel_in_progress_by_pull_request_expression(self):
        found = self.kinds("""
            on: pull_request
            concurrency:
              group: ci
              cancel-in-progress: ${{ github.event_name == 'pull_request' }}
            jobs:
              a:
                steps:
                  - run: echo
        """)
        self.assertIn("cancel_in_progress", found)

    def test_any_expression_for_cancel_in_progress_counts(self):
        found = self.kinds("""
            on: pull_request
            concurrency:
              group: ci
              cancel-in-progress: ${{ !contains(github.ref, 'release/') }}
            jobs:
              a:
                steps:
                  - run: echo
        """)
        self.assertIn("cancel_in_progress", found)

    def test_default_caching_actions(self):
        found = self.kinds("""
            on: pull_request
            jobs:
              a:
                steps:
                  - uses: actions/setup-go@v5
                  - uses: actions/setup-go@v5
                    with:
                      cache: false
                  - uses: actions/setup-go@v3
                  - uses: astral-sh/setup-uv@v6
                    with:
                      enable-cache: true
                  - uses: astral-sh/setup-uv@v6
                  - uses: ruby/setup-ruby@v1
                    with:
                      bundler-cache: true
                  - uses: ruby/setup-ruby@v1
                  - uses: gradle/actions/setup-gradle@v4
                  - uses: gradle/gradle-build-action@v3
                    with:
                      cache-disabled: true
                  - uses: pnpm/action-setup@v4
        """)
        self.assertEqual([line for line, _ in found["cache"]], [5, 10, 14, 18])

    def test_no_xdist_plugin_flag_is_not_xdist(self):
        found = self.kinds("""
            on: pull_request
            jobs:
              a:
                steps:
                  - run: pytest -p no:xdist tests
        """)
        self.assertEqual(found, {})

    def test_paths_under_pull_request_count_but_paths_under_push_do_not(self):
        found = self.kinds("""
            on:
              push:
                paths:
                  - "src/**"
              pull_request:
                paths-ignore:
                  - "docs/**"
            jobs:
              a:
                steps:
                  - run: echo
        """)
        self.assertEqual(found, {"affected_only": [(6, "paths-ignore: under pull_request")]})
        found = self.kinds("""
            on:
              push:
                paths:
                  - "src/**"
              pull_request:
            jobs:
              a:
                steps:
                  - run: echo
        """)
        self.assertEqual(found, {})

    def test_paths_filter_actions_nx_and_turbo(self):
        found = self.kinds("""
            on: pull_request
            jobs:
              a:
                steps:
                  - uses: dorny/paths-filter@v3
                  - uses: tj-actions/changed-files@v44
                  - run: npx nx affected -t test
                  - run: turbo run test --filter=...[origin/main]
                  - run: turbo run test --filter=web
        """)
        self.assertEqual(found, {"affected_only": [
            (5, "dorny/paths-filter"), (6, "tj-actions/changed-files"), (7, "nx affected"),
            (8, "turbo --filter with [ or ...")]})

    def test_gitlab_rules_changes(self):
        found = self.kinds("""
            test:
              script: pytest
              rules:
                - changes:
                    - src/**
            lint:
              script: ruff check .
              rules:
                - if: $CI_COMMIT_BRANCH
        """, ".gitlab-ci.yml")
        self.assertEqual(found, {"affected_only": [(4, "rules: changes:")]})

    def test_parallel_test_commands(self):
        found = self.kinds("""
            on: pull_request
            jobs:
              a:
                steps:
                  - run: pytest -n auto tests
                  - run: python -m pytest --numprocesses=4
                  - run: npx jest --shard=1/3
                  - run: cargo nextest run
                  - run: pip install pytest-xdist
        """)
        self.assertEqual(found["test_parallel"], [
            (5, "pytest -n"), (6, "pytest -n"), (8, "cargo nextest"), (9, "pytest-xdist")])
        self.assertEqual(found["shard"], [(7, "--shard")])

    def test_a_plain_pytest_and_a_dash_n_elsewhere_do_not_count(self):
        found = self.kinds("""
            on: pull_request
            jobs:
              a:
                steps:
                  - run: pytest tests
                  - run: ls -n
        """)
        self.assertEqual(found, {})

    def test_matrix_counts_only_in_a_job_that_runs_tests(self):
        found = self.kinds("""
            on: pull_request
            jobs:
              tests:
                strategy:
                  matrix:
                    python: ["3.11", "3.12"]
                steps:
                  - run: pytest
              docs:
                strategy:
                  matrix:
                    os: [a, b]
                steps:
                  - run: mkdocs build
        """)
        self.assertEqual(found, {"shard": [(5, "strategy.matrix in job tests")]})
        self.write(".github/workflows/ci.yml", "on: pull_request\njobs:\n  tests:\n    strategy:\n      matrix:\n"
                   "        os: [a]\n    steps:\n      - run: pytest\n")
        self.assertEqual(self.speed()["shard"][0]["job"], "tests")

    def test_gitlab_parallel_in_a_test_job(self):
        found = self.kinds("""
            test:
              script: pytest
              parallel: 4
            docs:
              script: make docs
              parallel: 2
        """, ".gitlab-ci.yml")
        self.assertEqual(found, {"shard": [(3, "parallel in job test")]})

    def test_merge_group_trigger(self):
        found = self.kinds("""
            on:
              pull_request:
              merge_group:
            jobs:
              a:
                steps:
                  - run: echo
        """)
        self.assertEqual(found, {"merge_group": [(3, "merge_group trigger")]})
        found = self.kinds("""
            on: [pull_request, merge_group]
            jobs:
              a:
                steps:
                  - run: echo
        """)
        self.assertEqual(found, {"merge_group": [(1, "merge_group trigger")]})

    def test_the_same_files_give_the_same_bytes(self):
        self.write(".github/workflows/ci.yml", "on: pull_request\njobs:\n  a:\n    steps:\n      - uses: actions/cache@v4\n")
        first = json.dumps(self.speed(), sort_keys=True)
        self.assertEqual(first, json.dumps(self.speed(), sort_keys=True))


# --------------------------------------------------------------------------
# score.py: levels and gaps
# --------------------------------------------------------------------------

CATEGORIES = [c for c in detect.CATEGORIES if c != "hooks"]
NO_SPEED = {"cache": [], "cancel_in_progress": [], "affected_only": [], "test_parallel": [], "shard": [],
            "merge_group": []}


def entry(**found):
    return {"line": 1, "evidence": found}


def project(path=".", direct=1):
    return {"path": path, "manifest": None, "manifests": [], "languages": ["python"],
            "stats": {"python": {"files": 3, "loc": 5000, "test_files": 1, "test_loc": 10}},
            "categories": {c: [] for c in CATEGORIES}, "dependencies": {"direct": direct, "dev": 0, "files": []},
            "workspace": None, "members": [], "publishable": None,
            "test_suites": [{"path": path, "language": "python", "files": 1, "loc": 10}]}


def test_row(job="a"):
    return {"tool": "pytest", "category": "tests", "language": "python", "file": ".github/workflows/ci.yml",
            "line": 10, "how": "ci", "lines": [10], "commands": ["pytest"], "non_blocking": False,
            "pull_request": True, "jobs": [job]}


def detect_json(subs=None, speed=None, lockfiles=True, pr=True, ci=True, jobs=None, tests=True):
    ci_files = [{"file": ".github/workflows/ci.yml", "provider": "github", "pull_request": pr,
                 "tools": [test_row()] if tests else [], "jobs": jobs or [], "installs": [],
                 "speed": dict(NO_SPEED, **(speed or {}))}] if ci else []
    return {"repo": "/r", "commit": "abc", "default_branch": "main", "languages": {},
            "subprojects": subs or [project()], "shared": [], "precommit": {"tools": []}, "strictness": [],
            "coverage_thresholds": [], "suppressions": {}, "architecture_docs": [],
            "ci": {"files": ci_files, "locked_installs": []},
            "setup": {"lockfiles": [{"file": "uv.lock", "ecosystem": "python", "subproject": ".", "last_commit": None}]
                         if lockfiles else [], "toolchain_pins": [], "task_runners": [],
                      "devcontainer": [], "dockerfiles": [], "compose": [], "update_bots": [],
                      "requirements_files": []},
            "docs": {"readme": "README.md", "headings": [], "commands": [], "install": {"found": True},
                     "run": {"found": True}, "test": {"found": True}, "contributing": None}}


def gh_json(median=None, p90=None, slowest=None, shas=5, strict=False, queue=False, default_median=None,
            pass_rate=0.97, depth=None, workflows=None, group_rate=None):
    pr_ci = {"shas": 0} if median is None else {"shas": shas, "median_wall_s": median, "p90_wall_s": p90,
                                                 "slowest": slowest}
    overall = {"completed": 50, "pass_rate": pass_rate, "rerun_rate": 0.02, "median_duration_s": default_median,
               "last_failure": None}
    data = {"available": True, "visibility": "public", "runs": {"overall": overall, "workflows": workflows or {}},
            "pr_ci": pr_ci, "branch_protection": {"state": "protected", "required_status_checks": ["t"],
                                                  "strict_up_to_date": strict, "merge_queue": queue,
                                                  "merge_queue_depth": depth},
            "security_and_analysis": "not_visible", "pull_requests": None}
    if group_rate is not None:
        data["merge_group"] = {"runs": 20, "completed": 20, "pass_rate": group_rate}
    return data


def build(det, gh=None):
    return score.build(det, {"files": [], "active_authors_12m": 3}, gh, None, now=NOW)


def row_of(result):
    return [r for r in result["dimensions"] if r["id"] == "ci_speed"][0]


def speed_gaps(result):
    return sorted(g["id"] for g in result["gaps"] if g["dimension"] == "ci_speed")


class Levels(unittest.TestCase):
    def level(self, median, p90=100, **kw):
        row = row_of(build(detect_json(), gh_json(median, p90, **kw)))
        return row["level"], row["rule"]

    def test_the_boundaries_of_the_median(self):
        self.assertEqual(self.level(600, 5000), (2, "ci_speed.2"))
        self.assertEqual(self.level(601, 5000), (1, "ci_speed.1"))
        self.assertEqual(self.level(1800), (1, "ci_speed.1"))
        self.assertEqual(self.level(1801), (0, "ci_speed.0"))

    def test_level_3_needs_a_p90_of_at_most_20_minutes(self):
        self.assertEqual(self.level(600, 1200), (3, "ci_speed.3"))
        self.assertEqual(self.level(600, 1201), (2, "ci_speed.2"))

    def test_a_slow_median_is_never_level_3(self):
        self.assertEqual(self.level(601, 700), (1, "ci_speed.1"))

    def test_the_facts_say_what_was_counted(self):
        gh = gh_json(1740, 5760)
        gh["pr_ci"].update(counted=31, skipped={"reruns": 2, "not_success": 8, "late": 1})
        facts = " ".join(row_of(build(detect_json(), gh))["facts"])
        self.assertIn("counted 31 first-attempt successful runs of 5 pull request SHAs; skipped 2 reruns, "
                      "8 not successful, 1 late", facts)

    def test_the_summary_gives_median_p90_and_the_slowest_job(self):
        slowest = {"workflow": "CI", "job": "agentic-team", "duration_s": 2400}
        row = row_of(build(detect_json(), gh_json(1740, 5760, slowest)))
        self.assertEqual(row["summary"], "Median 29 min, p90 96 min; slowest job agentic-team (40 min).")
        self.assertEqual(row["layer"], 6)

    def test_a_long_job_name_drops_out_of_the_summary_but_stays_in_the_facts(self):
        slowest = {"workflow": "CI", "job": "very long job name with many many words in it", "duration_s": 2400}
        row = row_of(build(detect_json(), gh_json(1740, 5760, slowest)))
        self.assertEqual(row["summary"], "Median 29 min, p90 96 min.")
        self.assertTrue(any("very long job name" in f for f in row["facts"]))

    def test_without_pull_request_runs_the_default_branch_median_is_used_and_said(self):
        row = row_of(build(detect_json(), gh_json(None, default_median=900)))
        self.assertEqual((row["level"], row["rule"]), (1, "ci_speed.1"))
        self.assertIn("Default-branch median 15 min", row["summary"])

    def test_the_fallback_never_gives_level_3(self):
        row = row_of(build(detect_json(), gh_json(None, default_median=60)))
        self.assertEqual(row["level"], 2)

    def test_unknown_without_ghfacts(self):
        row = row_of(build(detect_json()))
        self.assertEqual((row["level"], row["status"], row["needs"]), (None, "unknown", "ghfacts pull request runs"))

    def test_unknown_with_ghfacts_but_no_run_time_at_all(self):
        row = row_of(build(detect_json(), gh_json(None, default_median=None)))
        self.assertEqual((row["level"], row["status"]), (None, "unknown"))

    def test_not_applicable_without_ci(self):
        row = row_of(build(detect_json(ci=False), gh_json(100, 100)))
        self.assertEqual((row["status"], row["rule"], row["level"]), ("not_applicable", "ci_speed.na", None))

    def test_the_same_inputs_give_the_same_bytes(self):
        det, gh = detect_json(), gh_json(1740, 5760, {"workflow": "CI", "job": "x", "duration_s": 1})
        self.assertEqual(json.dumps(build(det, gh), sort_keys=True), json.dumps(build(det, gh), sort_keys=True))


class LeverGaps(unittest.TestCase):
    SLOW = (2000, 3000)

    def gaps(self, det, gh=None, **kw):
        gh = gh or gh_json(*self.SLOW, **kw)
        return speed_gaps(build(det, gh))

    def test_serial_merge_fires_when_strict_without_a_merge_queue(self):
        det = detect_json(speed={"cache": [entry()], "cancel_in_progress": [entry()], "test_parallel": [entry()]})
        self.assertEqual(self.gaps(det, strict=True), ["ci_speed:.:serial-merge"])
        self.assertEqual(self.gaps(det, strict=True, queue=True), [])
        self.assertEqual(self.gaps(det, strict=False), [])

    def test_serial_merge_fires_even_at_level_3(self):
        det = detect_json()
        result = build(det, gh_json(300, 600, strict=True))
        self.assertEqual(row_of(result)["level"], 3)
        self.assertEqual(speed_gaps(result), ["ci_speed:.:serial-merge"])

    def test_serial_merge_has_double_priority_and_the_other_levers_do_not(self):
        result = build(detect_json(), gh_json(2000, 3000, strict=True))
        priority = {g["id"]: g["priority"] for g in result["gaps"] if g["dimension"] == "ci_speed"}
        self.assertEqual(priority["ci_speed:.:serial-merge"], 18.0)
        self.assertEqual(priority["ci_speed:.:no-cache"], 9.0)
        self.assertTrue(all(g["effort"] == "enforce" and g["layer"] == 6
                            for g in result["gaps"] if g["dimension"] == "ci_speed"))

    def test_serial_merge_is_not_a_gap_without_ci_flags_in_ghfacts(self):
        gh = gh_json(300, 600)
        del gh["branch_protection"]["strict_up_to_date"]
        self.assertEqual(speed_gaps(build(detect_json(), gh)), [])

    def test_no_lever_gaps_at_level_3(self):
        self.assertEqual(self.gaps(detect_json(), gh_json(300, 600)), [])

    def test_all_levers_appear_below_level_3_and_when_unknown(self):
        det = detect_json(subs=[project("a"), project("b")])
        expected = ["ci_speed:.:no-affected", "ci_speed:.:no-cache", "ci_speed:.:no-cancel",
                    "ci_speed:.:no-test-parallel"]
        self.assertEqual(self.gaps(det), expected)
        self.assertEqual(speed_gaps(build(det)), expected)

    def test_no_cache_fires_and_stops_with_a_cache_entry(self):
        self.assertIn("ci_speed:.:no-cache", self.gaps(detect_json()))
        self.assertNotIn("ci_speed:.:no-cache", self.gaps(detect_json(speed={"cache": [entry()]})))

    def test_no_cache_needs_something_to_install(self):
        det = detect_json(lockfiles=False, subs=[project(direct=0)])
        self.assertNotIn("ci_speed:.:no-cache", self.gaps(det))
        det = detect_json(lockfiles=False, subs=[project(direct=2)])
        self.assertIn("ci_speed:.:no-cache", self.gaps(det))

    def test_no_cache_needs_a_ci_file_that_runs_tests(self):
        self.assertNotIn("ci_speed:.:no-cache", self.gaps(detect_json(tests=False)))

    def test_no_cancel_fires_and_stops_with_a_cancel_entry(self):
        self.assertIn("ci_speed:.:no-cancel", self.gaps(detect_json()))
        self.assertNotIn("ci_speed:.:no-cancel", self.gaps(detect_json(speed={"cancel_in_progress": [entry()]})))

    def test_no_cancel_needs_a_workflow_that_runs_on_pull_requests(self):
        self.assertNotIn("ci_speed:.:no-cancel", self.gaps(detect_json(pr=False)))

    def test_no_affected_needs_two_projects_and_no_affected_entry(self):
        two = [project("a"), project("b")]
        self.assertNotIn("ci_speed:.:no-affected", self.gaps(detect_json()))
        self.assertIn("ci_speed:.:no-affected", self.gaps(detect_json(subs=two)))
        self.assertNotIn("ci_speed:.:no-affected", self.gaps(detect_json(subs=two, speed={"affected_only": [entry()]})))

    def test_workspace_members_count_as_projects(self):
        root = project()
        root["members"] = [{"path": "packages/a"}, {"path": "packages/b"}]
        self.assertIn("ci_speed:.:no-affected", self.gaps(detect_json(subs=[root])))

    def test_no_test_parallel_when_the_slowest_job_is_a_test_job(self):
        slowest = {"workflow": "CI", "job": "unit tests", "duration_s": 2000}
        self.assertIn("ci_speed:.:no-test-parallel", speed_gaps(build(detect_json(), gh_json(2000, 3000, slowest))))

    def sharded_setup(self, slowest_job, sharded_job, slowest_workflow="CI"):
        def job(name):
            return {"name": name, "pull_request": True, "rows": [test_row(name)]}
        det = detect_json(jobs=[job("slow"), job("other")],
                          speed={"shard": [{"line": 3, "evidence": "strategy.matrix", "job": sharded_job}]})
        slowest = {"workflow": slowest_workflow, "job": slowest_job, "duration_s": 2000}
        gh = gh_json(2000, 3000, slowest, workflows={"CI": {"path": ".github/workflows/ci.yml", "completed": 1,
                                                            "pass_rate": 1.0}})
        return build(det, gh)

    def test_an_unsharded_slowest_job_fires_although_another_job_has_a_matrix(self):
        result = self.sharded_setup("slow", "other")
        self.assertIn("ci_speed:.:no-test-parallel", speed_gaps(result))
        gap = [g for g in result["gaps"] if g["id"] == "ci_speed:.:no-test-parallel"][0]
        self.assertIn("Split the slowest job (slow) over several jobs", gap["what"])

    def test_a_sharded_slowest_job_gives_no_gap(self):
        self.assertNotIn("ci_speed:.:no-test-parallel", speed_gaps(self.sharded_setup("slow", "slow")))
        self.assertNotIn("ci_speed:.:no-test-parallel", speed_gaps(self.sharded_setup("slow (3.12)", "slow")))

    def test_an_in_machine_parallel_runner_does_not_count_as_sharding(self):
        det = detect_json(jobs=[{"name": "slow", "pull_request": True, "rows": [test_row("slow")]}],
                          speed={"test_parallel": [{"line": 3, "evidence": "pytest -n", "job": "slow"}]})
        slowest = {"workflow": "CI", "job": "slow", "duration_s": 2000}
        gh = gh_json(2000, 3000, slowest, workflows={"CI": {"path": ".github/workflows/ci.yml"}})
        self.assertIn("ci_speed:.:no-test-parallel", speed_gaps(build(det, gh)))

    def test_an_unmatched_slowest_job_falls_back_to_the_any_row_rule_and_says_so(self):
        result = self.sharded_setup("unit tests", "other", slowest_workflow="Unknown")
        gap = [g for g in result["gaps"] if g["id"] == "ci_speed:.:no-test-parallel"]
        self.assertEqual(gap, [])           # a shard entry exists somewhere: the fallback rule is satisfied
        det = detect_json()
        slowest = {"workflow": "Unknown", "job": "unit tests", "duration_s": 2000}
        gap = [g for g in build(det, gh_json(2000, 3000, slowest))["gaps"] if g["id"] == "ci_speed:.:no-test-parallel"][0]
        self.assertTrue(any("could not be matched" in f for f in gap["facts"]))

    def test_no_test_parallel_stops_with_a_parallel_entry(self):
        slowest = {"workflow": "CI", "job": "unit tests", "duration_s": 2000}
        det = detect_json(speed={"test_parallel": [entry()]})
        self.assertNotIn("ci_speed:.:no-test-parallel", speed_gaps(build(det, gh_json(2000, 3000, slowest))))

    def test_no_test_parallel_skips_a_slowest_job_that_is_not_a_test_job(self):
        slowest = {"workflow": "CI", "job": "build-docs", "duration_s": 2000}
        jobs = [{"name": "build-docs", "pull_request": True, "rows": []}]
        self.assertNotIn("ci_speed:.:no-test-parallel",
                         speed_gaps(build(detect_json(jobs=jobs), gh_json(2000, 3000, slowest))))

    def test_no_test_parallel_recognises_a_test_job_by_its_steps(self):
        slowest = {"workflow": "CI", "job": "checks (3.12)", "duration_s": 2000}
        jobs = [{"name": "checks", "pull_request": True, "rows": [test_row("checks")]}]
        self.assertIn("ci_speed:.:no-test-parallel",
                      speed_gaps(build(detect_json(jobs=jobs), gh_json(2000, 3000, slowest))))

    def test_an_unknown_slowest_job_uses_any_blocking_test_row(self):
        self.assertIn("ci_speed:.:no-test-parallel", self.gaps(detect_json()))
        self.assertNotIn("ci_speed:.:no-test-parallel", self.gaps(detect_json(tests=False)))

    def test_the_gap_texts_name_the_slowest_job(self):
        slowest = {"workflow": "CI", "job": "agentic-team", "duration_s": 2400}
        result = build(detect_json(), gh_json(2000, 3000, slowest))
        for gap in result["gaps"]:
            if gap["dimension"] == "ci_speed":
                self.assertIn("agentic-team", gap["what"], gap["id"])

    def test_a_detect_json_without_speed_facts_raises_no_detect_based_gap(self):
        det = detect_json()
        for f in det["ci"]["files"]:
            del f["speed"]
        self.assertEqual(self.gaps(det), [])


class MergeQueue(unittest.TestCase):
    def result(self, **kw):
        kw.setdefault("queue", True)
        return build(detect_json(), gh_json(300, 600, **kw))

    def test_throughput_at_no_failures_is_the_depth(self):
        row = row_of(self.result(pass_rate=1.0, depth=10))
        self.assertIn("queue merges 10.0 per CI run", row["summary"])
        self.assertTrue(any("E = 10.0" in f and "k = 10" in f and "p = 0.0" in f for f in row["facts"]))

    def test_throughput_at_ten_percent_failures_and_depth_10(self):
        row = row_of(self.result(pass_rate=0.9, depth=10))
        self.assertIn("queue merges 5.9 per CI run", row["summary"])
        self.assertTrue(any("E = 5.9" in f and "p = 0.1" in f for f in row["facts"]))

    def test_an_unknown_depth_is_assumed_to_be_5(self):
        row = row_of(self.result(pass_rate=1.0, depth=None))
        self.assertIn("queue merges 5.0 per CI run (depth 5 assumed)", row["summary"])
        self.assertTrue(any("k = 5 (assumed)" in f for f in row["facts"]))

    def test_an_unknown_pass_rate_gives_no_estimate(self):
        result = self.result(pass_rate=None, depth=10)
        self.assertNotIn("queue", row_of(result)["summary"])
        self.assertFalse(any("estimate" in f for f in row_of(result)["facts"]))
        self.assertNotIn("ci_speed:.:queue-failures", speed_gaps(result))

    def test_no_queue_no_estimate(self):
        row = row_of(self.result(queue=False, pass_rate=0.9))
        self.assertNotIn("queue", row["summary"])

    def test_the_summary_keeps_to_15_words(self):
        slowest = {"workflow": "CI", "job": "agentic-team", "duration_s": 2400}
        row = row_of(build(detect_json(), gh_json(1740, 5760, slowest, queue=True, pass_rate=0.9, depth=None)))
        self.assertLessEqual(len(row["summary"].split()), 15)
        self.assertIn("queue merges", row["summary"])

    def test_queue_failures_fires_at_a_failure_rate_of_a_tenth_but_not_below(self):
        self.assertNotIn("ci_speed:.:queue-failures", speed_gaps(self.result(pass_rate=0.91, depth=10)))
        self.assertIn("ci_speed:.:queue-failures", speed_gaps(self.result(pass_rate=0.9, depth=10)))

    def test_p_comes_from_the_merge_group_runs(self):
        result = self.result(pass_rate=1.0, group_rate=0.8, depth=10)
        self.assertIn("ci_speed:.:queue-failures", speed_gaps(result))
        gap = [g for g in result["gaps"] if g["id"] == "ci_speed:.:queue-failures"][0]
        self.assertIn("p=0.2", gap["what"])
        self.assertNotIn("default-branch", gap["what"])
        self.assertIn("(from merge_group runs)", " ".join(row_of(result)["facts"]))

    def test_good_merge_group_runs_override_a_failing_default_branch(self):
        self.assertNotIn("ci_speed:.:queue-failures", speed_gaps(self.result(pass_rate=0.5, group_rate=1.0, depth=10)))

    def test_without_merge_group_runs_p_falls_back_to_the_default_branch_and_says_so(self):
        result = self.result(pass_rate=0.8, depth=10)
        gap = [g for g in result["gaps"] if g["id"] == "ci_speed:.:queue-failures"][0]
        self.assertIn("default-branch runs", gap["what"])
        result = self.result(pass_rate=0.8, depth=10, group_rate=None)
        result["merge_group"] = None
        self.assertIn("(from default-branch runs)", " ".join(row_of(result)["facts"]))

    def test_queue_failures_needs_a_queue(self):
        self.assertNotIn("ci_speed:.:queue-failures", speed_gaps(self.result(queue=False, pass_rate=0.5)))

    def test_queue_failures_text_and_fields(self):
        workflows = {"CI": {"completed": 20, "pass_rate": 0.8}, "Lint": {"completed": 20, "pass_rate": 1.0},
                     "Idle": {"completed": 0, "pass_rate": None}}
        result = self.result(pass_rate=0.9, depth=10, workflows=workflows)
        gap = [g for g in result["gaps"] if g["id"] == "ci_speed:.:queue-failures"][0]
        self.assertEqual((gap["effort"], gap["layer"], gap["priority"]), ("add", 6, 6.0))
        for part in ("p=0.1", "depth 10", "5.9 pull requests merge per CI cycle instead of 10",
                     "start with the workflow CI", "flaky or failing tests"):
            self.assertIn(part, gap["what"])

    def test_queue_failures_fires_at_level_3(self):
        result = self.result(pass_rate=0.9, depth=10)
        self.assertEqual(row_of(result)["level"], 3)
        self.assertIn("ci_speed:.:queue-failures", speed_gaps(result))

    def test_serial_merge_text_names_the_parallel_queue(self):
        gap = [g for g in build(detect_json(), gh_json(300, 600, strict=True))["gaps"]
               if g["id"] == "ci_speed:.:serial-merge"][0]
        self.assertIn("merges are serial", gap["what"])
        self.assertIn("each one waits a full CI run", gap["what"])
        self.assertIn("in parallel on top of each other", gap["what"])
        self.assertIn("up to 5 merges per CI run", gap["what"])


# --------------------------------------------------------------------------
# render.py
# --------------------------------------------------------------------------

class Render(unittest.TestCase):
    def report(self, det, gh):
        result = build(det, gh)
        findings = {"schema": 2, "repo": "demo", "stamp": "2026-11-10T0930", "headline": "h", "score": "s.json",
                    "recommendations": [], "not_checked": []}
        return render.render(findings, result)

    def test_the_ci_speed_row_is_in_the_layer_6_table(self):
        slowest = {"workflow": "CI", "job": "agentic-team", "duration_s": 2400}
        report = self.report(detect_json(), gh_json(1740, 5760, slowest))
        layer6 = report.split("### Layer 6: Feedback loop")[1].split("### Layer 7")[0]
        self.assertIn("| CI speed | 1 present | Median 29 min, p90 96 min; slowest job agentic-team (40 min). |", layer6)

    def test_an_unknown_row_says_what_it_needs(self):
        self.assertIn("| CI speed | unknown (needs: ghfacts pull request runs) |", self.report(detect_json(), None))


if __name__ == "__main__":
    unittest.main()
