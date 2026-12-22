"""Reference tables that no constant in the code holds: what each meta key and result kind means.

scripts/gen_reference.py prints them into docs/reference.md. Which meta keys stay in the local cache of the Taskgraph
GitHub backend comes from config.RUNTIME_META, not from here.
"""

# (keys, set by, meaning)
META_KEYS: list[tuple[tuple[str, ...], str, str]] = [
    (("scope", "verify", "tier", "risk"), "plan",
     ("Brief inputs. `tier` is a tier name or a `models.overrides` key. `risk=high` sends verification to a separate "
      "session.")),
    (("role",), "plan",
     ("The task's role: a name from `run.py roles`. Empty or absent means the config's `roles.default`, else no role. "
      "See [Roles](roles-and-briefs.md#roles).")),
    (("estimate",), "plan",
     "Taskgraph's own estimate in hours. The worker's timebox is twice it."),
    (("workflow", "workflow_record"), "`add --workflow`",
     ("On a workflow instance task: the workflow's name, and its record as JSON (`workflow`, `version`, `optional`, `rule` (the first matching rule), "
      "`pick`: the two answers, their seeds, the workflow resolved, the resolution rule and whether it was unsure; `rules`: each "
      "hard rule that matched, with what it did; `picked_at`, `overrides`, "
      "`adjustments` (one row for each `stage escalate`, `downgrade`, `replace` and `cancel`: `kind`, `stage`, `type`, `before`, `why`, `row`, `rule`, `at`, `by`, and "
      "`trigger`, the retro category: `verifier` or `worker` (the kind of the `--from-row` result), `rule`, `manager`, or `orphan` for a replace or cancel; only an escalate and a downgrade count toward `max_adjustments`), "
      "`ended` (set by `stage cancel`: `kind`, `why`, `at`, and the tasks it abandoned, skipped and closed), `expanded` (set by "
      "`stage expand`: the workflow, the report row, the stage ids), `scope`, `verify`, and `stages`: each stage's `id`, `type`, `task`, "
      "`approval`, `approval_id`, `split`, `after`, `parts`, and `escalated`, `before`, `skipped`, `replaced`, `replaced_tasks` where they apply). "
      "The instance is never launched; its status is the derived status of its stages. A cancelled instance also has `abandoned=cancelled` and `abandoned_why`.")),
    (("stage", "stage_part", "stage_origin", "split_declined", "workflow_notes"), "`add --workflow`, `stage split`, `stage approve`, `stage escalate`",
     ("On a stage task: its stage id; the part number of a split stage; how it came to exist (`expand`, `with`, `split` or `escalate`); "
      "the one line that declined a split; and the workflow's notes for the stage, which the brief pastes under CONTEXT.")),
    (("stage_state", "skipped_why", "replaced_from", "replaced_by"), "`stage downgrade`, `stage cancel`, `stage replace`",
     ("On a stage task: `stage_state=skipped` (with `skipped_why`) marks a stage that was left out after it was created: the task is done "
      "with no attempt, and run.py never derives a merge for it. `replaced_from` is on the task that `stage replace` made, and "
      "`replaced_by` on the abandoned task it took the place of, which leaves the instance.")),
    (("approval_id",), "`add --workflow`", "On a stage task that has an approval: the id of its decision."),
    (("approval_for", "approval_stage", "approval_level", "approval_state", "on_timeout", "due_at", "decide_by", "default",
      "opened_at", "approval_outcome", "approved_by", "answered_at"),
     "`add --workflow`, the merge record, `record`, `stage approve`",
     ("On an approval decision: the stage task and stage id it answers, its level (`manager` or `human`), its state (`pending` "
      "until the stage merges, `open`, `done`; `skipped` or `cancelled` for a decision that ended with its stage), what happens at the due time (`on_timeout`: `approve` or `hold`), the due time "
      "(`due_at`, UTC; `decide_by` is its date for Taskgraph) and the `default` that `record` applies. A `human` decision has "
      "`decider=manager` until the stage merges, then `operator`. `opened_at` is when it opened; the answer writes `approval_outcome` (`approved`, "
      "`defaulted` when `record` or `--default` applied it, or `held` when it had no deadline and the owner answered), `approved_by` and `answered_at`; "
      "`workflows --stats` reads them.")),
    (("options", "recommended", "long_term", "context", "asked_by"), "`add --type decision`",
     ("The card of an operator decision (`decider=operator`): `options` (2 to 6 of `{\"key\", \"label\", \"detail\"}`), `recommended` "
      "(an option key), `long_term` (`<key>, because <reason>`), `context` (the description under the title of the card; the notes are it when there is no context) and `asked_by` "
      "(`{\"session\": \"manager\"}`, with `ask` when meta `ask` names a worker's ask). `run.py add` requires the first "
      "three, `default` and a deadline (`due_at`, with `decide_by` its date), and a description (`--context-file` or `--notes`), for an operator decision; `default` is an option key or "
      "`hold`.")),
    (("decided_choice", "decided_by", "decided_at", "decided_row", "decided_delivery", "decided_seen", "needs_replan", "replanned_row",
      "replanned_at", "legacy_default_warned"),
     "`decide`, `record`",
     ("What the answer wrote: the option key (`custom` for the owner's own words), who gave it (`operator`, or `run.py` for the "
      "default), when, and the id of the winning `decision` row. `decided_delivery` is how the doorbell went (`socket`, `queued`, "
      "`failed`, `none`). `decided_seen` is the newest row id that a `record` printed; "
      "`0` marks a decision closed with no answer that `record` reported. `needs_replan` is `true` while a custom answer waits "
      "for the Manager's `decide --replanned`, which sets `replanned_row` and `replanned_at` and removes it. "
      "`legacy_default_warned` marks a decision from before the card fields whose free-text default `record` warned about, once. "
      "No login or address is ever written.")),
    (("verify_mode",), "plan",
     ("`session` (the default) or `ci:<name>`. `ci:<name>`: the CI run on the pushed head is the verifier. GitHub: "
      "`<name>` is a workflow file name or workflow name. GitLab: `pipeline` for the whole pipeline, or a job name.")),
    (("verify_kind",), "plan",
     ("`code` (default), `schema` or `design-doc`. Selects the verifier's method text and the pass level: `code` "
      "closes on `artifact-verified` or `test-verified`; the other two only on `artifact-verified`. Unset means the "
      "config's `verify.kind`.")),
    (("started_at", "session", "model", "attempt"), "`launch`, `adopt`",
     ("The current attempt, and when it started (UTC, ISO 8601; a task from 0.27.2 or older has a local string). "
      "`adopt` writes `session=adopted` and no `model`.")),
    (("sessions",), "`launch`, `verify`, `adopt`",
     ("A JSON list with one entry per session `run.py` started: `{\"id\", \"kind\" (task or verify), \"attempt\", \"name\", "
      "\"worktree\"}` (a verifier in the task worktree has `\"worktree\": \"task-<id>\"` and its own name "
      "`verify-<id>-<n>`; its identity is that name, not the folder), and `\"sessionId\"` (the full id that `--resume` needs) when the `claude "
      "agents` row had one. Every entry that `run.py` starts also has `\"plugin\"`, the agentic-team version of the "
      "`run.py` that started it (from `plugin.json`), and a worker's entry from `launch` has `\"cause\"`: why the "
      "attempt started, one of `first`, `review-fix` (a verifier's `verify-failed` verdict on a PASS), `ci-fix` (the "
      "same from a CI run), `rebase` (a `round`), `retry-issues` (the worker reported `ISSUES` or `BLOCKED`), "
      "`retry-stopped`, `retry-died`. `launch` derives it from the rows of the attempt before it, and leaves it out, "
      "with a note in the `launched` line, when they do not say (a stuck session, an abandon for another reason); "
      "`launch --cause <cause>` sets it. `record` adds `\"usage\"` (`{\"out\", \"in\", \"cache_read\", \"cache_write\"}`: the "
      "tokens summed over the session's transcript without the messages of the sessions it resumed, and `\"partial\": "
      "true` when a session of its chain was lost) once the session is no longer live and its transcript is found; an "
      "entry whose transcript cannot be read is tried again by the next `record`. The merge, `abandon` and `drop` fill `usage` of every "
      "session they can read. `id` is the short id that `claude "
      "--bg` printed, checked against `claude agents`. `launch` and `adopt` add `\"role\"`, `\"tier\"` and "
      "`\"verify_kind\"` (see [Roles](roles-and-briefs.md#roles)); an adopted attempt has an entry with these and no "
      "`\"id\"`. A revision's resume adds an entry with the new id, the same name, `\"resumed_from\"` (the old id) and "
      "`\"revision\"`. On a GitHub backend that keeps `sessions` local, a task in progress with an attempt and no "
      "`sessions` key lost it with this machine's cache (see [When the local cache is "
      "lost](github-backend.md#when-the-local-cache-is-lost)).")),
    (("launching",), "`launch`, `round`, `verify`",
     ("`{\"attempt\", \"at\", \"event\", \"entry\", \"keep\", \"unset\", \"base\", \"seen\", \"failed\"}`: written before a session starts, "
      "removed by the write that records it. `seen` has the attempt's result rows at that time; `failed` says that the start failed. It stays when the command died in between: the next command on the task, or `record`, settles it (see "
      "[Launch](lifecycle.md#launch)).")),
    (("merge_requested",), "`close`, `record`, `pr-merge`",
     ("`{\"head\", \"by\"}`: written before a merge that `run.py` makes, so that a crash before the merge record does not read as the "
      "operator's merge. `by` is `manager` or `pr-manager`. A member of a batch also has `batch`, the `{\"number\", \"head\"}` of "
      "the combined request: when that is merged at that head, `record` records the member as merged. The merge record, a "
      "refused merge of the same command, a new attempt and a new pushed head remove it.")),
    (("merge_hold",), "`close`, `record`",
     ("`{\"hits\", \"patch_id\", \"head\", \"decision\", \"state\"}`, with `labelled` and `posted` for the request: a merge rule holds "
      "the change. `state` is `pending`, `approved`, `back`, or `past` for a change that merged without the approval. The approval "
      "is the newest answer to the decision, for that `patch_id` and those hits. `sent_back` is the answer that `record` turned "
      "into a failed verdict: the next `close` asks again. See [Merge rules](merge.md#merge-rules).")),
    (("hold_for", "hold_patch"), "`close`, `record`",
     ("On a decision that `run.py` opened about a held change: the task id and the id of the diff that the answer is for. "
      "`hold_for` is `orders` on a decision about the values of the orders.")),
    (("hold_values",), "`record`, `close`, `launch`",
     ("On a decision about the orders: the `MERGE:` level and the `[merge_rules]` values that it asks for. The newest such "
      "decision that the owner approved holds the approved values. See [Who may loosen the "
      "orders](merge.md#who-may-loosen-the-orders).")),
    (("opened_by",), "`record`, `close`, `launch`",
     ("`run.py` on a decision about the orders that it opened. `record` prints a `warn` line about one without it.")),
    (("tests_may_change",), "you (`add --meta`, `tg edit`)",
     ("`true`, or a list of globs: existing tests this task may modify, delete or rename, and test configuration it may touch, "
      "without a hold. The owner decides it. The worker and verifier briefs name them.")),
    (("base",), "first `launch`, `adopt`",
     "The commit the task branch forked from. Written once; a retry keeps it. The verified change is `base..Head`."),
    (("target",), "`launch --base <branch>`, `adopt --pr`",
     "The branch the change merges into when it is not `merge.base`."),
    (("verdict", "verdict_ref", "tokens"), "`close`",
     ("`artifact-verified`, `test-verified`, `check-only`, `verify-blocked`, or `verify-failed`, tied to the worker's "
      "`Head:` commit SHA (or to output checksums when the output is outside git). `verdict_ref` moves to the new "
      "head after an accepted rebase. `tokens` is `\"<out>/<in>\"`, from the transcripts of the attempt's worker "
      "sessions (a revision's resume counts with the session it resumed, each message once); the cache counts are "
      "printed on the `tokens` event line. When there are none, that line names the reason (no session id, folder not "
      "found, no matching transcript); a full session id is also looked up in the other project folders under "
      "`~/.claude/projects`.")),
    (("ci_refs",), "`verify`, `close`, `abandon`, `round --cancel`, merge",
     ("A JSON list `[{\"ref\", \"head\", \"attempt\"}]` of the scratch branches that `verify --ci-ref` pushed for CI runs. "
      "A passing `close`, `abandon`, `round --cancel` and a recorded merge delete the branches on the remote and the "
      "key; one that could not be deleted stays listed.")),
    (("pr",), "publish, `adopt`",
     "The request number (GitHub PR number, GitLab MR `iid`)."),
    (("pr_branch",), "publish, `adopt`",
     "The branch on the remote that the request's head is. Default: `[merge] branch` filled in for the task."),
    (("mailbox",), "`answer`, `steer`, `record`",
     ("A JSON object `{\"<row id>\": {\"kind\", \"attempt\", \"via\" (socket, resume or pending), \"filed\", \"at\", \"tries\", "
      "...}}` for each `answer` and `steer` row that `run.py` filed, plus `{\"kind\": \"ask\", \"seen\": true}` for an ask "
      "that `record` printed. The delivery state of a message is meta, not a row, so a retry adds no row. `launch` "
      "drops the entries of earlier attempts; `cleanup` of a merged task and `abandon` remove the key.")),
    (("mailbox_ids",), "`answer`, `steer`",
     ("`{\"<attempt>\": [row ids]}`: the answer and steer rows that `run.py` filed, which nothing prunes. A later brief "
      "pastes only these from an earlier attempt, so a row that a worker filed `--by manager` is never carried as the "
      "Manager's. `abandon` keeps it; the cleanup of a merged task removes it.")),
    (("cleanup_kept",), "`cleanup`",
     ("A JSON object `{folder: reason}` for the worktree folders of a merged task that `run.py` kept, so `record` "
      "repeats a `kept` line only when its reason changes.")),
    (("pushed",), "publish, `adopt`, `record`",
     ("The request head SHA as `run.py` last pushed it or last saw it merged. The lease for every later push and the "
      "guard for every merge.")),
    (("host_rebase",), "`close`",
     ("The `pushed` head that `close` asked the host to rebase. It stays while the outcome is open (the host failed "
      "or is still busy), so that `record` reports a new head as `pr-rebased`, not as `pr-changed`, and the next "
      "`close` checks it. `close` removes it when the outcome is known.")),
    (("caught_up_from",), "`close`",
     ("The local branch's head when the host first rebased the request. The local branch and worktree stay there. "
      "`close` does not push it back over the host's head, and cleanup counts it as merged.")),
    (("merged_at", "merged_by"), "`close`, `merged`, `record`",
     ("Set when the task's branch is confirmed merged, in the same write as `phase=merged`, before `tg done`. "
      "`merged_by` is `manager`, `operator`, `pr-manager` or `no-change`. In `pr` mode `record` sets them from the request "
      "state.")),
    (("cost",), "`close`, `merged`, `record`, `abandon`, `drop`",
     ("What the task took, written once: in the same write as `merged_at`, with `abandoned`, or at the end of a `close` outside git. `task` and `verify` are the tokens of "
      "the worker and the verifier sessions, subagents and the advisor tool included, as `[output, input, cache read, cache write]`; "
      "`causes` is the part of each later attempt's cause. With them: `at`, `outcome` (`merged`, `abandoned` or `dropped`), "
      "`tier`, `role`, `kind`, `model` (the one that gave most of the workers' answers), `attempts`, `revisions`, `asks`. "
      "`partial` is true when a transcript was missing, damaged or over 256 MiB, or a session still ran; no `task` and `verify` when "
      "none was read. A launch or `adopt` after an abandon removes it. See [Cost per merged task](operations.md#cost-per-merged-task).")),
    (("phase",), "`launch`, `adopt`, `verify`, `record`, `close`, `stop`, `merged`, `abandon`",
     ("Where the task is: `running` (a worker runs), `stopped` (the attempt ended with no report: `STOPPED`, `DIED`, "
      "or the Manager's `BLOCKED`), `reported` (the worker filed its result), `verifying` (a verifier or a CI run "
      "checks it), `verdict_failed` (a verdict that did not close it), `awaiting_merge` (closed, in progress until "
      "its change is merged), `merged` (merged, or closed with nothing to merge; done), `abandoned`. `record` writes "
      "it for a task that has none, from `abandoned`, `merged_at`, the status, `verdict`, `verdict_ref` and the "
      "result rows, and keeps the first four in step with the result rows. A done task that is merged (or closed with "
      "nothing to merge) and has no phase gets none written: `run.py` derives `merged` when it reads it. A done task "
      "whose stored phase is one of the first four (an older `run.py` closed it after a newer `record` wrote the "
      "phase) is derived again from those fields, as if it had none. When the stored phase and those fields disagree "
      "on anything else, `record` prints `phase-mismatch` and leaves the task alone until you fix the meta. Every "
      "change goes through the table `TRANSITIONS` in `run.py`; an event with no row for the task's phase stops the "
      "command with an internal error, except in `record`, which prints `transition-error` for that task, goes on "
      "with the others, and exits 1.")),
    (("gates", "merge"), "`close`, `record`, `merged`, `abandon`",
     ("Taskgraph's completion gates (`tg gate`, Taskgraph 1.19.0). `run.py` owns the gate `merge` and sets it while "
      "the task waits for its merge: label `merge of <branch>` with no ref (local mode, or pr mode before the request "
      "opens), else `PR #<n>` or `MR !<n>` with the request URL as ref. `run.py` clears it, with `tg gate <id> merge "
      "--clear`, in the merge record before `tg done`, and in `abandon`. A task that is done in Taskgraph (closed by "
      "0.18.0) gets no gate. Other gates on the task are not `run.py`'s.")),
    (("abandoned",), "`abandon`, `drop` of a task in progress",
     ("The reason code: `died`, `tool-error`, `stuck`, `failed`, `scope-wrong`, `superseded`, `operator` or `cancelled` (0.27.2 "
      "and older also wrote `unknown`). Only this marker lists a task as abandoned.")),
    (("abandoned_why",), "`abandon`, `drop` of a task in progress",
     "The `--why` text of the abandon. `launch` removes it with `abandoned`."),
    (("round", "round_from", "round_verdict", "round_onto"), "`round`",
     ("A round in flight: its kind (`rebase`), the verified head it started from, that head's verdict, and the target "
      "commit of the kind. A passing `close`, `round --cancel`, and the merge of the request during the round remove "
      "them; `launch` after an `abandon` removes them too.")),
    (("rounds",), "`round`",
     "How many rounds the task has had; `[rounds] cap` limits them without `--attempt`. Never removed."),
    (("revision",), "`revise`",
     ("How many revisions the current attempt has had (see [Revisions](lifecycle.md#revisions-fix-in-place)). "
      "`launch` and `round` remove it.")),
    (("revisions",), "plan",
     ("The revisions one attempt of this task may have; overrides `[verify] revisions_per_attempt` (`0` turns them "
      "off for the task).")),
    (("premise", "premise_for"), "`launch --premise`, `revise --premise`, `--no-premise`",
     ("The premise of a fix after two failures on one blocking category (principle attack-the-premise), and the id of the newest failing "
      "row it was written for. `premise` is the Manager's one sentence, or `none: <why>` for `--no-premise`. A fresh attempt's brief carries "
      "it as a PREMISE line while `premise_for` is the newest failing row; a revision's finding steer carries it as `P0: premise: ...`. "
      "`launch` and `revise` refuse while `record` shows a `premise-hint` newer than `premise_for`.")),
    (("lesson_class",), "plan (the retro playbook)",
     ("On a retro decision card and on the task that carries out its answer: the class key, such as `finding:stale-ref`. `lessons` reads "
      "the newest card of a class: a card answered `C` keeps the class `declined` until 2 new cases.")),
    (("maintenance",), "`record`'s next step",
     ("On a maintenance task: `verify-skill`. `record` prints `maintenance-due verify-skill` while no such task is open and none was done "
      "within `[maintenance] verify_skill_days`.")),
]

