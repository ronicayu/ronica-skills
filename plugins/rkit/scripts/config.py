#!/usr/bin/env python3
"""Read the Agentic Team project config.

Usage:
    config.py [--root DIR] get <dotted.key> [--json]
    config.py [--root DIR] show [--json | --details]
    config.py [--root DIR] set < change.json
    config.py [--root DIR] check
    config.py [--root DIR] model <tier|override key>
    config.py [--root DIR] hold-rate [--last 200]

Merges <root>/.rkit.toml with the optional, gitignored
<root>/.rkit.local.toml (local keys win; local lists replace tracked
lists), fills in defaults from SCHEMA, and validates the result. A value of
kind "choice:a,b" must be one of the listed strings. `check` reads no git
state and makes no network call; run.py detects the code host from [merge].

    get     print one value: a scalar plainly, a table or list as JSON
    show    print the merged config with defaults, as TOML-like text or JSON; --details prints JSON for the Taskgraph app:
            each key with its value (secrets hidden), the file that sets it and its meaning, and the problems of the config
    set     change one key of config_edit.EDITABLE in the local file, for the Taskgraph app. stdin: {"version": 1, "section", "key",
            "was": <the value that the caller saw>, "value"}, or "reset": true instead of "value" to take the local value out. stdout:
            {"state", "message"}; exit 0 `saved`, 2 `refused`, 3 `changed` (the value is no longer `was`)
    check   list every problem, or print `ok`
    model   resolve a tier or a models.overrides key to
            {"model": ..., "effort": ...}
    hold-rate
            replay [merge_rules], also when it is off, over the last commits of the target branch: how many of them
            would have waited for the owner, by rule, and how many edit existing tests and would have needed a
            verifier. It reads the clone as it is: it fetches and writes nothing

When the .taskgraph.toml that tg finds maps taskgraph.project to the GitHub
backend, `check` warns (exit 0) for each run-time meta key of RUNTIME_META that
is in neither meta.local nor meta.deferred of that project, and for each result
kind of LOCAL_RESULT_KINDS that is not in its results.local, and when `revise` is in
its results.local (it must stay remote).

Exit 0 OK, 2 config problem, 1 unexpected error. `get` and `model` refuse to
answer while `check` reports problems.

[messaging] sets how the Manager and a worker message each other: the asks per
attempt, the minutes before an unanswered ask is due and before an unacked
message counts as undelivered, and the seconds between two reads of Taskgraph in `run.py wait`.

[brief] caps the reports that a brief carries (the previous attempt, the upstream
reports, the worker report in a verify brief): the UTF-8 bytes of one report and of
all of them in one brief.

[rounds] sets the policy of `run.py round`: the rounds a task may have without
--attempt, and whether a round's PASS always goes to a verifier.

[view] is for the Taskgraph page: the address that a decision notice links to (`page_url`), and regular
expressions (`redact`) that `run.py session` hides in the transcript tails it shows.

[verify] sets, besides the default verify kind, the revisions of #127 (`run.py
revise`): how many revisions one attempt may have (0 turns them off), how long
the worker and the verifier stay idle for one, where the verifier runs ("task":
the task worktree, read only; "own": a folder of its own), and how long `verify`
waits for the worker's turn to end before it uses a folder of its own.

Python callers (run.py) may import load(root), problems(config),
resolve_model(config, name).
"""

import argparse
import datetime
import difflib
import json
import os
import re
import subprocess
import sys
import tempfile

try:
    import tomllib
except ImportError:  # Python < 3.11
    print("config.py: needs Python 3.11 or later. Run scripts/python-path.sh to find one, "
          "or set AGENTIC_TEAM_PYTHON to its path.", file=sys.stderr)
    sys.exit(2)

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import merge_rules  # noqa: E402
import names  # noqa: E402
from vocabulary import APPROVAL_LEVELS, VERIFY_KINDS  # noqa: E402

PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRACKED = names.NEW["config"]
GIT_NEEDED = (2, 38)
LOCAL = names.NEW["local"]
TODO = "TODO"
TIERS = ("mechanical", "implementation", "judgement", "verifier")
MODEL_KINDS = ("model", "model?")
RULES = "workflow_rule"  # an optional array of tables, `[[workflow_rule]]`: the hard rules of the workflows; not in SCHEMA
RULE_KEYS = ("name", "match_paths", "match_area", "require_stage", "approval", "risk", "on_timeout")
RISK_LEVELS = ("low", "medium", "high")
ON_TIMEOUT = ("approve", "hold")
REMOVED_PROFILES = ("remove [profiles] from {source}: one Manager runs all sessions under its own account (0.50.0)")
REMOVED_LESSONS = ("remove [lessons] from {source}: a new [report] check blocks at once; the retro playbook replaces the lessons table (0.55.0)")
REMOVED_LESSONS_DAYS = ("remove lessons_days from [maintenance] in {source}: the operator asks for a retro (0.55.0)")
REMOVED_PROFILE_KEY = ("remove profile from {where} in {source}: one Manager runs all sessions under its own account (0.50.0)")
REMOVED_DOORBELL = ("remove doorbell from [messaging] in {source}: a doorbell is always a socket post first, then stop plus resume (0.55.0)")

# [scope] adjacent: the kinds of change outside a task's SCOPE that a worker may make without reporting BLOCKED.
# The worker brief and the verifier brief name the kinds that the project allows.
ADJACENT_KINDS = {
    "lower-ratchet": "only lower a baseline, ratchet or allow-list count; never raise it and never add an entry",
    "stale-exemption": "delete an exemption or baseline row that a scanner run in this attempt proves stale",
    "own-lint": "fix lint or format errors that this attempt's change caused in files outside SCOPE",
    "own-dependents": "change a caller, test, fixture, generated file, doc or API sample of the code that this attempt "
                      "changes, as far as an ACCEPTANCE line, a VERIFY command or a gate that the brief names needs it",
    "own-registry": "add the entry that a check requires for a file this attempt adds, in a table that must list every "
                    "file; never an exemption, a baseline row or an allow-list entry",
    "convention-place": "put new code in the file where the repository's conventions place it, for example a schema "
                        "file or a facade, when that file is outside SCOPE",
    "moved-path": "change the code that a SCOPE path meant, when that path does not exist at the base and `git grep` "
                  "finds that code in exactly one other place",
}

# Ignored paths that run.py may delete with a merged worktree: dependencies, environments, caches, build output
# and operating-system files that a command rebuilds. Nothing that can be data (an .env file, logs, a database).
# [merge] disposable adds patterns; an entry "!<pattern>" there turns off one of these.
DISPOSABLE_DEFAULT = (
    # dependencies
    "node_modules/", "bower_components/", ".pnpm-store/",
    # Python environments, caches and build output
    ".venv/", "venv/", ".tox/", ".nox/", "__pycache__/", "*.pyc", "*.pyo", ".pytest_cache/", ".mypy_cache/",
    ".ruff_cache/", ".hypothesis/", ".coverage", ".coverage.*", "htmlcov/", "*.egg-info/", ".eggs/",
    # JavaScript caches and build output
    ".next/", "next-env.d.ts", ".nuxt/", ".svelte-kit/", ".turbo/", ".parcel-cache/", ".eslintcache",
    "*.tsbuildinfo", "coverage/",
    # other build output and caches
    ".cache/", "dist/", "build/", "target/", ".gradle/",
    # operating system files
    ".DS_Store", "Thumbs.db",
    # the session report files of rkit (each report is in Taskgraph), and the scratch folder of a session
    ".rkit/", ".rkit-scratch/", ".agentic-team/", ".agentic-team-scratch/",
)


# A prefix that makes `<prefix><id>-<attempt>` a valid branch name (git check-ref-format --branch), kept simple: ASCII
# letters, digits, `.`, `_`, `-` and `/`, no leading `-`, `.` or `/`, and an end of `-` or `/`.
REF_PREFIX = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._/-]*[-/]")
BRANCH_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]*")

TASKGRAPH_TOML = ".taskgraph.toml"
# The meta keys that run.py writes as run-time state, by their class on the Taskgraph GitHub backend: "local" stays in
# this machine's cache and is never sent, "deferred" is sent with the next write to the issue. Every other key that
# run.py writes stays on the issue. docs/reference.md prints the class of every key from this table, and a test checks
# that reference_data.META_WHY lists each key.
RUNTIME_META = {
    "local": ("sessions", "session", "cleanup_kept", "host_rebase", "mailbox", "mailbox_ids"),
    "deferred": ("tokens", "model", "started_at"),
}
LOCAL_RESULT_KINDS = ("ack", "steer", "check")  # the recommended [projects."<name>".results] local list (#133)


def system_timezone():
    try:
        target = os.path.realpath("/etc/localtime")
        if "zoneinfo/" in target:
            name = target.split("zoneinfo/", 1)[1]
            ZoneInfo(name)
            return name
    except (OSError, ValueError, ZoneInfoNotFoundError):
        pass
    return "UTC"


NOTIFY_EVENTS = ("decision", "abandon", "push-failed", "pr-closed", "all-done", "blocked")  # the default of notifications.events
NOTIFY_OPTIONAL = ("workflow-pick", "workflow-cancelled")  # valid in notifications.events, not in its default: one notice for each unsure pick or rule change, and one for each cancelled workflow instance