# (keys, why): the class of each key is config.RUNTIME_META's, or "on the issue" for a key it does not list
META_WHY: list[tuple[tuple[str, ...], str]] = [
    (("sessions",),
     ("The ids and `--resume` ids of this machine's `claude agents` rows; rewritten at each launch, verify "
      "and recorded row. Another machine cannot use them.")),
    (("session",),
     "The newest worker session's name: this machine's report file name and the `status` line."),
    (("cleanup_kept",),
     "Why this machine kept a worktree folder; it only stops `record` from repeating a `kept` line."),
    (("host_rebase",),
     "A host rebase that this machine's `close` asked for and has not seen end; most `close` runs set and remove it."),
    (("mailbox",),
     "The delivery state of each answer and steer (socket, resume, pending, tries); it changes at each delivery try."),
    (("mailbox_ids",),
     ("Which answer and steer rows this machine's `run.py` filed. Only this machine's `run.py` and its workers, which "
      "read the same cache, check it.")),
    (("tokens",),
     "Shown by `status` and the report; nothing acts on it."),
    (("model",),
     ("The current attempt's model, for `status` and for the verifier's model; read on this machine, where the cache "
      "already holds it.")),
    (("started_at",),
     "Shown by `status`; written at each launch."),
    (("attempt", "phase"),
     "Every command reads them; another machine or a person must see where the task is."),
    (("launching", "merge_requested"),
     "The command after a crash must see that a launch or a merge of `run.py` was under way."),
    (("base", "target"),
     "The verified change is `base..Head`, and `target` is where it merges; written once."),
    (("verdict", "verdict_ref"),
     "`close`, `record` and the merge read them back."),
    (("pr", "pr_branch", "pushed", "caught_up_from"),
     ("The request, the lease for each push and the guard for each merge; `close` and `record` read the full SHAs "
      "back.")),
    (("merged_at", "merged_by"),
     "The merge record; written once."),
    (("cost",),
     "The report of another machine must have it, and the transcripts are only here. It goes with the merge record, so it is no extra edit."),
    (("merge_hold", "hold_for", "hold_patch", "hold_values", "opened_by", "tests_may_change"),
     "What holds a change, the question it asks and what it allows: another machine and a person must see them; none is local."),
    (("round", "round_from", "round_verdict", "round_onto", "rounds"),
     "`close`, `record` and `round --cancel` read them back, and another machine must see that a round runs."),
    (("revision", "revisions"),
     ("`record`, `verify` and `close` read `revision` back, and another machine must see that a revision runs; "
      "`revisions` is a plan key, like `risk`.")),
    (("abandoned", "abandoned_why"),
     "The only marker of an abandoned task, and its reason."),
    (("ci_refs",),
     "The scratch branches on the remote that a passing `close` or `abandon` must delete, from any machine."),
    (("gates",),
     "Written by `tg gate`, not `--meta`; the issue shows the open merge gate."),
    (("workflow", "workflow_record", "stage", "stage_part", "stage_origin", "split_declined", "workflow_notes", "approval_id",
      "approval_for", "approval_stage", "approval_level", "approval_state", "on_timeout", "due_at", "decide_by", "default",
      "opened_at", "approval_outcome", "approved_by", "answered_at", "stage_state", "skipped_why", "replaced_from", "replaced_by"),
     "Another machine must see the workflow and where each stage and approval stands; none of them is local."),
    (("options", "recommended", "long_term", "context", "asked_by", "decided_choice", "decided_by", "decided_at", "decided_row",
      "decided_delivery", "decided_seen", "needs_replan", "replanned_row", "replanned_at", "legacy_default_warned"),
     "The card and the answer of a decision: another machine, and the Taskgraph page, must see them."),
    (("premise", "premise_for", "lesson_class", "maintenance"),
     "Another machine must see the premise a fix round got, which retro cards exist, and whether a maintenance task is open; none is local."),
]

# (kind, status, written by, meaning)
RESULT_KINDS: list[tuple[str, str, str, str]] = [
    ("`task`", "`PASS`, `ISSUES`, `BLOCKED`", "The worker, at the end of its work",
     ("The report: Task, Status, Branch, Head, Worktree, Ran, Proof, Evidence, Files, Issues, Asked, Deviations, Follow-ups, "
      "Checkpoint. `Asked:` lists the ask ids an `ISSUES` or `BLOCKED` report relied on, or says `none: <one-line "
      "reason>` (see [Messaging](messaging.md#messaging), Ask first). Each `Follow-ups:` line is `<label>: <path or "
      "question>: <why>`, with a label from `caller`, `doc`, `test`, `other`, `found`, `split` (`split: timebox: "
      "<what remains>`), `design` (`design: <question>: <why>`: a design question that an earlier stage should answer; on a "
      "workflow stage `record` prints an `escalation-hint`), `lesson-warn` (`lesson-warn: <class>: <command>: <first failing "
      "line>`: a check of `.claude/agentic-team/lessons.md` that is in its warn period failed; `check-report` prints the line to add; "
      "it blocks nothing and the Manager does not triage it) and `flake` (`flake: <check>: <the failing run and the passing rerun>`: a check that failed "
      "once, not plainly because of the change (a timeout, a network error, a test order problem), and passed on one "
      "rerun with no change; the status stays `PASS`. A failing check that runs code the task changed is not a flake "
      "unless it also fails on the base. A verifier writes a flake as a `flake:` follow-up, not a `blocking:` "
      "finding); a `leftover ...` line keeps its own form. A verifier also uses `decision:`, `nonblocking:` and `lesson-warn:`. The "
      "Manager triages a `flake:` line like any follow-up: a task to fix the flaky check, or won't-fix with a reason.")),
    ("`task`", "`DIED`, `BLOCKED`", "The Manager (`--by manager`)",
     ("`DIED`: a session that ended with no result. `BLOCKED`: a session stopped while waiting on a permission "
      "prompt; the body has the session, worktree, the item waited for, the model, and the last output. A worker "
      "report that `record` recovered keeps the worker's own status.")),
    ("`task`", "`STOPPED`", "The Manager",
     ("A worker that `stop` stopped (a second row carries the WIP commit `Head:`), or a worker session `close` "
      "stopped. A `Reason:` line says why: `pause` (a `STOP` line was set), `recover` (no `STOP` line), `close`, or `escalated` "
      "(`stage escalate` stopped an attempt that had reported, after it committed the WIP: one row, with the `Head:`). "
      "Only `Reason: pause` and `Reason: escalated` keep the attempt from counting toward the cap; a row with no `Reason:` line counts.")),
    ("`task`", "`ABANDONED`", "The Manager",
     "A session `abandon` or `drop` stopped: `Abandoned: <reason>` and `Why: <text>`."),
    ("`task`", "`PASS`", "The Manager",
     "The evidence for an adopted task (`Worktree: None`, `Ran: not stated (adopted)`)."),
    ("`verify`", "`PASS`, `ISSUES`, `BLOCKED`", "The verifier or the Manager",
     ("The verifier files the same report plus a `Verdict:` line. A report that `record` recovers is filed under the "
      "verifier's name. The Manager files its own verdict for a `risk=low` task, and `BLOCKED` for a verifier stopped "
      "while waiting on a permission prompt before it filed a verdict. A `BLOCKED` row has no `Verdict:` line, so it "
      "does not hide a verdict filed before it.")),
    ("`ask`", "`OPEN`", "The worker (`--by` its session name)",
     "A question for the Manager: `Question:`, `Options:`, `Default:`, `Blocking: yes|no`, `Why:`."),
    ("`answer`", "`ANSWERED`", "`run.py` (`--by manager` or `operator`)",
     "`Re: #<ask id>`, `Answer:`, `Source: manager|operator|default|decision #<id>`."),
    ("`steer`", "`SENT`", "`run.py` (`--by manager` or `operator`)",
     ("`Steer:`, `Kind: info|redirect|wrap-up`, or `Kind: finding` with `Revision: <r> (verify #<row>)` and one "
      "`F<n>: blocking: ...` line (or `F<n>: blocking[<category>]: ...`) per blocking line of the verifier's row that "
      "`revise` relays.")),
    ("`check`", "`OK`, `MISSING`, `NOT-CHECKED`", "`run.py depcheck` (`--by manager`)",
     ("The dependency check before a launch: `Check: dependency`, `Verdict:`, and the subagent's answer. Its "
      "`attempt` is the attempt that the check is for.")),
    ("`check`", "`PROCEED`, `CHANGE`, `STOP`", "`run.py advise` (`--by advisor`)",
     ("The advisor's verdict at a decision point (`[advisor] mode = \"agent\"`): `Check: advisor`, `Point: 1|2|3|4`, and the "
      "subagent's `Verdict:`, `Deciding fact:` and `Evidence:`.")),
    ("`triage`", "`TASK`, `ISSUE`, `DISMISSED`", "`run.py triage` (`--by manager`)",
     ("Where one `Follow-ups:` line of a result went: `Row: <result id>#<line>`, `Line:`, `To: task <id>|issue "
      "<n>|dismissed`, `Why:`.")),
    ("`revise`", "`OPEN`", "`run.py revise` (`--by manager`)",
     ("The start of a revision: `Revision:`, `From: verify #<row>`, `Head:` (the head the verifier judged), "
      "`Verifier:`, `Worker:`. The rows of the attempt after it are the revision's: a revision adds a second task row "
      "and a second verify row to the attempt.")),
    ("`decision`", "`DECIDED`, `DEFAULTED`, `OVERRIDE`, `REPLANNED`", "`run.py decide` (`--by operator`; `run.py` for the default; `manager` for the re-plan)",
     ("The answer of an operator decision. `Choice:` (an option key, or `custom`), `Label:`, `Via:` (`page`, `manager`, `cli`, `default`) "
      "and `At:`, then the text in an indented `Note:`, `Custom:` or `Plan:` block, so no line of the text can start a field. The lowest "
      "row id of status `DECIDED` or `DEFAULTED` is the answer; `OVERRIDE` is a later answer that changes nothing else; `REPLANNED` is "
      "the Manager's plan after a custom answer. No login is written.")),
    ("`ack`", "`SEEN`", "The worker",
     ("`Re: #<message id>`, `Action:` (one line); the ack of a `finding` steer adds one `F<n>: <action>` line per "
      "finding. The only proof that a message was delivered.")),
    ("`verify`", "`PASS`, `ISSUES`, `BLOCKED`", "`ci`",
     ("The CI run on the pushed head, in `verify_mode = ci:<name>`: `Verdict:`, `Workflow:`, `Run:`, `Head:`, "
      "`Branch:`, `Conclusion:`.")),
]