# Every project setting: section -> key -> (type, default). Merge,
# validation, defaults, and `show` all read this table; add new keys here.
# A default of None means "unset"; callables are evaluated at load time.
# A type "choice:a,b" holds one of the listed strings.
# A type "patterns" is a list of path patterns; pattern_problems checks each one.
SCHEMA: dict[str, dict[str, tuple[str, object]]] = {
    "taskgraph": {"project": ("str", "")},
    "constraints": {"forbidden": ("list", [])},
    "autonomy": {
        "grant": ("str", ""),
        "always_pause": ("list", []),
    },
    "sessions": {
        "max_parallel": ("posint", 2),
        "permission_mode": ("nonempty", "auto"),
        "timezone": ("timezone", system_timezone),
        "timezone_label": ("str", ""),
    },
    "models": {
        "mechanical": ("model", {"model": "haiku", "effort": None}),
        "implementation": ("model", {"model": "sonnet", "effort": "high"}),
        "judgement": ("model", {"model": "opus", "effort": None}),
        "verifier": ("model?", None),
        "verifier_by_tier": ("tiermap", {}),
        "overrides": ("overrides", {}),
    },
    "merge": {
        "mode": ("choice:local,pr", "local"),
        "host": ("choice:auto,github,gitlab", "auto"),
        "remote": ("nonempty", "origin"),
        "branch": ("branchpattern", "task-{id}"),
        "base": ("str", ""),
        "method": ("choice:merge,squash,rebase", "merge"),
        "catch_up": ("choice:host,local", "host"),
        "after_rebase": ("str", ""),
        "draft": ("bool", False),
        "neutral_requests": ("bool", False),
        "remove_worktrees": ("bool", True),
        "disposable": ("patterns", []),
    },
    "merge_rules": {
        "enabled": ("bool", False),
        "hold_paths": ("list", merge_rules.HOLD_PATHS),
        "max_files": ("nonneg", 0),
        "max_lines": ("nonneg", 0),
        "test_globs": ("list", merge_rules.TEST_GLOBS),
    },
    "verify": {
        "kind": ("choice:code,schema,design-doc", "code"),
        "revisions_per_attempt": ("nonneg", 2),
        "keep_sessions_minutes": ("posint", 60),
        "seat": ("choice:task,own", "task"),
        "seat_wait_minutes": ("posint", 5),
        "ci_ref_prefix": ("refprefix", "ci-"),
    },
    "roles": {"default": ("str", "")},
    "workflow_policy": {
        "enabled": ("bool", False),
        "design_dir": ("str", "docs/design"),
        "manager_due_hours": ("posint", 2),
        "human_due_hours": ("posint", 48),
        "approval_floor": ("floormap", {}),
        "when_unsure": ("choice:lighter,heavier,figure-it-out", "lighter"),
        "max_adjustments": ("nonneg", 2),
        "max_replacements": ("nonneg", 1),
    },
    "scope": {"adjacent": ("adjacent", ["own-dependents"])},
    "report": {
        "require_ran": ("ranmap", {}),
        "checks": ("cmdlist", []),
        "checks_by_kind": ("cmdmap", {}),
        "check_timeout_seconds": ("posint", 600),
        "summary_lang": ("choice:en,zh", "en"),
    },
    "messaging": {
        "asks_per_attempt": ("nonneg", 3),
        "ask_due_minutes": ("posint", 60),
        "pending_minutes": ("posint", 10),
        "tg_poll_seconds": ("posint", 5),
    },
    "brief": {
        "carried_report_bytes": ("posint", 3000),
        "carried_total_bytes": ("posint", 12000),
    },
    "notifications": {
        "skill": ("str", ""),
        "events": ("events", list(NOTIFY_EVENTS)),
        "digest": ("choice:off,daily", "off"),
    },
    "hooks": {
        "enabled": ("bool", False),
        "layered": ("bool", True),
        "compact_pins": ("bool", True),
        "summarize_fallback": ("bool", False),
        "passthrough_chars": ("posint", 20000),
        "large_chars": ("posint", 100000),
        "summarize_seconds": ("posint", 30),
        "commands": ("commands", ["make test*", "pytest", "python* -m pytest*", "uv run pytest", "vitest", "npx vitest",
                                  "pnpm test*", "playwright", "npx playwright", "gh run view --log", "gh run view --log-failed",
                                  "docker logs"]),
    },
    "rounds": {
        "cap": ("posint", 3),
        "verify": ("choice:always,by-risk", "always"),
    },
    "view": {
        "page_url": ("str", ""),
        "redact": ("regexes", []),
    },
    "advisor": {
        "mode": ("choice:off,builtin,agent", "off"),
        "model": ("nonempty", "opus"),
    },
    "compat": {"external_users": ("bool", False)},
    "maintenance": {
        "verify_skill_days": ("nonneg", 30),
    },
}

TYPE_NAMES = {
    "str": "a string",
    "nonempty": "a non-empty string",
    "refprefix": "a branch name prefix that ends with - or /",
    "branchpattern": "a branch name pattern with {id}, {slug} or both, and optionally {type}",
    "list": "a list of strings",
    "patterns": "a list of path patterns",
    "regexes": "a list of regular expressions",
    "commands": "a list of command prefixes or globs, none empty",
    "adjacent": "a list of adjacent-change kinds",
    "events": "a list of notification events: " + ", ".join(f'"{e}"' for e in NOTIFY_EVENTS + NOTIFY_OPTIONAL),
    "ranmap": 'a table of verify kind = list of line prefixes, for example { "code" = ["reuse:"] }',
    "cmdlist": "a list of non-empty one-line shell commands",
    "cmdmap": 'a table of verify kind = list of shell commands, for example { "design-doc" = ["python docs/check_refs.py"] }',
    "floormap": 'a table of verify kind = "auto", "manager" or "human", for example { schema = "manager" }',
    "tiermap": 'a table of tier or models.overrides key = model, for example { implementation = "sonnet" }',
    "posint": "a positive integer",
    "nonneg": "an integer that is 0 or more",
    "bool": "true or false",
    "timezone": "an IANA time zone name",
    "model": 'a model id or { model = "...", effort = "..." }',
    "model?": 'a model id or { model = "...", effort = "..." }',
    "overrides": 'a table of "work type" = model',
}



def type_name(kind):
    if kind.startswith("choice:"):
        return "one of " + ", ".join(f'"{c}"' for c in kind[7:].split(","))
    return TYPE_NAMES[kind]


# What each key means, as `docs/reference.md` prints it. A link is relative to `docs/`.
DESCRIPTIONS: dict[str, dict[str, str]] = {
    "taskgraph": {
        "project": "Taskgraph project name (`tg projects` lists them). Required: `config.py check` fails while it is empty.",
    },
    "constraints": {
        "forbidden": ("One rule per item; they become FORBIDDEN in every brief. The template sets `[\"TODO\"]` until someone "
         "confirms the list, even if it ends up empty."),
    },
    "autonomy": {
        "grant": "Decisions and actions the Manager may take without asking. `\"\"` means no standing grant.",
        "always_pause": "Decisions that always need the operator, even under the grant.",
    },
    "sessions": {
        "max_parallel": ("Cap on in-flight sessions, workers and verifiers. Start with 1 or 2. The Manager refills as sessions "
         "finish."),
        "permission_mode": "`--permission-mode` for worker sessions.",
        "timezone": ("IANA zone name, for example `\"Asia/Singapore\"`. Used for the times that `status` shows and the TIMEZONE of "
         "the brief. `run.py` records its own times (`started_at`, `merged_at`, `Stopped:`) in UTC, ISO 8601, as "
         "`2026-11-17T09:05:00Z`; `status` reads an older local string (`2026-11-17 17:05 SGT`) too and shows it as "
         "it is."),
        "timezone_label": "Label written after times, for example `\"SGT\"`. Set it when the derived label is an offset such as `+08`.",
    },
    "models": {
        "mechanical": ("Sweeps, counts, diffs, summaries. Use an alias: an older pinned id such as `claude-haiku-4-5-20251001` "
         "drops out of `auto` mode in a `--bg` worker and waits on a permission prompt."),
        "implementation": "Well-scoped build or edit work with a known answer shape.",
        "judgement": "Judgement, review, prose readers rely on, long unattended runs.",
        "verifier": ("Verification sessions. Unset means a different model from the worker's: `opus`, or `sonnet` if the worker "
         "ran on `opus`."),
        "verifier_by_tier": ("`[models.verifier_by_tier]` maps a tier (`mechanical`, `implementation`, `judgement`) or a "
         "`[models.overrides]` key to the verifier model of a task on that tier: a model id or a table with `effort`, "
         "as for a tier. See [Verifier model per tier](configuration.md#verifier-model-per-tier). "
         "Empty: `verifier` decides, as before."),
        "overrides": ("`[models.overrides]` maps a work type to a model, for example `\"data migration\" = { model = \"opus\", effort "
         "= \"high\" }`. Matched case-insensitively before the tiers. A task's `tier` meta may name an override key."),
    },
    "merge": {
        "mode": ("`local`: `close` merges into the main checkout under a `MERGE:` line, as before. `pr`: `close` pushes the "
         "task branch and opens a pull or merge request; `record` merges it under a `MERGE:` line when the host "
         "reports it clean, and records merges done by anyone from the request state. Setting `pr` is the operator's "
         "standing permission to push task branches and open requests. Merging still needs the `MERGE:` line."),
        "host": ("Which CLI speaks to the host: `gh` or `glab`. `auto` reads the `remote` URL: a host name of `github.com` "
         "means GitHub, a host name that contains `gitlab` means GitLab. A self-managed GitLab on another host name "
         "needs `host = \"gitlab\"`. Only read in `pr` mode."),
        "remote": "The git remote the host is reached through.",
        "branch": ("The pattern of the remote branch that `close` pushes and opens the request from, in `pr` mode. `{id}` is "
         "the task id; `{slug}` is the task's meta `slug`, else its title, as a slug (lowercase ASCII letters and digits, at most 40 "
         "characters: every other run of characters becomes one `-`, so non-ASCII letters drop out; an empty slug is `task`); "
         "at least one of the two must appear, and they may not touch. `{type}` is the task's meta `branch_type`, else `change`. Without `{id}` a title with no ASCII letter or digit "
         "gets `change-<6 hex digits of the title>`, and two tasks with one slug share a name: the second push is refused "
         "while the first branch exists. Example: `\"feat/{id}-{slug}\"` gives `feat/12-fix-login-timeout`. A task keeps the branch its "
         "request was opened from. Before it changes anything, `close` refuses a name that git does not take, the target branch or a path above or "
         "below it, or a name inside `[verify] ci_ref_prefix`. "
         "The local worktree branch keeps its name."),
        "base": ("The branch requests target. `\"\"` means the host's default branch, asked once per `run.py` command. A task "
         "launched with `--base <branch>` targets that branch instead (meta `target`)."),
        "method": ("How `record` merges. GitHub: `gh pr merge --merge|--squash|--rebase`. GitLab: the project's merge method "
         "setting decides between merge commit, rebase and fast-forward; `squash` adds `squash=true`, the other two "
         "values add nothing."),
        "catch_up": ("How `close` catches up a request that is behind its target, in `pr` mode. `host`: it asks the host to "
         "rebase the request (GitHub `gh pr update-branch --rebase`, GitLab `PUT merge_requests/<iid>/rebase`) and "
         "pushes nothing; a host that cannot rebase or refuses this user falls back to `local`. `local`: it rebases "
         "the branch in its idle worktree and pushes it under the lease."),
        "after_rebase": ("A shell command that checks the tree after every rebase that `run.py` does, takes from the host, or accepts "
         "from someone else, and on a rebase onto a newer target that `close` is about to push (the result of a "
         "rebase round or of a rebase by hand). Empty means no check. It runs in its own process group with a "
         "10-minute timeout; an event keeps the last 5 lines of its output. A timeout, and a problem on this machine "
         "(a temporary worktree that cannot be made), are not a failure: nothing is accepted, pushed or started, a "
         "line says the check could not run, and the result is not kept. A pass or a failure is kept per (head, "
         "target, command) in `.rkit/after-rebase-cache.json`, so `record` runs the command once for each "
         "head. A non-zero exit counts as a conflict: `run.py round <id> rebase` starts a round when the merge of the "
         "head into the target passes `git merge-tree` but fails the check (the check runs in a temporary worktree of "
         "that merge); a local catch-up rebase (`catch_up = \"local\"`) runs it in the task worktree and, on a failure, "
         "puts the old head back and prints `conflict`; a rebase taken from the host or from someone else (#138) runs "
         "it in a temporary detached worktree of the new head under `.claude/worktrees/after-rebase-<id>`, which "
         "`run.py` always removes, and on a failure `pushed` stays and `conflict` is printed. Example: `after_rebase "
         "= 'test \"$(alembic heads | wc -l)\" -eq 1'` fails a rebase that leaves two Alembic heads."),
        "draft": ("`true` opens each request as a draft (GitHub `gh pr create --draft`, GitLab a `Draft: ` title), so it "
         "starts no full CI run until someone marks it ready; `record` reports `pr-draft` until it is. `false`: the "
         "request opens ready."),
        "neutral_requests": ("`true` keeps the names rkit, agentic-team and Taskgraph out of what `run.py` writes on a request: the "
         "description, the verdict comment (no result or decision ids, no next "
         "command), the title (no `(task #<id>)`) and the hold label (`needs-owner-approval`). The id stays in the hidden "
         "first line only (`<!-- verdict id=<id> -->`). The comment says `Status: closed.` or `Status: open.`, and rkit's folders are taken out of the paths in its evidence. WIP commits, a local merge commit (`Merge: <title>`) and the worker's brief name no task either; `check-report` and every push of `run.py` refuse a commit message that names rkit, agentic-team, Taskgraph or a numbered task; and the default `branch` becomes `{type}/{slug}`. The task title, the task text and the evidence that a session "
         "wrote are posted as they are. Change it while no request is open: an open request keeps its old comment and "
         "label beside the new ones."),
        "remove_worktrees": ("`true`: after a merge, `run.py` removes the task's worktrees and sessions when they are safe to remove (no "
         "live session or container uses them, a clean tree whose ignored files are all disposable, a `HEAD` "
         "that is merged or that a branch holds); see the cleanup in [Lifecycle](lifecycle.md#verdict-and-close). `false`: it removes nothing, and prints `kept <folder>: "
         "merge.remove_worktrees is false` once, at the merge."),
        "disposable": ("Ignored paths that `run.py` may delete with a merged worktree, added to the default list. An entry "
         "`\"!<pattern>\"` turns off one default pattern. See [Disposable "
         "patterns](configuration.md#disposable-patterns)."),
    },
    "merge_rules": {
        "enabled": ("`true` turns the fixed merge rules on. A change to a hold path or over a limit is held: nothing merges it until "
                    "the owner approves that diff. A change that edits existing tests needs a verifier. See [Merge rules](merge.md#merge-rules)."),
        "hold_paths": ("Globs of paths that only the owner may change. `**/` is any folders, `*` stays in one name. A rename "
                       "counts by its old and its new path. A list here replaces the default list, so repeat the entries you keep."),
        "max_files": "A diff that changes more files than this is held. `0` turns the limit off.",
        "max_lines": "A diff that adds and deletes more lines than this is held. `0` turns the limit off.",
        "test_globs": ("Globs of test files. A change that removes lines from an existing one, deletes it or adds a line that "
                       "skips a test needs a verifier's verdict, whatever the risk of the task. So does new or changed test configuration "
                       "(`conftest.py`, `pytest.ini`, `tox.ini`, `jest`, `vitest` and `playwright` config files), whatever this "
                       "list says. A list here replaces the default list."),
    },
    "verify": {
        "kind": "The verify kind of a task without a `verify_kind` meta. See [Task metadata](reference.md#task-metadata).",
        "revisions_per_attempt": ("The revisions (`run.py revise`) one attempt may have. `0` turns revisions off: the lifecycle of 0.23.0. The "
         "task's plan key `revisions` overrides it. See [Revisions](lifecycle.md#revisions-fix-in-place)."),
        "keep_sessions_minutes": ("How long the worker and the verifier stay idle after their newest row of the revision, waiting for a "
         "revision; then `record` stops them."),
        "seat": ("Where the verifier runs: `\"task\"`, the task worktree, read only, after the worker's turn; `\"own\"`, a "
         "`verify-<id>-<n>` folder, as before 0.24.0."),
        "seat_wait_minutes": ("How long after a worker's report `verify` waits for a worker that is still busy (it refuses and names it) "
         "before the verifier gets a folder of its own. In a revision, a new verifier then replaces the kept one."),
        "ci_ref_prefix": ("The prefix of the scratch branch that `verify --ci-ref` pushes: `<prefix><id>-<attempt>`. ASCII letters, "
         "digits, `.`, `_`, `-` and `/`; no leading `-`, `.` or `/`, no `..` or `//`; it ends with `-` or `/`. Pick "
         "one that the push filter of your CI workflow matches."),
    },
    "roles": {
        "default": ("The role of a task with no `role` meta: `\"architect\"`, `\"software-engineer\"`, or a project role. `\"\"` means "
         "no role. A name that has no role file makes `launch`, `adopt` and `verify` refuse. See "
         "[Roles](roles-and-briefs.md#roles)."),
    },
    "workflow_policy": {
        "enabled": ("`true` turns workflows on: `config.py check` then validates the workflow files and the stage library, and "
         "a broken file is reported like a broken role file. `false` (the default) leaves workflows off. See "
         "[Workflows](roles-and-briefs.md#workflows)."),
        "design_dir": ("The folder of design documents: the `{design_dir}` in the scope template of a stage type of the stage library "
         "(`stages.toml`). A path relative to the repository root, without a trailing `/`."),
        "manager_due_hours": ("Hours after a stage merges until the decision of its `manager` approval is due. At the due time `record` "
         "approves it by default. See [Workflows](roles-and-briefs.md#workflows)."),
        "human_due_hours": ("Hours after a stage merges until the decision of its `human` approval is due. At the due time `record` "
         "applies the default (approve), unless the rule that raised the approval sets `on_timeout = \"hold\"`."),
        "approval_floor": ("The lowest approval of a stage by its verify kind, for example `{ schema = \"manager\" }`: a stage whose "
         "verify kind is `schema` then needs at least a `manager` approval. The approval of a stage is the highest of its workflow "
         "value, the `approval` of a matching `[[workflow_rule]]` and this floor."),
        "when_unsure": ("What `add --pick` does when the two answers do not agree on one workflow. `\"lighter\"` (the default): two different "
         "names take the one with fewer required stages, a name with `unsure` takes the name, and two `unsure` take `figure-it-out`. "
         "`\"heavier\"`: two different names take the heavier one, and two `unsure` take the heaviest. `\"figure-it-out\"`: every row "
         "that has an `unsure` or a disagreement takes `figure-it-out`. The Manager never asks the owner; the choice is in the "
         "`workflow_record` and in the status report. See [Workflows](roles-and-briefs.md#workflows)."),
        "max_adjustments": ("The most escalations plus downgrades (`run.py stage <instance> escalate` and `downgrade`) one workflow "
         "instance may have. The owner's `rechoose` does not count. Past the limit the command is refused and the Manager puts "
         "the need in its report; it never asks the owner. See [Workflows](roles-and-briefs.md#workflows)."),
        "max_replacements": ("The most times one stage may be replaced after it was abandoned (`run.py stage <instance> replace`). "
         "See [Workflows](roles-and-briefs.md#workflows)."),
    },
    "scope": {
        "adjacent": ("Kinds of change outside a task's SCOPE that a worker may make without `BLOCKED`. `\"lower-ratchet\"`: only "
         "lower a baseline, ratchet or allow-list count (never raise it, never add an entry). `\"stale-exemption\"`: "
         "delete an exemption or baseline row that a scanner run in this attempt proves stale. `\"own-lint\"`: fix lint "
         "or format errors that this attempt's change caused in files outside SCOPE. `\"own-dependents\"`: change a "
         "caller, test, fixture, generated file, doc or API sample of the code that this attempt changes, as far as "
         "an ACCEPTANCE line, a VERIFY command or a gate that the brief names needs it. `\"own-registry\"`: add the "
         "entry that a check requires for a file this attempt adds, in a table that must list every file (never an "
         "exemption, a baseline row or an allow-list entry). `\"convention-place\"`: put new code in the file where the "
         "repository's conventions place it, for example a schema file or a facade, when that file is outside SCOPE. "
         "`\"moved-path\"`: change the code that a SCOPE path meant, when that path does not exist at the base and `git "
         "grep` finds that code in exactly one other place. When set, the worker brief's SCOPE gains one line that "
         "names the kinds, and the worker lists each such change under `Deviations:` as `adjacent: <kind>: <path>`. "
         "The verifier brief names the same kinds and checks each `adjacent:` line. `[]` allows none."),
    },
    "report": {
        "require_ran": ("The line prefixes that a worker `PASS` report needs under `Ran:`, by verify kind (`code`, `schema`, "
         "`design-doc`): `require_ran = { \"code\" = [\"reuse:\", \"mutation:\"], \"design-doc\" = [\"self-check:\"] }`. The "
         "worker brief's `check-report` command carries one `--require-ran <prefix>` for each prefix of the task's "
         "verify kind, and refuses a `PASS` report that has no `Ran:` line starting with one of them, naming the "
         "missing prefixes. Empty: no check, as before. A key that is not a verify kind is a config error."),
        "checks": ("Project commands that the worker's `check-report` runs before it accepts a `PASS`, for every verify kind. "
         "See [Report checks](operations.md#report-checks)."),
        "checks_by_kind": ("The same, for one verify kind (`code`, `schema`, `design-doc`); they run after `checks`: "
         "`[report.checks_by_kind]` `design-doc = [\"python docs/models/check_refs.py\"]`. A key that is not a verify "
         "kind is a config error."),
        "check_timeout_seconds": "The time that each check may take. A command must be one line: a command with a newline is a config error.",
        "summary_lang": ("The language that the worker and the verifier write their `Summary:` line in (the brief says so in "
         "English). Project code and every runtime file stay English. See [Issue comment "
         "summaries](github-backend.md#issue-comment-summaries)."),
    },
    "messaging": {
        "asks_per_attempt": ("How many asks a worker may file in one attempt. `0` forbids asks. A task's `asks` meta overrides it; the "
         "`mechanical` tier defaults to `0`."),
        "ask_due_minutes": ("An ask with no answer after this long prints `ask-due` at each `record`, with the hint `run.py answer <id> "
         "--default`."),
        "pending_minutes": ("A message that was posted to a socket and has no ack after this long is delivered once more, by "
         "stopping and resuming the session when the worker is not busy. `steer-pending` is printed when a message has "
         "no ack this long after a resume, or a busy worker has not received or acked it after this long."),
        "tg_poll_seconds": "The default of `run.py wait --tg-interval`.",
    },
    "brief": {
        "carried_report_bytes": ("The most UTF-8 bytes of one carried report (the previous attempt, an upstream dependency, the worker report "
         "in a verify brief) in a brief. A report over it is cut at a line boundary and ends with a line that names "
         "its result id and the command that prints it."),
        "carried_total_bytes": ("The most UTF-8 bytes of all carried reports of one brief together. It must be at least "
         "`carried_report_bytes`."),
    },
    "notifications": {
        "skill": ("Skill for operator messages, for example `\"telegram-send:telegram-send\"`. With `\"\"`, the Manager reports "
         "only in the conversation."),
        "events": "The events that queue a notice (see [Notifications](operations.md#notifications)). `[]` queues none.",
        "digest": "`\"daily\"`: `run.py notify-queue --digest` prints one digest a day: merged, in flight, decisions waiting.",
    },
    "hooks": {
        "enabled": "The master switch. With `false`, nothing here has an effect and the launch line is as in 0.28.2.",
        "layered": "When enabled: reduce the output of the commands in `commands`.",
        "compact_pins": "When enabled: keep the task's essentials through a compaction.",
        "summarize_fallback": ("When enabled: when a failed command's output is above `large_chars` and no extraction rule matched, ask "
         "Haiku (`claude -p --model haiku`) for a summary. It takes 7 to 12 seconds a call and uses the subscription."),
        "passthrough_chars": "Output below this size is left unchanged.",
        "large_chars": "The Haiku fallback runs only above this size. At least `passthrough_chars`.",
        "summarize_seconds": ("The Haiku fallback gives up after this long; the session then sees the last lines and the path of the full "
         "output."),
        "commands": ("The commands whose output is reduced. A string with `*`, `?` or `[` is a glob over the whole command (`make "
         "test*` matches `make test-unit FOO=1`). Any other string is a prefix: its words that do not start with `-` "
         "must begin the command, and each word after the last such word that starts with `-` must be one of the "
         "command's words (`gh run view --log` matches `gh run view 123 --log`; a `-` word before the last plain word "
         "belongs to the prefix, so `python -m pytest` is a prefix; `pytest` matches `pytest -x tests/` and not `cat "
         "pytest.ini`). A setting replaces the list; it does not add to it."),
    },
    "rounds": {
        "cap": ("The rounds (`run.py round`) a task may have without `--attempt`. A round does not count toward the attempt "
         "cap. At the cap a `conflict` line names the decision and the override."),
        "verify": ("`\"always\"`: a round's PASS goes to a verifier session, whatever the task's risk and verify kind, unless its "
         "head carries the same change as the verified head. `\"by-risk\"`: the rule of a plain attempt (a verifier for "
         "`risk=high`, CI verify, or a kind that is not `code`)."),
    },
    "view": {
        "page_url": ("The address of the Taskgraph page of this project, for example `\"https://host.ts.net/taskgraph/\"`. The "
         "`decision` notice line links to the card: this address with `project=<the project>` added to its query (an existing "
         "`project` is replaced) and `#/decisions/<id>` as its fragment. `\"\"`: no link."),
        "redact": ("Regular expressions that `run.py session` replaces with `[redacted:config]` in the transcript tails it "
         "shows, besides its built-in rules (tokens, keys, `.env` values). `[]` adds none."),
    },
    "advisor": {
        "mode": ("`\"off\"`: no advisor. `\"builtin\"`: worker and verifier sessions start with `--advisor <model>`, and the briefs of a "
         "second fix round and of a `risk=high` task tell the worker to consult the advisor tool. `\"agent\"`: the Manager runs "
         "the `rkit:advisor` subagent with `run.py advisor-brief` and files its verdict with `run.py advise`. See "
         "[Advisor](operations.md#advisor). With `builtin`, the advisor must rank at or above each tier's model, or Claude Code "
         "starts the session without it."),
        "model": ("The advisor model: an alias (`opus`, `fable`, `sonnet`) or a full model id. An alias follows the version Claude "
         "Code treats as that family's default; a full id pins a version, but Claude Code leaves an advisor it does not "
         "recognise unattached without an error, so prefer an alias unless you need a specific version."),
    },
    "compat": {
        "external_users": ("Whether anyone outside the repository calls its interfaces (a published package, a CLI, file formats, "
         "endpoints). Code briefs get a COMPAT line. `false`: no external users, apply the no-compat-layers principle "
         "everywhere. `true`: the documented public interface keeps the old form for one release; everything else follows the "
         "principle. Setup sets `true` when the repository shows a published package."),
    },
    "maintenance": {
        "verify_skill_days": ("When `.claude/skills/verify/SKILL.md` exists and no task with meta `maintenance=verify-skill` was done "
         "within this many days, `record` prints `maintenance-due verify-skill` with the `run.py add` command for the monthly "
         "maintenance task. `0` is off."),
    },
}