# What each run.py command does; the options come from the parser
COMMAND_DOCS: dict[str, str] = {
    "launch": ("Renders the brief, creates the task worktree at the base (or continues in it on a retry), starts the worker, "
     "and records `session`, `model`, `attempt`, `sessions`, `started_at`, and, on the first launch, `base`. Options: "
     "`--keyword`, `--tier`, `--model`, `--effort`, `--attempt`, `--base <sha|branch>`, `--cause "
     "<cause>`, `--premise <sentence>`, `--no-premise <why>`, `--dry-run`. It refuses (exit 2) while `record` shows a `premise-hint` and "
     "neither premise option is given. A rerun after a crash between the worker's start and its record adopts "
     "that session (see [Launch](lifecycle.md#launch)). It records the `plugin` version and the `cause` of the attempt in its `sessions` entry "
     "(see `sessions` in [Task metadata](reference.md#task-metadata)). If an open task already has a live session, it "
     "records the start instead (`repaired`). It stops a session of the task that is idle with its work filed, or a "
     "worker that waits on a prompt after its result (`stopped-idle`), instead of refusing. It refuses a task in a "
     "round (`round <id> --cancel` ends it)."),
    "adopt": ("Brings a branch started outside `run.py` under the Manager. Options: `--branch`, `--head`, `--pr`, `--base`. It "
     "launches nothing."),
    "verify": ("Starts a verifier for a `PASS` result, pinned to its `Head`, in the task worktree (read only) or a folder of "
     "its own (`[verify] seat`; `seat-fallback` says why it took its own folder). In a revision it resumes the "
     "attempt's kept verifier with a revision brief, or starts a new one in the same seat when that verifier is gone. "
     "Options: `--ref`, `--result`, `--model`, `--effort`, `--again`, `--ci-ref` (push the worker's "
     "`Head` to the scratch branch `ci-<id>-<attempt>` for the verifier to judge its CI runs; pr mode), `--dry-run`. "
     "In CI mode (`verify_mode = ci:<name>`) it pushes the branch and finds or starts the CI run instead of a "
     "session."),
    "revise": ("After a verifier session's `verify-failed` verdict with `blocking:` lines, or a held change the owner sent back, files a `revise` row, sets "
     "`revision`, moves the phase to `running` with no verdict, files one `finding` steer that lists the blocking "
     "lines as `F1` to `Fn` and wakes the attempt's own worker session: a revision (see "
     "[Revisions](lifecycle.md#revisions-fix-in-place)). Refused while `record` shows a `premise-hint` and neither `--premise` nor `--no-premise` is given (`--premise` adds a `P0: premise: ...` "
     "line to the steer, which the worker's ack must name like each `F<n>`). Refused when no revision is possible (the message names the "
     "old path, `launch` or `abandon`), under a STOP order (exit 3), while the verifier still works, and on a full "
     "session cap. Prints `revised`, and `verifier-leftovers` when it stashed the verifier's changes."),
    "lessons": ("The retro read: groups the recorded mistakes into classes with no model and no network, and says what enforces each class. "
     "A case is one recorded mistake with a key: a verifier's `blocking[<category>]:` line (`finding:<category>`), a worker `ISSUES` report "
     "(`issues:<role>`), a `flake:` or `found:` follow-up, a `Deviations:` line (`deviation:<label>`), a dismissed follow-up, an operator "
     "steer or answer, a decision override or custom answer, a workflow override, an abandon. A class is a key with 2 or more cases "
     "from 2 or more distinct tasks (a decision counts as its own task). Statuses, from `.claude/agentic-team/lessons.md` and the retro "
     "cards: `new` (no row), `enforced` (a row and no case after its `Since`), `recurred` (a case after it; for a check, after the day it armed), `declined` (the newest card "
     "was answered `C`, fewer than 2 cases since), `withdrawn` (the row's Level), and `warn-period` (a check whose `Warn until` is ahead: "
     "its `lesson-warn:` hits, each with how its attempt ended: passed review, failed review or open; the Manager judges each hit). The default is every row; `--json` prints "
     "`{since, rows, tasks, classes, singles, warnings}`. See [Lessons retro](operations.md#lessons-retro)."),
    "prime": ("The restart read of a new Manager session; run it in the Manager session only, before `record --manager`. It writes this "
     "session's id to `.agentic-team/manager-session` as `record --manager` does (and prints `replaced Manager session <old>` when it "
     "replaced another id), and nothing else: no row, no meta, no lock, no code host call. It then prints, state first and in under "
     "20,000 characters: the session id; each task in flight (or closed and waiting for its merge, abandoned ones left out) as `record` "
     "prints it, with the same events and `next:` steps, because it runs `record`'s own per-task code with every write held back (a "
     "step that would act, or needs the code host, shows as `record acts here`, with `next: run.py record`; the report checks of a "
     "PASS are not rerun); the open decisions; the open asks; in `pr` mode the head and the length of the pr-manager's queue "
     "(`.agentic-team/pr-queue.md` itself is not printed); the time of the previous `record`; and `standing-orders.md` and "
     "`manager-orders.md`, each cut at 6,000 characters with its path when longer. The state is cut to fit (a section says how many "
     "lines it leaves out); the orders never are. It reads Taskgraph, local files, git and `claude agents`. When Taskgraph cannot be "
     "read it prints `state unavailable: <error>`, the session line and both orders files, and exits 0. The skill "
     "`agentic-team:manager` runs it first; the compaction hook tells the Manager to run it. See "
     "[Restarting the Manager](operations.md#restarting-the-manager). `--json` prints `{project, session, replaced, state_error, "
     "tasks, text}`."),
    "record": ("Reads the queue and prints one line per event: results that arrived, dead, stuck, and stopped sessions, "
     "verdicts, merges, open decisions, free slots, and ready tasks. In `pr` mode it also reads the request state, "
     "the CI runs, and merges. For decisions it applies the deadline default of each open operator decision whose `default` "
     "is not `hold`, finishes an answer whose state was not written, and prints each answer once (`decided`, `decision-override`, "
     "`decision-replanned`), the `needs re-plan` line of a custom answer at every drain, and `decision-closed-unanswered`. It also "
     "prints `premise-hint` while a task has failed twice on one blocking category or reported `ISSUES` twice, `lesson-warn` once for "
     "each new `lesson-warn:` follow-up, `lesson-armed` once when a check leaves its warn period, `retro-due` and `maintenance-due` "
     "(see [Lessons retro](operations.md#lessons-retro)), and `model-changed` once when a tier gets an alias or a model that it never had "
     "(see [After a model change](operations.md#after-a-model-change))."),
    "session": ("The session provider that Taskgraph calls (see [Decisions and the session view](operations.md#decisions-and-the-session-view)): "
     "reads a JSON request on stdin, `{\"version\": 1, \"tasks\": [<ids>], \"tail\": 40, \"max_chars\": 600}`, and prints one JSON reply "
     "with each task's sessions: status, `waiting_for`, model, times, the redacted tail of the local transcript, and for a worker the `proof` of its newest report (at most 3 `Proof:` lines as `kind`, `text` and `ref`). "
     "It leaves out the Manager's own session and writes nothing. Exit 2 for a request it refuses."),
    "decide": ("Records the answer to an operator decision: the page, the Manager and the deadline default all use it. Takes "
     "`locks/decision-<id>.lock`, reads the decision again, adds the `decision` row (the lowest id wins), writes the meta and "
     "notes, runs `tg done`, and only then rings the Manager's socket. Exit 0 `recorded`, 2 `refused`, 3 `already_decided`, 4 `closed`, "
     "5 `defaulted` (with `--json`, the object `{\"state\", \"needs_replan\", \"delivery\", \"row\", \"winner\", \"message\"}`). `--custom-file` is "
     "the owner's own answer: the decision then waits as `needs re-plan` until the Manager's `--replanned`. `--override` files a "
     "later answer as an `OVERRIDE` row and changes nothing else. See [Decisions and the session "
     "view](operations.md#decisions-and-the-session-view)."),
    "close": ("Records the verdict and tokens, stops the task's live worker and verifier sessions, and merges, pushes and "
     "opens a request, or lists the branch as ready to merge. A passing verdict sets `phase=awaiting_merge`, and the "
     "task stays in progress until its change is merged; a verdict that does not pass sets `phase=verdict_failed`. "
     "Accepts a rebased branch with the same change. Options: `--verdict`, `--ref`, `--ran`, `--override-verifier`. "
     "Rerun it on a task that waits for its merge: it resumes at the merge or the push. In `pr` mode it posts the "
     "verdict as a comment on the request (`commented`, or `comment-failed`), and it catches up a request that is "
     "behind its target (`[merge] catch_up`). A task whose branch holds no commit beyond its base is recorded as "
     "merged (`merged_by=no-change`) without a merge, a push or a request. In a round, a PASS with the same change as "
     "the verified head and no verifier verdict keeps the round's old verdict (a `Carried:` row). It refuses a passing "
     "`--verdict` for the first 5 code tasks of a tier on a new model that have no verifier verdict (see "
     "[After a model change](operations.md#after-a-model-change))."),
    "round": ("Starts a new attempt of a task that waits for its merge, on the same branch and request: kind `rebase`, for a "
     "change that conflicts with its target. Options: `--keyword`, `--tier`, `--model`, `--effort`, "
     "`--attempt <n>` (also lifts `[rounds] cap`), `--dry-run`. `round <id> --cancel` ends a round: the task waits "
     "again at its verified head. Prints `round-started` or `round-cancelled`. See \"Round\" under [Merging through "
     "pull or merge requests](merge.md#merging-through-pull-or-merge-requests)."),
    "pr-merge": ("The one way the pr-manager merges, in `pr` mode. `pr-merge <n> --head <sha>` merges one request; with "
     "`--member <n>:<sha>` for each task it merges a combined request. It refuses under `STOP`, without an approved `MERGE:` "
     "line, when the request is not at the head given, when a task does not wait for its merge with a passing verdict, when a "
     "member's sha is neither the verified head nor a rebase of it, when a member's own diff is held and the owner has not "
     "approved that diff, when a combined request holds anything but its members merged in the order given (name them in the "
     "order the branch has them), and when two tasks share one request. It writes `merge_requested` on each member's task (`by`: `pr-manager`), then merges with "
     "`--match-head-commit`. A rerun on a request merged at that head succeeds. `--method` overrides `[merge] method`."),
    "merged": ("Records that the operator merged a task branch (`--by operator`, the default), marks the task done, then "
     "removes its sessions and worktrees."),
    "stop": ("Stops a worker and files a `STOPPED` result. The row says `Reason: pause` when the standing orders' first line "
     "is `STOP`: a pause, which does not use an attempt. Else it says `Reason: recover`: a stop that recovers a quiet "
     "or broken session, which counts as an attempt."),
    "abandon": ("Marks a task abandoned after attempt 3 failed, and stops the task's live worker and verifier sessions. "
     "`<reason>` is a code: `died`, `tool-error`, `stuck`, `failed` (the attempts failed on their merits), "
     "`scope-wrong` (the brief, SCOPE or a dependency was wrong), `superseded` (another task or request replaces it), "
     "or `operator` (the operator dropped it); `stage cancel` abandons with `cancelled`, which no command line takes. `--why` is required: one line of free text, stored in the meta "
     "`abandoned_why`, the `ABANDONED` row (`Abandoned:`, `Why:`) and the `abandoned` line. `unknown` is gone; a "
     "missing `--why` is refused. It also drops a task that waits for its merge: its branch stays unmerged, and in "
     "`pr` mode its request stays open on the host for the operator to close."),
    "drop": ("Retires a task that will not be done: the task stays in Taskgraph as `dropped`, with the reason (`tg drop`). `--why` is "
     "required, one line. The drop is written first, so that Taskgraph's own check of the dependents refuses before anything stops. "
     "A task in progress then ends as `abandon` does (`operator` as the reason code): its live worker and verifier "
     "sessions stop, and its mailbox, verifier folders, scratch, proof, `ci_refs` and merge gate are cleaned up; the line names the "
     "worktrees kept and the request left open, for the operator to remove or close. An open task has nothing to stop. It refuses, "
     "with nothing changed and sessions left running, a task that another task that is not done or dropped waits for, in any project (Taskgraph's message "
     "names them, exit 2), a stage of a workflow instance (re-plan the instance with `stage replace` or `stage cancel`), a summary or "
     "milestone, and a task that is done, dropped already, or merged and not yet done (`record` finishes it). `abandon` keeps its "
     "meaning: an attempt failed and may be retried; `drop` ends the task."),
    "add": ("Creates a task and settles its dependencies in the same call. It passes `--notes` (or the text of `--notes-file`), `--meta`, `--type`, "
     "`--parent`, `--start`, `--due`, `--promised` and `--priority` to `tg add`, and needs exactly one way of "
     "settling dependencies: `--depends <ids>` and/or `--blocks <ids>`, or `--independent \"<reason>\"` (recorded as "
     "meta `independent`). Without one it refuses (exit 2). An operator decision (`--type decision --meta decider=operator`) also needs "
     "its card: 2 to 6 `--option KEY=LABEL`, `--recommend`, `--default` (an option key or `hold`), `--long-term`, `--due-at` and a description "
     "(`--context-file <file>` or `--notes`) (see [Decisions](operations.md#decisions-and-the-session-view)). It lists the open and in-progress tasks that may be "
     "related, at most 10, strongest first, as `candidate` lines: `SCOPE overlap` (the write paths of `--meta scope=` "
     "against each task's; a directory covers the paths under it; write the paths a task must not change after `;` or "
     "`；`, or after `不改`, `不要改`, `do not`, `never` or `not:`, and they are not compared; a shared file or a shared "
     "directory of four or more segments is strong, a shallower shared directory is marked `shared directory only` "
     "and `weak` when it is the only reason), `same #<n> reference` (`#<n>` or `gh issue view <n>` in both notes; an "
     "external, decision or milestone shows only for this reason, with its type), and `title words` (two shared words "
     "of four letters or more, or three shared Chinese character pairs; the weakest). Order: strong SCOPE overlap, "
     "same reference, shallow SCOPE overlap, title. A candidate reachable through the given `--depends`/`--blocks` at "
     "any depth reads `linked (via #<id>)`. It prints them when it refuses and when it adds; with "
     "`--depends`/`--blocks` each reads `linked` or `not linked`. An `added` line gives the new id and its links. A "
     "`--type decision` task needs `--blocks` and prints no candidates. With `--workflow <name>` (needs `[workflow_policy] "
     "enabled = true`) it creates a workflow instance in one locked run: the gate runs once for the whole piece of work; "
     "the instance task (meta `workflow`, `workflow_record`; `--blocks` ids wait for it) is the parent of one task for "
     "each required stage and each `--with <stage>`, created with real `--depends` (a root stage takes the external "
     "`--depends`; a later stage depends on each upstream stage and on that stage's approval decision). An optional stage "
     "that is not named in `--with` is left out, as is one in `--skip`; the stages after it depend on its upstream "
     "stages instead. `--meta scope=` and `verify=` are the instance's: the stages that write code use them, a design stage "
     "gets a document path under `[workflow_policy] design_dir`. The notes need a why sentence and `- [ ]` acceptance "
     "lines. A stage whose approval is `manager` or `human` also gets a decision under the instance, due once the stage "
     "merges (see `stage`). One `workflow-added` line lists the stages, the stages left out and the approvals. "
     "`--with` and `--skip` name optional stages only. `--pick \"<a>,<b>\" --seed <n>` replaces `--workflow`: the two typed "
     "answers (a workflow name or `unsure`; the Manager's, then the subagent's from the prompt of seed n+1) resolve to one "
     "workflow: the same name wins; two names take the one with fewer required stages; a name beside `unsure` takes the name; "
     "two `unsure` take `figure-it-out`; `[workflow_policy] when_unsure` changes the unsure rows. The answers, seeds and rule "
     "go into the record, with a `workflow-picked` line. A matching `[[workflow_rule]]` that has `require_stage` forces that "
     "stage on (`--with`), or moves the work to the lightest workflow that has it, and refuses `--skip` of it; each match is a "
     "`workflow-rule` line and a row of the record. An unsure pick or a rule change queues a `workflow-pick` notice when "
     "`notifications.events` lists it, and shows in `status` and the daily digest. See [Workflows](roles-and-briefs.md#workflows)."),
    "stage": ("`approve`: answers the approval decision of a stage of a workflow instance. It refuses while the stage is not "
     "merged. A `manager` approval checks workflow facts only: every `decision:` follow-up of the stage is triaged "
     "(`triage`), and each splittable stage after it is split (`split`) or declined with `--decline-split \"<one line>\"`. "
     "A `human` approval needs `--by operator`, after the owner has answered. `--default` applies the default (approve) of an "
     "approval that is past its due time; it refuses an approval that holds (`on_timeout = \"hold\"`). `record` applies the same "
     "default itself at the due time (`approval-due`), so `--default` is for a Manager that runs it by hand; it refuses before the due time and changes nothing. A split stage has one approval for all its parts: it opens, and can be answered, only when every part has merged, and the triage check reads every part. `--by operator` on a `manager` approval skips the triage and split checks and prints a `warn` line. `split`: adds a "
     "part to a stage whose workflow sets `split: true`, before the stage has an attempt. The first call re-titles the stage's "
     "own task as part 1; each later call creates a part with the same upstream dependencies, and every later stage then "
     "depends on all parts. `--meta scope=` is required. A part whose files overlap a sibling's must name it with "
     "`--depends`. `recheck`: matches the `[[workflow_rule]]` tables again against the SCOPE paths of the stages and the `area` "
     "(a part added by `split` does it too); a rule that is new to the record gets a `workflow-rule` line, and one whose stage "
     "is missing gets the way out. `rechoose <workflow>` (`--by operator`, `--note`, `--with`, `--skip`): the owner's override; "
     "it replaces the stages with those of another workflow, with the rules applied again, only while no stage has started. "
     "It is recorded under `overrides` and is not an adjustment. The changes in flight (see [Workflows](roles-and-briefs.md#changes-in-flight)): "
     "`escalate <type> --before <stage> --why \"...\" [--from-row <result id>[#<line>]] [--rule <name>]` puts a new stage (normally `spec`) "
     "and its approval in front of a stage that is not done: they join the dependencies of every part of it. It is refused past "
     "`[workflow_policy] max_adjustments` (escalations plus downgrades per instance, default 2), for a second escalation of one "
     "type, and when a part of the target has a busy session, a verifier that has filed no row, a merge or a request waiting for "
     "its merge, or an abandon. An attempt that has reported is stopped: its idle sessions stop (a revision can no longer follow), "
     "the WIP is committed, and one `STOPPED` row with the `Head:` and `Reason: escalated` is filed, so `record` reads it before "
     "the verifier and verdict rows and hints `launch`, which waits for the new stage and does not count toward the 3-attempt cap "
     "(the row decides; `launch --cause escalated` only records the cause). `downgrade <stage> --why \"...\"` leaves out an optional stage "
     "(one made by `--with`) that has no attempt and that no rule requires and no escalation added: the stage's upstream tasks and "
     "approvals move to the stages after it, its approval closes (`skipped`), and the stage is done with `stage_state=skipped`. It "
     "counts as an adjustment. `replace <stage>` (only after `stage-orphaned`; at most `[workflow_policy] max_replacements` per "
     "stage, default 1) makes a new task with the same dependencies and approval decision, moves the tasks that waited for the abandoned "
     "one to it and takes the abandoned one out of the instance. `cancel --why \"...\"` (only after `stage-orphaned`) skips every stage "
     "that has not started, abandons every stage that has (its sessions stop), including those in parallel branches, closes every "
     "approval and ends the instance; a task that waits for the instance never starts, and the `workflow-cancelled` line lists it. "
     "`expand (--from-row <result id> | --workflow <name>) [--meta scope=... verify=...]` is for a `figure-it-out` instance once its "
     "investigate stage has merged: it reads the `workflow-plan` block of the report (`workflow: <name>` or `stages: [{id: spec}, "
     "{id: impl, after: [spec]}]`), applies the hard rules that were deferred to it, and creates the stages; every first stage waits "
     "for the investigate stage and its approval. An ad-hoc plan is recorded as workflow `adhoc`. See [Workflows](roles-and-briefs.md#workflows)."),
    "status": ("Prints the status report as Markdown tables. Options: `--since`, `--limit`, `--mark`. A task that waits for its "
     "merge is listed under \"Closed, awaiting merge\" (`awaiting_merge` in `--json`), not under \"In flight\"; it is "
     "listed as done once merged. It also counts the `Follow-ups:` lines of the worker reports filed in the period by "
     "label, with `unlabelled` for a line without a known label (verifier reports, the Manager's `DIED`, `STOPPED`, "
     "`ABANDONED` and `BLOCKED` rows, and `leftover ...` lines are not counted), and gives the mean attempts of the "
     "tasks done in the period. `--json` has them as `follow_ups` and `attempts` (`{\"tasks\", \"mean\"}`). When a "
     "session's token usage is known, the Done and In flight tables gain an `Est. cost` column (see "
     "[Cost in status](operations.md#cost-in-status)). A `Model changed:` line, also with `--brief`, stays until `models --ack`."),
    "roles": ("Lists every task role, one line each: the name, its source (`plugin`, `project`, `project, overrides plugin`, "
     "or `project, extends plugin:<name>`), what it fits, its tier, verify kind and skills. `--json` prints one "
     "object per role. Read only. A broken role file is listed with its error, and the command exits 1, so you see it "
     "before a `launch` fails. See [Roles](roles-and-briefs.md#roles)."),
    "workflows": ("Lists every workflow, one line each: the name, its source (`plugin`, `project`, `project, overrides plugin`, "
     "or `project, extends plugin:<name>`), its description and its stages, in file order, as `prd → ux? → spec → impl* → "
     "test` (`?` marks an optional stage, `*` a stage that may be split). `--json` prints one object per workflow, with each "
     "stage's resolved role, verify kind, approval, estimate and `after`. Read only. A broken file is listed with its "
     "problems, each as `<file>:<line>: <problem>`, and the command exits 1; a problem of `stages.toml` is listed the same "
     "way. `--check` prints only the problems, or one `workflows-checked` line; it is the same check that `config.py check` "
     "runs when `[workflow_policy] enabled` is true or the project has workflow files. `--pick-prompt` prints the prompt that "
     "asks which workflow fits a piece of work (`--title`, `--notes-file`, `--scope`): the task text and the workflows as "
     "`A. <name>: <description>`, with `unsure` among them, in an order that `--seed` fixes; the same seed gives the same "
     "order. `--resolve \"<a>,<b>\"` prints which workflow two typed answers resolve to, and records nothing. "
     "`--stats [--since <date>] [--json]` is the workflow retro: it reads the workflow records from Taskgraph (no model) and prints, per workflow and stage, "
     "instance, completion, adjustment, first-pass verify, stage-time, approval and pick figures, then candidate changes with their evidence; nothing is applied "
     "(see [Running a workflow retro](operations.md#running-a-workflow-retro)). "
     "See [Workflows](roles-and-briefs.md#workflows)."),
    "check-report": ("Checks a report file before a session files it: a `Status:` line with `PASS`, `ISSUES` or `BLOCKED`, a "
     "`Checkpoint:` line, and a label on each `Follow-ups:` line. A leading `- ` or `* ` is ignored; `None` and "
     "`leftover ...` lines pass. With `--acceptance <n>`, a `PASS` report also needs at least `<n>` non-empty lines "
     "under `Evidence:` (the first may sit on the `Evidence:` line; the lines run to the next field; a `None` line "
     "does not count), else the problem is ``PASS needs one `Evidence:` line per ACCEPTANCE line: found <k>, "
     "ACCEPTANCE has <n>``; `ISSUES` and `BLOCKED` reports are not counted, and without the option nothing changes. "
     "Without `--verifier`, an `ISSUES` or `BLOCKED` report needs an `Asked:` line: ask ids (`Asked: #12, #15`) or "
     "`Asked: none: <one-line reason>`, else the problem is ``<STATUS> needs an `Asked:` line: ...``. Prints `ok`, or "
     "one `run.py: <problem>` line per problem on stderr and exits 2. It reads only the file, so it needs no config, "
     "no Taskgraph and no repository; `--json` does not change its output. Each `--warn-check <command>`, with a `--warn-class <key>` "
     "in the same position, is a check of a `lessons.md` row in its warn period: it runs after the `--check` commands and never "
     "refuses a `PASS` for failing, but a failure needs the follow-up `lesson-warn: <class>: <command>: <first failing line>` that "
     "the problem prints. The brief's REPORT section names it with "
     "the session's report file. A worker's brief adds `--mailbox <context file>`: the command then also reads "
     "Taskgraph through that file and names a steer of the worker's attempt that has no ack (if Taskgraph cannot be "
     "read, it behaves as without the option) and `--acceptance <n>` with the number of ACCEPTANCE items of the task. "
     "The brief adds more for a worker: `--base <sha>` (the task's `base` meta, else the attempt's start) with "
     "`--target <ref>` (the fetched remote target branch in `pr` mode, else the branch of the main checkout), and one "
     "`--require-ran <prefix>` for each prefix that `[report] require_ran` lists for the task's verify kind, and "
     "`--proof-dir <run_dir>/proof/task-<id>-<attempt>` (`launch` creates the folder) with `--proof` for a `code` task. A rebase "
     "round gets none of these. With `--proof`, a worker `PASS` needs 1 to 3 `Proof:` lines, one artifact each as `<kind>: <path or "
     "URL>: <what it shows>`, the kind one of `test`, `shot`, `video`, `cli`, `before-after`, `doc`, `url`; a `test:` line names its `red` run "
     "at base and its `green` run at head; a relative worktree path must exist; an absolute path must be a file under "
     "`--proof-dir`; a URL is `https://`. Without `--proof`, a present field is checked for that format only; `ISSUES` and "
     "`BLOCKED` reports and a verifier's report are not checked. With `--base`, a `PASS` report must name under `Files:` every file that `git diff "
     "--name-only <start>...HEAD` lists in the worker's worktree, where `<start>` is the newer of `--base` and the "
     "merge base of HEAD with `--target`: the task's own commits only, never what a rebase onto the target brought in "
     "(a stacked base that is still unmerged is newer than the merge base, so it stays the start; after a restack the "
     "merge base is); a deleted file counts as its path and a renamed file as its new path; when more than 20 files "
     "changed, a directory entry (`src/`, `src/**`) names the files under it; `ISSUES` and `BLOCKED` reports are not "
     "checked, and when git cannot say (an unknown base) nothing is checked. With `--require-ran`, a `PASS` report "
     "needs a `Ran:` line that starts with each prefix (a list marker and backticks in front are ignored), else the "
     "problem names the missing ones. A verifier's check command has neither: a verifier's report has no `Evidence:` "
     "line. With `--verifier`, a report that has more than one `Issues:` field gets the warning \"write a single "
     "`Issues:` field, one finding per line\" (exit code unchanged); every `Issues:` field is read all the same, and a "
     "line may be `blocking:` or `blocking[<category>]:` with a category from `stale-ref`, `claim`, `test`, `scope`, "
     "`shots`, `behaviour`, `evidence`, `design`. `record` does not check the evidence, `Files:` or `Ran:` lines of a report that it "
     "recovers from a transcript or a file; it does run the `[report] checks` of a worker `PASS` (see [Report "
     "checks](operations.md#report-checks)). With `--check`, the command also refuses a `PASS` while `git status "
     "--porcelain` lists changes before or after the checks."),
    "wait": ("Polls and prints one `changed` line per change of what it watches; a change of any watched value ends it, except two. A new `ack`, `answer`, `steer`, `triage`, `note` or `check` OK result row, and a removed row, do not. While a pr-manager is live (its `.agentic-team/pr-manager.addr` socket accepts a connection, and `claude agents` has a live row of that socket's pid in this repository root, not waiting on a prompt), a change of a request whose base is the merge base (`[merge] base`, else the default branch) ends it only when the request is `MERGED` or `CLOSED`, or, with `[merge] after_rebase`, when its head changed; a request on another base ends it on any change. When it starts it takes, as the rows already seen, the rows the last `record` saw (`.agentic-team/record-seen.json`), so a row of a waking kind filed after that `record` ends it at the first poll. While a `wait` of the Manager's session runs it holds a lock on `.agentic-team/wait.pid`; workers ring the Manager only when no `wait` holds it. It prints `timeout` after "
     "`--timeout` seconds (default 1800, at most 6600), or `nothing-in-flight` at once when no session runs and, in "
     "`pr` mode, no request is open and no CI run is read. It compares each poll with the start: the results "
     "of each task in progress, the state of each of their sessions, the open decisions, and in `pr` mode each open "
     "request of a closed task and the newest CI run that `record` reads. Options: `--tg-interval` (default 5 "
     "seconds, from `[messaging] tg_poll_seconds`: how often Taskgraph is read, so a new report or ask row ends it "
     "within seconds), `--interval` (default 30 seconds: how often `claude agents` is read), `--host-interval` "
     "(default 300 seconds; the host limits its rate). It writes no Taskgraph row, meta or git state."),
    "notify-queue": ("Shows the operator notices that events queued, one `notify` line each (`[event] what happened`, then `next:` "
     "what the operator can do, and for a decision its default and deadline); `notify-queue: empty` when there are "
     "none. `--clear` shows them, then counts them as sent and empties the queue. `--add all-done|blocked \"<line>\" "
     "[--do \"<text>\"]` queues one the Manager decides. `--digest` prints the daily digest once a day when "
     "`notifications.digest = \"daily\"`, of what happened since the last digest that was marked as sent; `--digest --sent` "
     "marks the printed digest as sent. It sends nothing."),
    "notify-to": ("Stores a session name in the run directory. No brief uses it since 0.51.0; the command goes in a later version. "
     "`--clear` removes the name; with no argument it prints the name."),
    "answer": ("Answers a worker's `ask` row with `--file F`, `--default` (the ask's own `Default:` line) or `--decision <id>` "
     "(a done decision with `--meta ask=<ask id>`; its notes are the answer). Options: `--ask <row id>` (default: the "
     "newest open ask of the current attempt), `--supersede` (answer an ask again), `--by operator`. It refuses an "
     "ask of an ended attempt and a second answer without `--supersede`. It files the `answer` row, then delivers the "
     "doorbell."),
    "steer": ("Sends a running worker a steer: `--file F`, `--kind info|redirect|wrap-up` (`finding` is refused: only `revise` "
     "files it), `--by operator`, `--interrupt` (stop and resume a busy worker). It refuses a verifier, and a task "
     "with no live worker in its current attempt (the message says to write the text in the task notes)."),
    "advisor-brief": ("Prints the index brief for the `agentic-team:advisor` subagent, only with `[advisor] mode = \"agent\"` (else exit 2 "
     "with the fix). `--point 1|2|3|4` is the decision point: a second failed fix round, a re-plan, a one-way door, retro proposals. "
     "The brief has QUESTION (`--question-file`, else the question of the point), RECORD (the `tg show` and `tg result ls` commands, "
     "each session's transcript path, each attempt's head, the base and the `git diff` commands, the spec the task cites, the standing "
     "orders and the lessons rows of the task's classes: paths and commands, never contents), EVIDENCE (the blocking findings and failing "
     "lines, quoted as recorded) and last the caller's leaning (`--leaning`, left out at points 2 and 4). It writes nothing."),
    "advise": ("Records the advisor subagent's answer as a `check` row of author `advisor` (status `PROCEED`, `CHANGE` or `STOP`) "
     "of the task's current attempt: `Check: advisor`, `Point:`, then the answer. It refuses (exit 2) an answer without `Verdict:` "
     "(`proceed`, `change: <what to do instead>` or `stop: <why>`), `Deciding fact:` or `Evidence:`, and any call with `[advisor] mode` "
     "other than `\"agent\"`. It changes no task state."),
    "depcheck": ("Records the verdict of the dependency check as a `check` row (status `OK`, `MISSING` or `NOT-CHECKED`) of the "
     "attempt that the check is for (the next one): `Check: dependency`, `Verdict:`, then the subagent's answer. The "
     "Manager runs it after the `agentic-team:dependency-check` subagent answers, so that a retro can count the "
     "checks against the launches. It changes no task state."),
    "cost": ("The tokens of each task merged in the period `--since` (default `30d`), grouped by `--by` `tier` (the default), `role`, "
             "`verify_kind`, `model` or `cause`: median, 90th percentile (from 10 tasks on) and mean of the output, the input plus cache write "
             "and the cache read, then the attempts, the first-pass rate, the asks, the verifier's share and the wasted output. By `model` a "
             "group is one tier and model, with the worker's own output beside the total. Then the Manager's and the pr-manager's sessions, in "
             "all and for each merged task. Tokens only, no money. It reads the `cost` meta that the merge "
             "wrote and changes nothing. `--json` prints one object. See [Cost per merged task](operations.md#cost-per-merged-task)."),
    "models": ("Lists the model that serves each tier, its last change, and for each new model how many of its 5 code tasks a verifier has "
               "checked, with the next step after the last. `--ack` says that the owner has answered: `status` and `prime` stop showing the change, and the tasks "
               "that are left still go to a verifier. "
               "See [After a model change](operations.md#after-a-model-change)."),
    "triage": ("Records where a `Follow-ups:` line of one of the task's results went, as a `triage` row (status `TASK`, `ISSUE` "
     "or `DISMISSED`) with `Row:`, `Line:` (the line as written), `To:` and `Why:`. `<line>` counts the result's "
     "`Follow-ups:` lines from 1. `dismissed` needs `--why`; `task <id>` must be a task of this project. A retro "
     "joins the row to the follow-up line. A later row for the same line replaces the earlier one in a retro. It "
     "changes no task state."),
    "cleanup": ("`cleanup --scratch` lists the folders under `<run dir>/scratch/` (the scratch of a verifier that runs in the "
     "task worktree) whose task is done or abandoned, with their sizes, one `scratch` line each and a total; it deletes "
     "nothing. `--apply` deletes them after it copies the `.log`, `.xml`, `.json`, `.txt` and `.md` files under 1 MB (10 MB "
     "in all) to `<run dir>/archive/scratch/<session>/`. `--older-than DAYS` adds the folders with no change for that long (the newest file or folder time in the tree). "
     "A task with a running session, or in progress and not closed, is never touched. A task that waits for its merge, or that Taskgraph no longer has, is touched only with `--older-than`. It ignores `merge.remove_worktrees`. Only folders named "
     "`verify-<id>-<n>` that are real folders are touched."),
    "inbox": "Shows the task's messages: asks, answers, steers and acks, with the delivery state of each. Read only.",
}

EXIT_CODES: list[tuple[str, str]] = [
    ("0", "The command ran. An event may still say `died` or `kept`."),
    ("1", "A tool failed: `tg`, `git`, or `claude`."),
    ("2", "The command refused. The message names the fix."),
    ("3", "The standing orders say `STOP`. Only `launch` returns it."),
    ("6", "A conflict: another writer changed a value (`sessions`, `mailbox`, `ci_refs`, ...) that a write was built from. "
          "Nothing of that write was made; run the command again."),
]

# Prose around the generated tables of docs/reference.md.
RUN_INTRO = """\
[scripts/run.py](../scripts/run.py) is the only writer of run state. The Manager runs it from the repository root
through the wrapper:
`"${CLAUDE_PLUGIN_ROOT}/scripts/run" [--root DIR] [--tg PATH] [--run-dir DIR] [--json] <command>`.
A `next:` hint that says `run.py <cmd>` means that wrapper with `<cmd>`.
Only `wait` and the host catch-up in `close` sleep or poll, and `wait` writes nothing: `claude --bg` returns at once,
and the Manager runs `record` when the end of `wait` or a pr-manager message wakes it."""

RUN_OUTPUT = """\
Each event is one line: `<event> #<id> attempt <n>: <detail>`, followed by ` | next: <step>` when a step follows.
`--json` prints one array of `{"event", "task", "attempt", "session", "detail", "next"}` objects and nothing else on
stdout (`status --json` prints one object). Refusals go to stderr as `run.py: <message>`. `local` mode never runs `gh`
or `glab`.

`run.py` finds `tg.py` through `--tg`, then `$TASKGRAPH_TG`, then `scripts/tg-path.sh`. How it matches a session to
its task is in [Lifecycle](lifecycle.md#how-runpy-matches-a-session-to-its-task)."""