# A sentence or two under a section heading of the reference, for what applies to the whole section.
SECTION_NOTES = {
    "autonomy": "The grant never overrides safety rules, required approvals, or constraints. "
                "See the principle `rkit:principle-decision-forks`.",
    "hooks": "Worker hooks (see [Worker hooks](operations.md#worker-hooks)). All off until `enabled` is `true`.",
}

ALL_KEYS = [f"{s}.{k}" for s, keys in SCHEMA.items() for k in keys]


class ConfigError(Exception):
    pass


class Config(dict):
    """The merged config, plus the file-level problems found while loading."""

    def __init__(self, data, root, errors, missing=False, tracked=None, local=None):
        super().__init__(data)
        self.root = root
        self.errors = errors
        self.missing = missing  # the tracked file does not exist
        self.tracked = tracked or {}  # the two files as they were read
        self.local = local or {}


# ---------------------------------------------------------------- loading

def deep_merge(base, override):
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def read_toml(path, errors):
    name = os.path.basename(path)
    try:
        with open(path, "rb") as fh:
            return tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        errors.append(f"{name}: TOML syntax error: {exc}")
    except OSError as exc:
        errors.append(f"{name}: cannot read: {exc.strerror}")
    return {}


def suggest(name, choices):
    close = difflib.get_close_matches(name, choices, n=1, cutoff=0.6)
    return f" (did you mean {close[0]}?)" if close else ""


def unknown_keys(raw, source):
    """Problems for sections and keys in one file that SCHEMA lacks."""
    found = []
    for section, body in raw.items():
        if section == "profiles":
            found.append(REMOVED_PROFILES.format(source=source))
            continue
        if section == "lessons":
            found.append(REMOVED_LESSONS.format(source=source))
            continue
        if section == RULES:
            if not (isinstance(body, list) and all(isinstance(r, dict) for r in body)):
                found.append(f"{source}: {section} must be an array of tables ([[{section}]])")
            continue
        if section not in SCHEMA:
            if isinstance(body, dict):
                found.append(f"{source}: unknown section [{section}]{suggest(section, list(SCHEMA))}")
            else:
                found.append(f"{source}: unknown top-level key {section}{suggest(section, ALL_KEYS)}")
            continue
        if not isinstance(body, dict):
            found.append(f"{source}: {section} must be a table ([{section}])")
            continue
        for key in body:
            if (section, key) == ("messaging", "doorbell"):
                found.append(REMOVED_DOORBELL.format(source=source))
            elif (section, key) == ("maintenance", "lessons_days"):
                found.append(REMOVED_LESSONS_DAYS.format(source=source))
            elif key not in SCHEMA[section]:
                dotted = f"{section}.{key}"
                found.append(f"{source}: unknown key {dotted}{suggest(dotted, ALL_KEYS)}")
        if section == "models":
            found += tier_profile_keys(body, source)
    return found