CONFIG_INTRO = """\
The project config is `.agentic-team.toml` in the repository root, in TOML. An optional, gitignored
`.agentic-team.local.toml` holds private or machine-specific values. It is merged into the tracked file table by
table; its keys win, and a list there replaces the tracked list. Omit a key to use its default. `""` or `[]` means the
item does not apply. The string `"TODO"` marks a value someone still has to fill in. Never put credentials or
secrets in either file.

Model values are either a model id (`"opus"`) or a table (`{ model = "sonnet", effort = "high" }`). The array of tables `[[workflow_rule]]`, the hard rules
of the workflows, is not in the list below: each has a `name`, `match_paths` (globs over the write paths of a SCOPE) or `match_area` (the `area` meta),
and optionally `require_stage`, `approval` (a table of stage = level, for example `{ spec = "human" }`), `risk` (`low`,
`medium` or `high`, set on every stage task) and `on_timeout` (`approve` or `hold`; `hold` makes a `human` approval wait for the
owner with no deadline). See [Workflows](roles-and-briefs.md#workflows). How agents read the config, and what `check`
reports, is in [Configuration](configuration.md)."""

META_INTRO = """\
Task notes hold the purpose and acceptance criteria, following the Taskgraph skill. Metadata holds everything else."""

META_NOTES = """\
`launch` never unsets `pr`, `pr_branch`, `pushed`, or `target`: a task has one request across attempts.

A task's priority (`P0` to `P3`, none by default) is a Taskgraph field that `tg add --priority` and `tg edit
--priority` set; it is not one of these keys. `record` lists the ready tasks in `tg ready` order, which is priority
first and then id, and the Manager launches them in that order."""