def tier_profile_keys(models, source):
    """Problems for a `profile` key in a tier table or in a `models.overrides` / `models.verifier_by_tier` entry."""
    found = []
    for key, value in models.items():
        if isinstance(value, dict) and key in ("overrides", "verifier_by_tier"):
            entries = [(f"models.{key}.{name}", entry) for name, entry in value.items()]
        else:
            entries = [(f"models.{key}", value)]
        found += [REMOVED_PROFILE_KEY.format(where=where, source=source)
                  for where, entry in entries if isinstance(entry, dict) and "profile" in entry]
    return found


def normalize_model(value):
    """Return {"model", "effort"} for a string or table, else None."""
    if isinstance(value, str) and value.strip():
        return {"model": value.strip(), "effort": None}
    if isinstance(value, dict) and isinstance(value.get("model"), str) and value["model"].strip():
        effort = value.get("effort")
        if effort is None or isinstance(effort, str):
            return {"model": value["model"].strip(), "effort": effort or None}
    return None


def zone_label(zone):
    try:
        return datetime.datetime.now(ZoneInfo(zone)).strftime("%Z")
    except (ValueError, ZoneInfoNotFoundError):
        return ""


def load(root="."):
    """Return the merged Config with defaults filled in. Never raises for a
    bad config; problems(config) reports what is wrong."""
    root = os.path.abspath(root)
    errors: list[str] = []
    tracked_path = names.path(root, "config")
    local_path = names.path(root, "local")
    errors += names.conflicts(root)

    missing = not os.path.isfile(tracked_path)
    if missing:
        errors.append(f"{TRACKED} not found in {root}; run /rkit:setup, or pass --root <repository root>")
        tracked = {}
    else:
        tracked = read_toml(tracked_path, errors)
    local = read_toml(local_path, errors) if os.path.isfile(local_path) else {}
    return merge(root, tracked, local, errors, missing)


def merge(root, tracked, local, errors=(), missing=False):
    """The Config of two files that were read."""
    errors = list(errors)
    found = names.layout(root)
    errors += unknown_keys(tracked, found["config"]) + unknown_keys(local, found["local"])

    merged = deep_merge(tracked, local)
    data = {}
    for section, keys in SCHEMA.items():
        given = merged.get(section) if isinstance(merged.get(section), dict) else {}
        data[section] = {}
        for key, (kind, default) in keys.items():
            if key in given:
                value = given[key]
            else:
                value = default() if callable(default) else json.loads(json.dumps(default))
            if kind in MODEL_KINDS and value is not None:
                value = normalize_model(value) or value
            elif kind in ("overrides", "tiermap") and isinstance(value, dict):
                value = {k: normalize_model(v) or v for k, v in value.items()}
            data[section][key] = value

    if isinstance(merged.get(RULES), list):
        data[RULES] = json.loads(json.dumps(merged[RULES], default=str))
    sessions = data["sessions"]
    if sessions["timezone"] == "":
        sessions["timezone"] = system_timezone()
    if not sessions["timezone_label"] and isinstance(sessions["timezone"], str):
        sessions["timezone_label"] = zone_label(sessions["timezone"])
    return Config(data, root, errors, missing, tracked, local)


# ------------------------------------------------------------- validation

def is_todo(value):
    if value == TODO:
        return True
    if isinstance(value, list):
        return any(is_todo(v) for v in value)
    if isinstance(value, dict):
        return any(is_todo(v) for v in value.values())
    return False


def type_ok(kind, value):
    if kind.startswith("choice:"):
        return isinstance(value, str) and value in kind[7:].split(",")
    if kind == "str":
        return isinstance(value, str)
    if kind == "nonempty":
        return isinstance(value, str) and bool(value.strip())
    if kind == "refprefix":
        return (isinstance(value, str) and bool(REF_PREFIX.fullmatch(value))
                and not any(bad in value for bad in ("..", "//", "/.", "./", ".lock/")))
    if kind == "branchpattern":
        if not isinstance(value, str) or ("{id}" not in value and "{slug}" not in value):
            return False
        bare = re.sub(r"\{(id|slug|type)\}", "", value)
        if "{" in bare or "}" in bare or "{id}{slug}" in value or "{slug}{id}" in value:  # 1 + "2x" and 12 + "x" would meet
            return False
        names = [value.format(id="1", slug=slug, type=slug) for slug in ("x", "lock")]  # a slug can be any [a-z0-9-] word
        return all(BRANCH_NAME.fullmatch(name) and not name.endswith(("/", "."))
                   and not any(part.endswith(".lock") for part in name.split("/"))
                   and not any(bad in name for bad in ("..", "//", "/.", "@{")) for name in names)
    if kind == "list":
        return isinstance(value, list) and all(isinstance(v, str) for v in value)
    if kind == "patterns":
        return isinstance(value, list) and all(isinstance(v, str) for v in value)
    if kind == "adjacent":
        return isinstance(value, list) and all(isinstance(v, str) for v in value)
    if kind == "regexes":
        return isinstance(value, list) and all(isinstance(v, str) and v for v in value)
    if kind == "events":
        return isinstance(value, list) and all(isinstance(v, str) and v in NOTIFY_EVENTS + NOTIFY_OPTIONAL for v in value)
    if kind == "commands":
        return isinstance(value, list) and all(isinstance(v, str) and v.strip() and v == v.strip() for v in value)
    if kind == "ranmap":
        return isinstance(value, dict) and all(
            isinstance(v, list) and all(isinstance(p, str) and p.strip() and p == p.strip() for p in v)
            for v in value.values())
    if kind == "cmdlist":
        return isinstance(value, list) and all(isinstance(c, str) and c.strip() and "\n" not in c for c in value)
    if kind == "cmdmap":
        return isinstance(value, dict) and all(type_ok("cmdlist", v) for v in value.values())
    if kind == "floormap":
        return isinstance(value, dict) and all(v in APPROVAL_LEVELS for v in value.values())
    if kind == "posint":
        return isinstance(value, int) and not isinstance(value, bool) and value > 0
    if kind == "nonneg":
        return isinstance(value, int) and not isinstance(value, bool) and value >= 0
    if kind == "bool":
        return isinstance(value, bool)
    if kind == "timezone":
        return isinstance(value, str)
    if kind == "model":
        return normalize_model(value) == value
    if kind == "model?":
        return value is None or normalize_model(value) == value
    if kind in ("overrides", "tiermap"):
        return isinstance(value, dict) and all(normalize_model(v) == v for v in value.values())
    raise ValueError(kind)


def pattern_problems(dotted, patterns):
    """Problems in a list of disposable path patterns. A pattern names files or folders; an entry "!<pattern>"
    turns off one pattern of DISPOSABLE_DEFAULT."""
    found = []
    for pattern in patterns:
        name = pattern[1:] if pattern.startswith("!") else pattern
        if pattern != pattern.strip() or not name.strip("/") or set(name) <= set("*?/"):
            found.append(f"{dotted}: {json.dumps(pattern)} is not a usable pattern; name files or folders, "
                         f'for example "*.sqlite-journal" or "generated/"')
        elif pattern.startswith("!") and name not in DISPOSABLE_DEFAULT:
            found.append(f"{dotted}: {json.dumps(pattern)} turns off nothing: {json.dumps(name)} is not a default pattern")
    return found


def problems(config):
    """Every problem in a loaded Config, one string each."""
    found = list(getattr(config, "errors", []))
    if getattr(config, "missing", False):
        return found  # a missing file makes every other line noise
    for section, keys in SCHEMA.items():
        for key, (kind, _) in keys.items():
            dotted = f"{section}.{key}"
            value = config[section][key]
            if is_todo(value):
                found.append(f"{dotted} is TODO; set it, or \"\" / [] if it does not apply")
                continue
            if not type_ok(kind, value):
                found.append(f"{dotted} must be {type_name(kind)}, not {json.dumps(value, default=str)}")
                continue
            if kind == "timezone":
                try:
                    ZoneInfo(value)
                except (ValueError, ZoneInfoNotFoundError):
                    found.append(f"{dotted}: {value!r} is not an IANA time zone, for example \"Asia/Singapore\"")
            if kind == "patterns":
                found += pattern_problems(dotted, value)
            if kind == "regexes":
                for pattern in value:
                    try:
                        re.compile(pattern)
                    except re.error as exc:
                        found.append(f"{dotted}: {json.dumps(pattern)} is not a regular expression: {exc}")
            if kind in ("ranmap", "cmdmap", "floormap"):
                found += [f"{dotted}: {json.dumps(k)} is not a verify kind; the kinds are {', '.join(VERIFY_KINDS)}"
                          f"{suggest(k, list(VERIFY_KINDS))}" for k in value if k not in VERIFY_KINDS]
            if kind == "tiermap":
                named = [t for t in TIERS if t != "verifier"] + list(config["models"]["overrides"])
                found += [f"{dotted}: {json.dumps(k)} is not a tier or a models.overrides key; choose from: "
                          f"{', '.join(named)}{suggest(k, named)}"
                          for k in value if k.strip().lower() not in {n.strip().lower() for n in named}]
            if kind == "adjacent":
                found += [f"{dotted}: {json.dumps(v)} is not an adjacent-change kind; the kinds are "
                          f"{', '.join(ADJACENT_KINDS)}{suggest(v, list(ADJACENT_KINDS))}"
                          for v in value if v not in ADJACENT_KINDS]
    brief = config["brief"]
    if (type_ok("posint", brief["carried_report_bytes"]) and type_ok("posint", brief["carried_total_bytes"])
            and brief["carried_total_bytes"] < brief["carried_report_bytes"]):
        found.append("brief.carried_total_bytes must be at least brief.carried_report_bytes")
    hooks = config["hooks"]
    if (type_ok("posint", hooks["passthrough_chars"]) and type_ok("posint", hooks["large_chars"])
            and hooks["large_chars"] < hooks["passthrough_chars"]):
        found.append("hooks.large_chars must be at least hooks.passthrough_chars")
    mode = config["sessions"]["permission_mode"]
    if hooks["enabled"] is True and isinstance(mode, str) and mode not in ("auto", "bypassPermissions"):
        found.append(f'hooks.enabled needs sessions.permission_mode "auto" or "bypassPermissions", not "{mode}": the layered '
                     "hook rewrites the Bash command, so an allow rule such as Bash(pytest:*) no longer matches it")
    project = config["taskgraph"]["project"]
    if isinstance(project, str) and not project.strip():
        found.append("taskgraph.project is empty; `tg projects` lists names")
    return found + rule_problems(config.get(RULES) or [])


def rule_problems(rules):
    """Problems in the `[[workflow_rule]]` tables. A rule matches SCOPE write paths or the `area` meta, never title words."""
    found, names = [], set()
    for number, rule in enumerate(rules, 1):
        where = f"workflow_rule #{number}" + (f" ({rule['name']})" if isinstance(rule.get("name"), str) and rule["name"] else "")
        if not isinstance(rule.get("name"), str) or not re.fullmatch(r"[a-z0-9-]+", rule["name"]):
            found.append(f"{where}: name must be lowercase letters, digits and -")
        elif rule["name"] in names:
            found.append(f"{where}: the name is used twice")
        names.add(rule.get("name"))
        for key in rule:
            if key not in RULE_KEYS:
                found.append(f"{where}: unknown key {key}{suggest(key, list(RULE_KEYS))}")
        for key in ("match_paths", "match_area"):
            if key in rule and not (isinstance(rule[key], list) and rule[key] and all(isinstance(v, str) and v.strip() for v in rule[key])):
                found.append(f"{where}: {key} must be a non-empty list of strings")
        if not (rule.get("match_paths") or rule.get("match_area")):
            found.append(f"{where}: needs match_paths or match_area; a rule matches SCOPE paths or the area meta, never title words")
        if "require_stage" in rule and not (isinstance(rule["require_stage"], str) and rule["require_stage"].strip()):
            found.append(f"{where}: require_stage must be a stage type name")
        approval = rule.get("approval", {})
        if not (isinstance(approval, dict) and all(isinstance(k, str) and v in APPROVAL_LEVELS for k, v in approval.items())):
            found.append(f"{where}: approval must be a table of stage = {', '.join(APPROVAL_LEVELS)}, for example {{ spec = \"human\" }}")
        if "risk" in rule and rule["risk"] not in RISK_LEVELS:
            found.append(f"{where}: risk must be one of {', '.join(RISK_LEVELS)}")
        if "on_timeout" in rule and rule["on_timeout"] not in ON_TIMEOUT:
            found.append(f"{where}: on_timeout must be one of {', '.join(ON_TIMEOUT)}")
    return found


def manager_version():
    try:
        with open(os.path.join(PLUGIN_ROOT, ".claude-plugin", "plugin.json"), encoding="utf-8") as fh:
            return json.load(fh).get("version")
    except (OSError, ValueError):
        return None


def git_problems(config):
    """The merge rules and pr-merge read merges that no checkout made (`git merge-tree --write-tree`)."""
    if not config["merge_rules"]["enabled"] and config["merge"]["mode"] != "pr":
        return []
    try:
        said = subprocess.run(["git", "version"], capture_output=True, text=True).stdout
    except OSError:
        said = ""
    found = re.search(r"(\d+)\.(\d+)", said)
    if found and (int(found.group(1)), int(found.group(2))) >= GIT_NEEDED:
        return []
    return [f"git: [merge_rules] and [merge] mode = \"pr\" need git {'.'.join(map(str, GIT_NEEDED))} or later; this is "
            f"{found.group(0) if found else 'no git'}"]


GIT_ELSEWHERE = ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE")


def plain_checkout(root, env=None):
    """True when `root` is the top of a main git checkout: its .git is a folder of its own. Git's answers about such a
    folder are known without a git process: the top level is `root` and the common directory is `root/.git`. A linked
    worktree and a submodule have a .git file, and GIT_DIR and its like point elsewhere: git answers for those."""
    env = os.environ if env is None else env
    dot = os.path.join(root, ".git")
    return (not any(name in env for name in GIT_ELSEWHERE) and not os.path.islink(dot) and os.path.isdir(dot)
            and os.path.isfile(os.path.join(dot, "HEAD")) and os.path.isdir(os.path.join(dot, "objects")))


def taskgraph_file(root, env=None):
    """The .taskgraph.toml that tg finds when it runs in `root`, or None. The same search as Taskgraph's
    tgstore/config.py find_config (which lives in the other plugin): $TASKGRAPH_CONFIG (an empty value turns it off),
    else the first .taskgraph.toml in root or a parent, else the one in the main checkout of a git worktree."""
    env = os.environ if env is None else env
    given = env.get("TASKGRAPH_CONFIG")
    if given is not None:
        path = os.path.expanduser(given)
        return path if given and os.path.isfile(path) else None
    here = os.path.realpath(root)
    while True:
        if os.path.isfile(os.path.join(here, TASKGRAPH_TOML)):
            return os.path.join(here, TASKGRAPH_TOML)
        parent = os.path.dirname(here)
        if parent == here:
            break
        here = parent
    if plain_checkout(root, env):
        return None  # the main checkout is `root`, and the search above began there
    try:
        out = subprocess.run(["git", "-C", root, "rev-parse", "--git-common-dir"], capture_output=True, text=True)
    except OSError:
        return None
    common = out.stdout.strip() if out.returncode == 0 else ""
    if not common:
        return None
    common = os.path.realpath(os.path.join(root, common))
    main = os.path.dirname(common) if os.path.basename(common) == ".git" else common
    path = os.path.join(main, TASKGRAPH_TOML)
    return path if os.path.isfile(path) else None


def taskgraph_lists(path, project):
    """True when the .taskgraph.toml at `path` has a [projects."<project>"] table, whatever its backend. A file that does not parse lists nothing."""
    try:
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError):
        return False
    return isinstance(data.get("projects"), dict) and isinstance(data["projects"].get(project), dict)


def taskgraph_store(root, project, env=None):
    """{"path", "local", "deferred", "results_local"} when tg's .taskgraph.toml maps `project` to the GitHub backend, else None (no
    file, the project is not in it, or the local SQLite store). A file that does not parse is None too: tg reports
    it itself on its first call."""
    path = taskgraph_file(root, env)
    if path is None:
        return None
    try:
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError):
        return None
    table = (data.get("projects") or {}).get(project) if isinstance(data.get("projects"), dict) else None
    if not isinstance(table, dict) or table.get("backend") != "github":
        return None
    meta = table.get("meta") if isinstance(table.get("meta"), dict) else {}
    keys = {name: tuple(v for v in meta.get(name) or () if isinstance(v, str)) if isinstance(meta.get(name), list) else ()
            for name in ("local", "deferred")}
    results = table.get("results") if isinstance(table.get("results"), dict) else {}
    local = results.get("local")
    return {"path": path, **keys, "results_local": tuple(v for v in local if isinstance(v, str)) if isinstance(local, list) else ()}


def taskgraph_warnings(config):
    """One warning per run-time key (RUNTIME_META) that the project's GitHub-backend entry in .taskgraph.toml has in
    neither meta.local nor meta.deferred: each such write edits the issue. One per result kind of LOCAL_RESULT_KINDS
    missing from its results.local: each such row is an issue comment. None for the SQLite store."""
    project = config["taskgraph"]["project"]
    store = taskgraph_store(config.root, project) if isinstance(project, str) and project.strip() else None
    if store is None:
        return []
    block = f'[projects."{project}".meta] in {store["path"]}'
    return [f"taskgraph: the GitHub backend sends run-time meta key {key!r} to the issue on each write; add it to "
            f"{kind} under {block}"
            for kind, keys in RUNTIME_META.items() for key in keys if key not in store["local"] + store["deferred"]] + [
        f"taskgraph: the GitHub backend posts each {kind!r} result row as an issue comment, and comments share GitHub's "
        f'rate limit on creating content; add {kind!r} to local under [projects."{project}".results] in {store["path"]}'
        for kind in LOCAL_RESULT_KINDS if kind not in store["results_local"]] + [
        f"taskgraph: 'revise' is in results.local under [projects.\"{project}\".results] in {store['path']}: a lost cache, or "
        "another machine, leaves a task in a revision with no `revise` row, and run.py then refuses it; `revise` must stay "
        "remote (take it out of the list)"
        for kind in ("revise",) if kind in store["results_local"]]


def installed_tg():
    """The path of the tg.py that run.py uses, or "" when there is none."""
    env = os.environ.get("TASKGRAPH_TG")
    if env and os.path.isfile(env):
        return env
    out = subprocess.run(["bash", os.path.join(PLUGIN_ROOT, "scripts", "tg-path.sh")], capture_output=True, text=True)
    return out.stdout.strip() if out.returncode == 0 else ""


def plugin_problems(root):
    """A problem when Claude Code does not load the plugin that holds this script. The scripts of a plugin that was disabled, or
    dropped from its marketplace, still run from the cache folder, but no worker starts with its agents. None for a checkout."""
    marketplace, name = PLUGIN_ROOT.split(os.sep)[-3:-1]
    if not os.path.dirname(os.path.dirname(os.path.dirname(PLUGIN_ROOT))).endswith(os.path.join("plugins", "cache")):
        return []
    try:
        out = subprocess.run(["claude", "plugin", "list", "--json"], capture_output=True, text=True, timeout=30, cwd=root)
        listed = json.loads(out.stdout) if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    return plugin_state(f"{name}@{marketplace}", listed)


def plugin_state(plugin, listed):
    """The problem of `plugin` in the reply of `claude plugin list --json`. One scope that loads it is enough."""
    if not isinstance(listed, list):
        return []
    rows = [row for row in listed if isinstance(row, dict) and row.get("id") == plugin]
    if any((row.get("enabled") or row.get("projectEnabled")) and not row.get("errors") for row in rows):
        return []
    errors = [str(e) for row in rows for e in row.get("errors") or []]
    why = f"does not load: {errors[0]}" if errors else "is disabled" if rows else "is not installed"
    return [f"plugin: {plugin} {why}. Its scripts still run from the cache, but Claude Code starts no worker with its agents. "
            f"See `claude plugin list`"]