META_CLASS_INTRO = """\
On the Taskgraph GitHub backend every meta write is an issue edit, unless `.taskgraph.toml` lists the key under
`[projects."<name>".meta]`: a `local` key stays in this machine's Taskgraph cache and is never sent; a `deferred` key
waits in the cache and goes to the issue with the next write to that issue, or with `tg sync`. Every key that `run.py`
writes, and its class. The block to add to `.taskgraph.toml`, and what happens when the cache is lost, are in
[GitHub backend](github-backend.md)."""

META_CLASS_NOTES = """\
The plan keys (`scope`, `verify`, `verify_kind`, `verify_mode`, `tier`, `role`, `risk`, `estimate`) and a decision's
`decider` and `ask` are written by the Manager or you with `tg`, not by `run.py`; they stay on the issue."""

RESULTS_INTRO = """\
Worker reports live in the Taskgraph result log. A report file only carries the text there. Each result has a `kind`,
a `status`, an `attempt`, and an author (`--by`)."""

RESULTS_NOTES = """\
`verify` results by `manager` carry `Verdict:` and `Ran:`; an override adds `Overrides:` and `Reason:`. A round's
carried verdict (a clean round's `close`, `round --cancel`, the request merged during a round at the verified head)
is a `PASS` row by `manager` with `Verdict:`, `Carried: <verified head> (<why>)` and `Head:`. Every row filed when
`run.py` stops a session carries `Session: <id>` and `Worktree: <path>` lines; they are a record, not how sessions
are matched.

`tg result ls <id>` lists them. An attempt has arrived when a result exists for the task's current `attempt` and the
task has no `verdict`. Which kinds stay in the local cache of the GitHub backend is in
[GitHub backend](github-backend.md#result-kinds-on-the-taskgraph-github-backend)."""