def taskgraph_app_problems():
    """A problem when the installed Taskgraph is older than 1.25.0 (no `tg start --if-open`), than 1.27.0 (no `tg snapshot`
    and `tg apply`, which run.py reads and writes Taskgraph with), than 1.28.0 (no `tg drop` and no `dropped` status) or than
    1.29.0 (no `tg result add --key`, which keeps a retried report from filing a second row)."""
    tg = installed_tg()
    if not tg:
        return []
    try:
        start = subprocess.run([sys.executable, tg, "start", "--help"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return []  # taskgraph_version_problems says that tg cannot be run
    if start.returncode == 0 and "--if-open" not in start.stdout:
        return [f"taskgraph: {tg} is older than 1.25.0: `tg start` has no --if-open, which `run.py decide` needs for a custom "
                f"answer. Upgrade Taskgraph: `claude plugin update taskgraph@ronica-skills`"]
    try:
        apply = subprocess.run([sys.executable, tg, "apply", "--help"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return []
    if apply.returncode != 0:
        return [f"taskgraph: {tg} is older than 1.27.0: it has no `tg snapshot` and `tg apply`, which run.py reads and writes "
                f"Taskgraph with. Upgrade Taskgraph: `claude plugin update taskgraph@ronica-skills`"]
    try:
        drop = subprocess.run([sys.executable, tg, "drop", "--help"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return []
    if drop.returncode != 0:
        return [f"taskgraph: {tg} is older than 1.28.0: it has no `tg drop` and no `dropped` status, which `run.py drop` and "
                f"every listing need. Upgrade Taskgraph first: `claude plugin update taskgraph@ronica-skills` (it rebuilds the "
                f"database once, with a backup)"]
    try:
        add = subprocess.run([sys.executable, tg, "result", "add", "--help"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return []
    if add.returncode == 0 and "--key" not in add.stdout:
        return [f"taskgraph: {tg} is older than 1.29.0: `tg result add` has no --key, which `run.py` and `mailbox.py` file "
                f"reports and asks with. Upgrade Taskgraph: `claude plugin update taskgraph@ronica-skills`"]
    return []


def taskgraph_app_notes(config):
    """(warnings, notes) about the Taskgraph app. A project works without the app, so neither fails the check. A warning when the installed
    `tg` has no `version` command or reports a contract other than 1 (update Taskgraph), or when `tg --json version` fails for another
    reason; a note when the app is not installed (~/.taskgraph/app/current). The probe runs against an empty scratch database with no
    config: it creates no database of the owner's and refreshes no GitHub cache."""
    warnings, notes = [], []
    tg = installed_tg()
    if tg:
        project = config["taskgraph"]["project"]
        argv = [sys.executable, tg, "--json", f"--project={project}" if isinstance(project, str) and project.strip() else "--project=probe", "version"]
        problem = None
        with tempfile.TemporaryDirectory() as scratch:
            env = dict(os.environ, TASKGRAPH_DB=os.path.join(scratch, "probe.db"), TASKGRAPH_CONFIG="")
            try:
                done = subprocess.run(argv, capture_output=True, text=True, timeout=30, cwd=scratch, env=env)
            except (OSError, subprocess.SubprocessError) as exc:
                done, problem = None, f"could not run {tg}: {exc}"
        if done is not None and done.returncode == 2:
            problem = "old"
        elif done is not None and done.returncode != 0:
            problem = (done.stderr.strip().splitlines() or [f"exit {done.returncode}"])[0]
        elif done is not None:
            try:
                reply = json.loads(done.stdout)
            except ValueError:
                reply = None
            if not isinstance(reply, dict) or reply.get("contract") != 1:
                problem = "old"
        if problem == "old":
            warnings.append(f"taskgraph: the Taskgraph app cannot read this project: {tg} has no `tg --json version` with contract 1; "
                            f"update taskgraph: `claude plugin update taskgraph@ronica-skills`")
        elif problem:
            warnings.append(f"taskgraph: `tg --json version` failed, so the Taskgraph app may not read this project: {problem}")
    if not os.path.lexists(os.path.join(os.path.expanduser("~"), ".taskgraph", "app", "current")):
        notes.append("the Taskgraph app is not installed; Live and Decisions are not shown")
    return warnings, notes


def taskgraph_version_problems():
    """A problem when the installed Taskgraph is older than 1.22.0: its `tg result add` has no --summary, so every
    worker and verifier report would fail with "unrecognized arguments"; or older than 1.23.0: it has no `tg settle`. Nothing when tg.py cannot be found: run.py
    names that itself."""
    tg = installed_tg()
    if not tg:
        return []
    try:
        out = subprocess.run([sys.executable, tg, "result", "add", "--help"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        return [f"taskgraph: could not run tg ({tg}): {exc}"]
    if out.returncode != 0:
        reason = (out.stderr.strip().splitlines() or [f"exit {out.returncode}"])[-1]
        return [f"taskgraph: could not run tg ({tg}): {reason}"]
    if "--summary" in out.stdout:
        try:
            settle = subprocess.run([sys.executable, tg, "settle", "--help"], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError) as exc:
            return [f"taskgraph: could not run tg ({tg}): {exc}"]
        if settle.returncode == 0:
            return []
        return [f"taskgraph: {tg} is older than 1.23.0: it has no `tg settle`, so a milestone whose work is done is never "
                f"closed. Upgrade Taskgraph: `claude plugin update taskgraph@ronica-skills` (every machine on a project, and "
                f"before rkit)"]
    return [f"taskgraph: {tg} is older than 1.22.0: `tg result add` has no --summary, so every report would fail. "
            f"Upgrade Taskgraph: `claude plugin update taskgraph@ronica-skills` (every machine on a project, and "
            f"before rkit)"]


# ------------------------------------------------------------------ lookup

def lookup(config, dotted):
    section, _, rest = dotted.partition(".")
    if section not in SCHEMA:
        raise ConfigError(f"unknown key {dotted}{suggest(dotted, ALL_KEYS + list(SCHEMA))}")
    value = config[section]
    if not rest:
        return value
    key, _, sub = rest.partition(".")
    if key not in SCHEMA[section]:
        raise ConfigError(f"unknown key {dotted}{suggest(dotted, ALL_KEYS)}")
    value = value[key]
    if sub:
        if not isinstance(value, dict) or sub not in value:
            raise ConfigError(f"unknown key {dotted}")
        value = value[sub]
    return value


def resolve_model(config, name):
    wanted = name.strip().lower()
    for work_type, value in config["models"]["overrides"].items():
        if work_type.strip().lower() == wanted:
            return value
    if wanted in TIERS:
        value = config["models"][wanted]
        return value if value is not None else {"model": None, "effort": None}
    choices = list(TIERS) + list(config["models"]["overrides"])
    raise ConfigError(f"no tier or models.overrides entry named {name!r}; choose from: {', '.join(choices)}")


def verifier_model(config, tier):
    """The model table that [models] sets for the verifier of a task of `tier`: verifier_by_tier[tier] (a tier or a
    models.overrides key, any case), else `verifier`, else None (the caller picks the model that differs from the worker's)."""
    wanted = (tier or "").strip().lower()
    for key, value in config["models"]["verifier_by_tier"].items():
        if key.strip().lower() == wanted:
            return value
    return config["models"]["verifier"]


# ------------------------------------------------------------------ output

def scalar_text(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, (dict, list)):
        return json.dumps(value)
    return str(value)


def toml_value(value):
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{toml_key(k)} = {toml_value(v)}" for k, v in value.items()
                                if v is not None) + " }"
    if isinstance(value, list):
        return "[" + ", ".join(toml_value(v) for v in value) + "]"
    if isinstance(value, bool):
        return "true" if value else "false"
    return json.dumps(value, ensure_ascii=False)


def toml_key(key):
    return key if key.replace("_", "").replace("-", "").isalnum() else json.dumps(key)


def show_text(config):
    lines = []
    for section, keys in SCHEMA.items():
        lines.append(f"[{section}]")
        nested = []
        for key, (kind, _) in keys.items():
            value = config[section][key]
            if kind in ("overrides", "tiermap") and isinstance(value, dict):
                nested.append((f"{section}.{key}", value))
            elif value is None:
                lines.append(f"# {key} = (unset)")
            else:
                lines.append(f"{key} = {toml_value(value)}")
        for name, table in nested:
            lines.append(f"\n[{name}]")
            lines += [f"{toml_key(k)} = {toml_value(v)}" for k, v in table.items()]
        lines.append("")
    for rule in config.get(RULES) or []:
        lines.append(f"[[{RULES}]]")
        lines += [f"{k} = {toml_value(v)}" for k, v in rule.items()]
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def compiles(pattern):
    try:
        return bool(re.compile(pattern))
    except re.error:
        return False


def details(config):
    """What `show --details` prints. A config with problems is shown too: the page names them."""
    import config_view  # noqa: PLC0415 - config_view.py imports this module
    from transcript_tail import Redactor  # noqa: PLC0415
    given = config["view"]["redact"]
    patterns = [p for p in given if type_ok("regexes", [p]) and compiles(p)] if isinstance(given, list) else []
    return config_view.describe(config, config.tracked, config.local, problems(config), Redactor.for_project(config.root, patterns).text)


def write_text(path, text):
    """Replace the file in one step. It keeps its mode; a symlink stays, and its target gets the text."""
    path = os.path.realpath(path)
    mode = os.stat(path).st_mode & 0o777 if os.path.exists(path) else 0o644
    fd, temp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".rkit-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        os.chmod(temp, mode)
        os.replace(temp, path)
    except BaseException:
        os.unlink(temp)
        raise


def change(root, request):
    """One change of the local file. Returns (exit code, reply)."""
    import config_edit  # noqa: PLC0415 - config_edit.py imports this module
    import fcntl  # noqa: PLC0415
    if not isinstance(request, dict) or request.get("version") != 1 or "was" not in request or not all(
            isinstance(request.get(name), str) for name in ("section", "key")):
        return 2, {"state": "refused", "message": "The request is not one that this version of rkit knows."}
    section, key, reset = request["section"], request["key"], request.get("reset") is True
    root = os.path.abspath(root)
    lock = os.open(root, os.O_RDONLY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        before = load(root)
        if before.missing or any("TOML syntax error" in e or "cannot read" in e for e in before.errors):
            raise config_edit.Refused("The config files cannot be read. Run `config.py check`.")
        current = before[section][key] if key in SCHEMA.get(section, {}) else None
        value = None if reset and (section, key) in config_edit.EDITABLE else config_edit.new_value(section, key, current, request.get("value"))
        if request["was"] != config_edit.plain(current):
            return 3, {"state": "changed", "message": f"{section}.{key} has changed since the page read it. Look at the new value first."}
        path, text = names.path(root, "local"), ""
        if os.path.exists(path):
            with open(path, encoding="utf-8", newline="") as fh:
                text = fh.read()
        text = config_edit.edited(text, section, key, value)
        known = problems(before)
        new = [p for p in problems(merge(root, before.tracked, tomllib.loads(text))) if p not in known]
        if new:
            raise config_edit.Refused("; ".join(new))
        write_text(path, text)
    except config_edit.Refused as exc:
        return 2, {"state": "refused", "message": str(exc)}
    finally:
        os.close(lock)
    return 0, {"state": "saved", "message": ""}


def fail(message, code=2):
    print(f"config.py: {message}", file=sys.stderr)
    sys.exit(code)


def refuse_if_broken(config):
    found = problems(config)
    if found:
        fail("config has problems; run `config.py check`, or /rkit:setup:\n  " + "\n  ".join(found))


def workflow_check(config, root):
    """The problems of the workflow files and the stage library, when workflows are configured: `workflow_policy.enabled`, or
    a workflow file in the project. Empty otherwise, or while the config itself is broken."""
    if getattr(config, "missing", False) or problems(config):
        return []
    folder = os.path.join(names.path(root, "claude"), "workflows")
    if config["workflow_policy"]["enabled"] is not True and not (os.path.isdir(folder) and os.listdir(folder)):
        return []
    import roles  # noqa: PLC0415 - roles.py imports this module, so it is imported here, not at the top
    import types  # noqa: PLC0415
    return roles.workflow_problems(types.SimpleNamespace(root=os.path.abspath(root), config=config))


def orders_warnings(root, run_dir=None):
    """Warnings on the standing-orders file: orders with no scope tag or no source and date, orders over several lines, near-duplicates
    of worker.md or a role, and a brief that would hold more than the budget (scripts/orders.py). Never an error."""
    import glob  # noqa: PLC0415
    import orders  # noqa: PLC0415 - the module beside this one
    path = os.path.join(run_dir or names.path(root, "state"), "standing-orders.md")
    try:
        with open(path, encoding="utf-8") as fh:
            text = re.sub(r"<!--.*?-->", "", fh.read(), flags=re.S)
    except (OSError, UnicodeDecodeError):
        return []
    references = {}
    for name, pattern in (("worker.md", os.path.join(PLUGIN_ROOT, "agents", "worker.md")),
                          ("a shipped role", os.path.join(PLUGIN_ROOT, "templates", "roles", "*.md")),
                          ("a project role", os.path.join(names.path(root, "claude"), "roles", "*.md"))):
        for number, file in enumerate(sorted(glob.glob(glob.escape(os.path.dirname(pattern)) + os.sep + os.path.basename(pattern)))):
            try:
                with open(file, encoding="utf-8") as fh:
                    references[name if name == "worker.md" else f"{name} ({os.path.basename(file)})"] = fh.read()
            except (OSError, UnicodeDecodeError):
                pass
    return orders.check(text, references)


def read_git(root, *args):
    out = subprocess.run(["git", "-c", "core.fsmonitor=false", "-C", root, *args], capture_output=True)
    if out.returncode != 0:
        raise ConfigError(f"git {args[0]} failed: {out.stderr.decode('utf-8', 'replace').strip()}")
    return out.stdout.decode("utf-8", "backslashreplace")


def replay_target(config):
    """The branch that tasks merge into, as the clone has it."""
    merge = config["merge"]
    ref = f"refs/remotes/{merge['remote']}/{merge['base'] or 'HEAD'}" if merge["mode"] == "pr" else merge["base"] or "HEAD"
    try:
        return read_git(config.root, "rev-parse", "--abbrev-ref", ref).strip() or ref
    except ConfigError:
        fix = (f"set merge.base to a branch of {config.root}" if merge["mode"] != "pr" else f"git fetch {merge['remote']}, or correct merge.base"
               if merge["base"] else f"git remote set-head {merge['remote']} -a, or set merge.base")
        raise ConfigError(f"this clone has no {ref}: {fix}") from None


def hold_rate(config, last):
    """The text of `hold-rate`. Each first-parent commit counts as one merge, against its first parent."""
    rules, target = config["merge_rules"], replay_target(config)
    commits = [line.split() for line in read_git(config.root, "log", "--first-parent", "--min-parents=1", f"-{last}",
                                                 "--format=%H %cs", target, "--").splitlines()]
    off = {**rules, "hold_paths": [], "max_files": 0, "max_lines": 0}
    single = {f"hold path {glob}": {**off, "hold_paths": [glob]} for glob in rules["hold_paths"]}
    single |= {f"more than {rules[key]} {key.removeprefix('max_')}": {**off, key: rules[key]} for key in merge_rules.LIMITS if rules[key]}
    by_rule, held, tests = dict.fromkeys(single, 0), 0, 0
    for sha, _ in commits:
        entries = merge_rules.parse_names(read_git(config.root, *merge_rules.DIFF, "--name-status", f"{sha}^1", sha, "--"))
        counts = merge_rules.parse_counts(read_git(config.root, *merge_rules.DIFF, "--numstat", f"{sha}^1", sha, "--"))
        found = [name for name, rule in single.items() if merge_rules.hits(rule, entries, counts)]
        for name in found:
            by_rule[name] += 1
        held += bool(found)
        tests += bool(merge_rules.test_edits(rules, entries, counts, lambda paths, sha=sha: read_git(
            config.root, *merge_rules.DIFF, "-U0", "--no-color", f"{sha}^1", sha, "--", *paths)))

    def share(count):
        return f"{count} of {len(commits)} ({count / len(commits):.0%})"

    if not commits:
        return f"{target} has no commit to replay"
    return "\n".join([
        f"{len(commits)} commits of {target}, {commits[-1][1]} to {commits[0][1]}; [merge_rules] is {'on' if rules['enabled'] else 'off'}",
        f"would wait for the owner: {share(held)}", *(f"  {name}: {count}" for name, count in by_rule.items() if count),
        f"would need a verifier, because they edit existing tests or test configuration: {share(tests)}"])


def positive(text):
    if not text.isdigit() or not int(text):
        raise argparse.ArgumentTypeError(f"{text!r} is not a positive number")
    return int(text)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", default=".", help="repository root holding .rkit.toml (default: .)")
    sub = parser.add_subparsers(dest="command", required=True)
    get = sub.add_parser("get", help="print one value")
    get.add_argument("key", help="dotted key, for example sessions.max_parallel")
    get.add_argument("--json", action="store_true", help="always print JSON")
    show = sub.add_parser("show", help="print the merged config with defaults")
    form = show.add_mutually_exclusive_group()
    form.add_argument("--json", action="store_true")
    form.add_argument("--details", action="store_true", help="JSON for the Taskgraph app: value, source and meaning of each key")
    sub.add_parser("set", help="change one key in the local file, from JSON on stdin")
    sub.add_parser("check", help="list problems, or print ok")
    model = sub.add_parser("model", help="resolve a tier or a models.overrides key")
    model.add_argument("name", help="mechanical, implementation, judgement, verifier, or a models.overrides key")
    rate = sub.add_parser("hold-rate", help="replay [merge_rules] over the last commits of the target branch")
    rate.add_argument("--last", type=positive, default=200, metavar="N", help="how many commits (default: 200)")
    args = parser.parse_args(argv)

    if args.command == "set":
        try:
            request = json.load(sys.stdin)
        except ValueError:
            request = None
        code, reply = change(args.root, request)
        print(json.dumps(reply, ensure_ascii=False))
        sys.exit(code)
    config = load(args.root)
    try:
        if args.command == "check":
            older = taskgraph_version_problems()  # an older Taskgraph says that, and nothing more
            found = problems(config) + git_problems(config) + older + ([] if older else taskgraph_app_problems())
            app_warnings, notes = taskgraph_app_notes(config)
            if not getattr(config, "missing", False) and config["advisor"]["mode"] == "builtin":
                notes.append("advisor.mode = builtin: the advisor model must rank at or above each tier's model, or Claude Code "
                             "starts the session without the advisor (a background session never fails for this)")
            warnings = taskgraph_warnings(config) + app_warnings
            if not getattr(config, "missing", False):
                warnings += orders_warnings(args.root)
            for warning in warnings:
                print(f"config.py: warning: {warning}", file=sys.stderr)
            for note in notes:
                print(f"config.py: note: {note}", file=sys.stderr)
            found += plugin_problems(config.root) + workflow_check(config, args.root)
            if found:
                print("\n".join(found))
                sys.exit(2)
            print("ok")
        elif args.command == "show" and args.details:
            print(json.dumps(details(config), ensure_ascii=False))
        elif args.command == "show":
            for problem in problems(config):
                print(f"config.py: warning: {problem}", file=sys.stderr)
            print(json.dumps(config, indent=2) if args.json else show_text(config), end="\n" if args.json else "")
        elif args.command == "get":
            refuse_if_broken(config)
            value = lookup(config, args.key)
            print(json.dumps(value) if args.json else scalar_text(value))
        elif args.command == "model":
            refuse_if_broken(config)
            print(json.dumps(resolve_model(config, args.name)))
        elif args.command == "hold-rate":
            refuse_if_broken(config)
            print(hold_rate(config, args.last))
    except ConfigError as exc:
        fail(str(exc))


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - report, then exit 1
        fail(f"unexpected error: {exc}", 1)
