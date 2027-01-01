"""Run: what one command needs (paths, config, Taskgraph, claude, git, output), the Session rows it reads, and the text of the standing orders."""

import glob
import hashlib
import json
import mailbox as mbx
import os
import re
import sys
import time
from zoneinfo import ZoneInfo

import board as brd
import host as codehost
from briefs import SCRATCH_DIR
from clock import read_time, utc_stamp
from config import load, plain_checkout, problems as config_problems, taskgraph_store
from effects import host_sh, outside, PLUGIN_ROOT, ReadOnlyWrite, sh, TASK_WT, TG_READS, use_board, written_ids
from events import EVENTS
from lifecycle import FINISHED, Refused, strip_comments, VERIFY_WT, wanted_attempt
from notices import NOTIFY_DO, NOTIFY_LEAD, NOTIFY_OF_EMIT, queue_notice
from report_summary import summarize
from textutil import title_slug


TASK_NAME = re.compile(r"^task-(\d+)-(\d+)(?:-[A-Za-z0-9][A-Za-z0-9-]*)?$")  # a worker session: task-<id>-<attempt>[-<keyword>]
TRUST_HINT = ("Run claude once in the repository and accept the trust prompt; "
              "a trusted parent folder does not count.")
SANDBOX_HINT = ("claude --bg writes session data under ~/.claude. Run run.py launch and run.py verify outside the "
                "Bash sandbox, or allow writes to ~/.claude. Either change needs the operator's agreement.")
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
DOCKER_TIMEOUT = 20  # seconds for each docker command of the cleanup check
REPORT_DIR = ".agentic-team"  # in a worktree, the folder of the session's report file
REPORT_EXCLUDE = f"/{REPORT_DIR}/"  # the line in info/exclude that ignores it in every worktree
SCRATCH_EXCLUDE = f"/{SCRATCH_DIR}/"
VERIFIER_QUIET_MINUTES = 30  # a verifier in no final state counts as ended after this long with no activity
NOTIFY_FILE = "notify-to"  # in the run directory: a session name set by `notify-to`; no brief reads it
MANAGER_SESSION = "rkit-manager-session"  # in the run directory: the Manager's session id, for the compaction hook
RECORD_SEEN = "record-seen.json"  # in the run directory: the result row ids of each task that the last `record` read
WAIT_PID = mbx.WAIT_PID  # in the run directory: the pid of a running `wait`
MANAGER_ADDR = "manager.addr"  # in the run directory: the Manager's inbox socket
HOOKS_DIR = "hooks"  # in the run directory: each attempt's worker-hooks config
INBOX_DIR = "inbox"  # in the run directory: each attempt's context file and socket address
STOPPED_FILE = "stopped-sessions"  # in the run directory: the session ids that run.py stopped, one per line
NOTIFY_NAME = re.compile(r"[^\x00-\x1f\x7f`]{1,200}")  # one line, no backtick: the brief shows it in backticks
NOTIFY_REF = re.compile(r" \[[^\]]*\]$")  # a ListAgents [ref] after the name; a session that did not list it cannot use it
WAIT_TIMEOUT = 1800  # seconds that `wait` runs at most, by default
WAIT_TIMEOUT_MAX = 6600  # 110 minutes: Bash stops a background command after 2 hours
WAIT_INTERVAL = 30  # seconds between two reads of Taskgraph and `claude agents`
WAIT_HOST_INTERVAL = 300  # seconds between two reads of the code host in pr mode; the host limits its rate
WAKE_NEXT = "run.py record, then run.py wait again while work is in flight"
SLIM_META = (  # the meta of a done task that the Board loads: what `record`, `status`, `wait`, `sessions` and their callees read of one
    "abandoned", "abandoned_why", "approval_for", "approval_id", "approval_level", "approval_state", "area", "asks", "attempt", "base",
    "caught_up_from", "cleanup_kept", "cost", "decide_by", "decided_by", "decided_choice", "decided_delivery", "decided_row", "decided_seen",
    "decider", "default", "due_at", "gates", "host_rebase", "independent", "legacy_default_warned", "long_term", "maintenance",
    "slug", "branch_type", "merge_hold", "hold_for", "hold_patch", "hold_values", "merge_requested", "merged_at", "merged_by", "model", "needs_replan", "on_timeout", "opened_by", "options", "phase", "pr", "pr_branch", "premise", "pushed",
    "recommended", "replanned_at", "replanned_row", "revision",
    "revisions", "risk", "role", "round", "round_from", "round_onto", "round_verdict", "scope", "session", "stage", "stage_origin",
    "stage_part", "stage_state", "premise_for", "ask", "approval_stage", "approved_by", "approval_outcome", "answered_at",
    "opened_at", "skipped_why", "split_declined", "replaced_by", "decided_at", "estimate", "started_at", "target", "tier", "tokens", "verdict", "verdict_ref", "verify", "verify_kind",
    "verify_mode", "workflow", "workflow_notes", "workflow_record", "launching")


HELD_ROW_ID = 10 ** 15  # above every row id of a store


def task_worktree(run, tid):
    """The one worktree of a task: <root>/.claude/worktrees/task-<tid>."""
    return os.path.join(run.root, ".claude", "worktrees", f"task-{tid}")


def request_branch(run, task):
    """The remote branch of the task's request: the one it was opened from, else [merge] branch filled in."""
    kept = (task.get("meta") or {}).get("pr_branch")
    if kept:
        return kept
    merge, meta = run.config["merge"], task.get("meta") or {}
    pattern, neutral = merge["branch"], merge["neutral_requests"]
    if neutral and pattern == "task-{id}":  # the default would put "task" in the name
        pattern = "{type}/{slug}"
    slug = title_slug(meta.get("slug") or task.get("title"))
    if slug == "task" and "{id}" not in pattern:  # no ASCII letter or digit in the title: one name per title
        slug = "change-" + hashlib.sha1(str(task.get("title")).encode()).hexdigest()[:6]
    elif slug == "task" and neutral:
        slug = "change"
    kind = title_slug(meta.get("branch_type") or "change")
    return pattern.format(id=task["id"], slug=slug, type="change" if kind == "task" else kind)


class Run:
    """Everything one command needs: paths, config, Taskgraph, claude, git, output."""

    def __init__(self, args):
        self.root = os.path.abspath(args.root)
        self.json = args.json
        self.events = []
        self.dry_run = bool(getattr(args, "dry_run", False))
        self.readonly = False  # `prime` sets it (read_only): record's steps run with every write held back
        if not plain_checkout(self.root):
            top = sh(["git", "-C", self.root, "rev-parse", "--show-toplevel"])
            if top.returncode != 0 or os.path.realpath(top.stdout.strip()) != os.path.realpath(self.root):
                raise Refused(f"{self.root} is not a repository root; run from the repository root")
        try:
            self.tg_path = self.find_tg(args.tg)
        except Refused:
            if args.command != "prime":
                raise
            self.tg_path = os.path.join(self.root, "tg.py-not-found")  # prime then says the state is unavailable
        if not os.path.isfile(os.path.join(self.root, ".agentic-team.toml")):
            raise Refused(f"no .agentic-team.toml in {self.root}; run from the repository root or pass --root <dir>")
        self.config = load(self.root)
        found = config_problems(self.config)
        if found:
            raise Refused("fix the config before you continue (or run /rkit:setup):\n  " + "\n  ".join(found))
        self.project = self.config["taskgraph"]["project"]
        self.board = brd.Board(self.tg_call, self.project, refused=Refused, slim_meta=SLIM_META)
        use_board(self.board)
        store = taskgraph_store(self.root, self.project)
        self.local_meta = set(store["local"]) if store else set()  # the meta keys that tg keeps in this machine's cache only
        self.db = os.path.abspath(os.path.expanduser(os.environ.get("TASKGRAPH_DB") or "~/.taskgraph/tasks.db"))
        self.run_dir = os.path.abspath(args.run_dir or os.path.join(self.root, ".agentic-team"))
        self.wt_dir = os.path.realpath(os.path.join(self.root, ".claude", "worktrees"))
        self._host = self._default = None
        self._fetched = set()
        self._docker = None  # (what docker_read() returned, when it was asked), once containers() has asked
        self.reset_command()

    def reset_command(self):
        """The state that one run of the command builds up: it starts empty, and a restart after a Conflict empties it again."""
        self._sessions = self._worktrees = None
        self.sweep = False  # cleanup tries the folders of tasks that merged earlier again (sweep_due)
        self.host_failed = False
        self.warned = set()  # role problems already printed as a warn event by this command
        self.settled = None  # what settle_launch did for this command's task
        self.fresh = set()  # the tasks that this command has read with `fresh`
        self.resumed = set()  # (task, attempt) that this command resumed: the CLI's rows may lag, so it holds for the rest of the command
        self.marked_done = []  # the tasks this command marked done after their merge: `tg ready` changed
        self.locks = {}  # task id -> how deep this command holds the task's lock (task_lock)
        self.exit_code = 0  # a command that ends with a code of its own (`decide`) sets it; main exits with it after the output
        self.payload = None  # `status` prints this instead of the events
        self.text = None
        self.workflow_held = False
        self.held_rows = []  # read-only: the ids of the result rows that were held back
        self.held_told = set()  # (task, patch) whose `held` line this command printed
        self.reread = set()  # what `read_past_cache` read again for this command
        self.served = {}  # session id -> the model that served it (attempt_model)
        self.batches = {}  # number -> the combined request, read once for all its members (landed_in_batch)

    def find_tg(self, given):
        if given:
            return os.path.abspath(given)
        env = os.environ.get("TASKGRAPH_TG")
        if env and os.path.isfile(env):
            return os.path.abspath(env)
        out = sh(["bash", os.path.join(PLUGIN_ROOT, "scripts", "tg-path.sh")])
        if out.returncode != 0:
            raise Refused(out.stderr.strip() or "cannot find tg.py", 1)
        return out.stdout.strip()

    # --- tools

    def read_only(self):
        """Run what follows as `record` would, with every write held back: the Board keeps its edits in memory and never sends
        them, an outside effect or a code host call raises ReadOnlyWrite, no notice is queued and no lock file is made."""
        self.readonly = self.dry_run = self.board.readonly = True

    def tg(self, *cmd, input=None):
        if self.readonly and tuple(cmd[:2]) not in TG_READS and cmd[0] not in TG_READS:
            raise ReadOnlyWrite(f"tg {cmd[0]}")
        # TASKGRAPH_SETTLE=manual: this tg does not settle after its write; record settles once per drain (settle_milestones) and
        # reports what it closed. The Manager's own direct tg writes still settle automatically.
        self.board.flush()
        code, out, err = self.tg_call(cmd, input)
        if tuple(cmd[:2]) not in TG_READS and cmd[0] not in TG_READS:
            if code == 0:
                self.board.effects += 1  # written outside the Board: a restart would write it again
            self.board.drop()
            self.board.forget(written_ids(cmd))
        if code != 0:
            raise Refused(f"tg {' '.join(cmd[:2])} failed: {err.strip()}", 1)
        return json.loads(out or "null")

    def tg_call(self, cmd, input=None):
        """(exit code, stdout, stderr) of one tg process, whatever its exit code."""
        out = sh([sys.executable, self.tg_path, "--db", self.db, "--project", self.project, "--json", *cmd],
                 cwd=self.root, input=input, env={"TASKGRAPH_SETTLE": "manual"})
        return out.returncode, out.stdout, out.stderr

    def claude(self, *cmd, check=True, cwd=None):
        out = outside(["claude", *cmd], cwd=cwd or self.root)
        if check and out.returncode != 0:
            raise Refused(f"claude {cmd[0]} failed: {out.stderr.strip() or out.stdout.strip()}", 1)
        return out

    def git(self, *cmd, cwd=None, check=True):
        out = outside(["git", "-C", cwd or self.root, *cmd])
        if check and out.returncode != 0:
            raise Refused(f"git {' '.join(cmd[:2])} failed: {out.stderr.strip()}", 1)
        return out

    # --- code host (pr mode only; local mode never builds one)

    @property
    def pr_mode(self):
        return self.config["merge"]["mode"] == "pr"

    def host_class(self):
        remote = self.config["merge"]["remote"]
        out = self.git("remote", "get-url", remote, check=False)
        if out.returncode != 0:
            raise Refused(f"merge.remote {remote} is not a git remote here; git remote -v lists them")
        return codehost.pick(self.config, out.stdout.strip()), out.stdout.strip()

    def host(self):
        if self._host is None:
            cls, url = self.host_class()
            self._host = cls(host_sh, self.root, self.config["merge"]["remote"], url)
            self._host.neutral = self.config["merge"]["neutral_requests"]
        return self._host

    def label(self, number):
        return self.host_class()[0].label(number)

    def target(self, task):
        """The branch the task merges into: its target meta, merge.base, else the host's default branch."""
        meta = task.get("meta") or {}
        if meta.get("target"):
            return str(meta["target"])
        if self.config["merge"]["base"]:
            return self.config["merge"]["base"]
        if self._default is None:
            self._default = self.host().default_branch()
        return self._default

    def target_ref(self, task, target=None):
        """The ref a change is compared with: the fetched remote branch in pr mode, else HEAD."""
        if not self.pr_mode:
            return "HEAD"
        branch, remote = target or self.target(task), self.config["merge"]["remote"]
        if branch not in self._fetched:
            out = self.git("fetch", remote, branch, check=False)
            if out.returncode != 0:
                raise Refused(f"git fetch failed: {out.stderr.strip()}", 1)
            self._fetched.add(branch)
        return f"{remote}/{branch}"

    def set_meta(self, task, **meta):
        """Write meta to Taskgraph and to the task dict this command is holding."""
        self.edit_meta(task["id"], **meta)
        task.setdefault("meta", {}).update(meta)

    def add_result(self, tid, kind, attempt, by, status, body, summary=None, key=None):
        """File a result row. A report, a revision mark or a long ask or answer also gets the short summary that
        Taskgraph shows on the issue comment (report_summary.summarize), unless the caller gives one. With a `key`, a
        row that the task already has under it is returned (`existing` true) and nothing is added."""
        if summary is None:
            summary = summarize(kind, status, body) or ""
        if self.readonly:  # the row is not filed; the caller goes on with the row it would have got, newer than every real one
            self.board.held = True
            self.held_rows.append(HELD_ROW_ID + len(self.held_rows))
            return {"id": self.held_rows[-1], "task_id": int(tid), "at": utc_stamp(), "status": status, "kind": kind,
                    "attempt": attempt, "author": by, "body": body, "summary": summary, "existing": False}
        self.board.flush()  # the edits queued before it go first; a conflict in them stops here, before the row
        pending = self.board.result_add(tid, kind, attempt, by, status, body, summary, key)
        self.board.flush()
        return {"id": pending.value["row"], "task_id": int(tid), "at": utc_stamp(), "status": status, "kind": kind,
                "attempt": attempt, "author": by, "body": body, "summary": summary,
                "existing": bool(pending.value.get("existing"))}

    def hold(self, tid, keys):
        """Have the Board hold the task when an edit of `keys` is guarded: the guard expects what the Board read."""
        if any(k in brd.GUARDED_META for k in keys) and not self.board.has_full(tid):
            self.board.reload([tid])

    def edit_meta(self, tid, **meta):
        self.hold(tid, meta)
        self.board.edit(tid, meta=meta)

    def edit_args(self, tid, args=(), unset=()):
        """One edit of meta given as `key=<json>` strings (meta_arg) and keys to remove."""
        meta = {}
        for text in args:
            key, _, value = text.partition("=")
            meta[key] = json.loads(value)
        self.hold(tid, [*meta, *unset])
        self.board.edit(tid, meta=meta, unset=unset)

    def write_meta(self, task, unset=(), **meta):
        """Write `meta` and remove the `unset` keys in one tg edit, in Taskgraph and in the task dict this command holds."""
        self.hold(task["id"], [*meta, *unset])
        self.board.edit(task["id"], meta=meta, unset=unset)
        held = task.setdefault("meta", {})
        held.update(meta)
        for key in unset:
            held.pop(key, None)

    def unset_meta(self, task, *keys):
        """Remove meta keys in Taskgraph and in the task dict this command is holding. A missing key is fine."""
        self.hold(task["id"], keys)
        self.board.edit(task["id"], unset=keys)
        for key in keys:
            task.setdefault("meta", {}).pop(key, None)

    # --- data

    def show(self, tid, fresh=False):
        # fresh: the store re-reads what a cache may miss (on GitHub, the task's dependencies)
        if (fresh and int(tid) not in self.fresh) or not self.board.has_full(tid):
            try:
                self.board.reload([tid], fresh=fresh)
            except Refused as exc:
                raise Refused(str(exc).replace("tg snapshot failed", f"tg show {tid} failed", 1), exc.code)
        return self.board.get(tid)

    def all_rows(self):
        """Every result row of the project as `tg result ls` lists them, by id, from one fresh snapshot of all rows."""
        self.board.load(results="all")
        return sorted((r for t in self.board.everything() if t.get("project") == self.project for r in self.board.rows(t["id"])),
                      key=lambda r: r["id"])

    def listing(self, types=(), statuses=(), parent=None):
        """The tasks of this project as `tg ls` lists them (the fields of `show` without results, baseline and claimant; edges
        as ids), from the Board and so with its own queued writes. `statuses` match the derived status, or the stored one of a
        task whose status is not derived; with none, a task that is neither done nor dropped. A listing of done tasks reads their slim meta."""
        if not self.board.loaded:
            self.board.load()
        found = []
        for task in self.board.everything():
            if task.get("project") != self.project or types and task["type"] not in types:
                continue
            if parent is not None and task.get("parent") != parent:
                continue
            derived = task["derived_status"]
            if statuses:
                computed = task["type"] in ("milestone", "objective") or bool(task.get("parts"))
                if derived not in statuses and not (task["status"] in statuses and not computed):
                    continue
            elif derived in FINISHED:
                continue
            found.append(ls_shape(task))
        return found

    def ready_ids(self):
        """The ids `tg ready` lists now: the answer of the last flush, so a task this command marked done is counted."""
        self.board.flush()
        if not self.board.loaded:
            self.board.load()
        return self.board.ready()

    def results_for(self, tid):
        try:
            return self.board.rows(tid)
        except (brd.NotLoaded, brd.SlimRead):
            self.board.reload([tid])
            return self.board.rows(tid)

    def agents(self):
        """The rows of `claude agents --json --all`."""
        out = self.claude("agents", "--json", "--all")
        try:
            rows = json.loads(out.stdout or "[]")
        except ValueError:
            raise Refused("claude agents failed: output is not JSON", 1)
        if not isinstance(rows, list):
            raise Refused("claude agents failed: output is not a list", 1)
        return rows

    def sessions(self):
        """Every row of `claude agents` that belongs to this machine's sessions, tied to a task by the `sessions` meta."""
        if self._sessions is None:
            found = self.agents()
            index = {}  # session id -> (task id, kind, attempt, worktree name, name, revision), from the `sessions` meta
            lost = set()  # tasks whose `sessions` meta went with this machine's Taskgraph cache
            if not self.board.loaded:
                self.board.load()
            for task in (t for t in self.board.everything() if t.get("project") == self.project):
                entries = (task.get("meta") or {}).get("sessions")
                if self.cache_lost(task):
                    lost.add(task["id"])
                for entry in entries if isinstance(entries, list) else []:
                    if isinstance(entry, dict) and entry.get("id"):
                        index[str(entry["id"])] = (task["id"], entry.get("kind"), entry.get("attempt"),
                                                   entry.get("worktree") or f"task-{task['id']}", entry.get("name"),
                                                   entry.get("revision") or 0)
            chosen, seen = [], set()  # a session id that the list repeats stays once
            for row in found:
                if not isinstance(row, dict):
                    continue
                sid = str(row.get("id") or "")
                if sid and sid in seen:
                    continue
                seen.add(sid)
                chosen.append(row)
            named = {sid: tied for r in chosen if (sid := str(r.get("id") or "")) and sid not in index
                     and (tied := self.tie_by_name(r, lost))}
            self._sessions = [Session(r, self.wt_dir, {**index, **named}) for r in chosen]
            for s in self._sessions:
                if s.sid in named:
                    s.recorded = False  # tied by its name, not by a `sessions` entry: record_row may record it
            stopped = set()
            try:
                with open(os.path.join(self.run_dir, STOPPED_FILE), encoding="utf-8") as fh:
                    stopped = {line.strip() for line in fh if line.strip()}
            except OSError:
                pass
            for s in self._sessions:
                # run.py stopped it: claude stop keeps the state and removes status and pid, so the row has ended.
                # Else a ghost row that stays quiet has ended; until then the CLI may start it again.
                if s.live and not s.status and (s.sid in stopped or (s.ghost and quiet_for(self, s, VERIFIER_QUIET_MINUTES))):
                    s.finished, s.live, s.stuck, s.unknown, s.turn_over = True, False, False, False, True
        return self._sessions

    def cache_lost(self, task):
        """True for a task with an attempt and no `sessions` meta on a Taskgraph GitHub backend that keeps `sessions`
        local: this machine's cache does not have it (a new machine, a cleared ~/.taskgraph)."""
        return ("sessions" in self.local_meta and "sessions" not in (task.get("meta") or {})
                and (wanted_attempt(task) or 0) >= 1)

    def tie_by_name(self, row, lost):
        """(task id, kind, attempt, worktree name) for a row of a task in `lost` (see cache_lost), from its session name
        task-<id>-<attempt>[-<keyword>] or verify-<id>-<attempt>[-<k>], else None. The name counts only with the row's
        folder in this repository: its root (where `claude stop` leaves a row) or the worktree that the name gives."""
        name, cwd = str(row.get("name") or ""), os.path.realpath(row["cwd"]) if row.get("cwd") else ""
        if m := TASK_NAME.match(name):
            tid, kind, attempt, folder = int(m.group(1)), "task", int(m.group(2)), f"task-{m.group(1)}"
        elif m := VERIFY_WT.match(name):
            tid, kind, attempt, folder = int(m.group(1)), "verify", int(m.group(2)), name
        else:
            return None
        if tid not in lost or cwd not in (os.path.realpath(self.root), os.path.join(self.wt_dir, folder)):
            return None
        return tid, kind, attempt, folder

    def now(self):
        """The time that run.py writes into meta and rows: UTC, ISO 8601 (`2026-11-17T09:05:00Z`)."""
        return utc_stamp()

    def zone_time(self, stamp):
        """A stored time in the project's time zone for display. A time that an older run.py wrote as a local string
        (`2026-11-17 17:05 SGT`) is shown as it is."""
        if not stamp:
            return None
        tz = self.config["sessions"]["timezone"]
        label = self.config["sessions"]["timezone_label"] or tz
        try:
            moment = read_time(stamp)
        except ValueError:
            return str(stamp)
        if moment.tzinfo is None:
            return str(stamp)
        return f"{moment.astimezone(ZoneInfo(tz)):%Y-%m-%d %H:%M} {label}"

    # --- output

    def emit(self, event, task=None, attempt=None, session=None, detail="", next=None):
        assert event in EVENTS, f"event {event!r} is not in scripts/events.py"
        self.events.append({"event": event, "task": task, "attempt": attempt, "session": session,
                            "detail": detail, "next": next})
        if (kind := NOTIFY_OF_EMIT.get(event)) and task is not None:
            queue_notice(self, kind, task, attempt, NOTIFY_LEAD[kind].format(task=task, detail=detail),
                         NOTIFY_DO[kind])

    def flush(self):
        if self.json:
            print(json.dumps(self.payload if self.payload is not None else self.events, ensure_ascii=False))
        elif self.text is not None:
            print(self.text, end="")
        else:
            for e in self.events:
                head = e["event"] + (f" #{e['task']}" if e["task"] is not None else "")
                head += f" attempt {e['attempt']}" if e["attempt"] is not None else ""
                print(f"{head}: {e['detail']}" + (f" | next: {e['next']}" if e["next"] else ""))


def order_lines(run):
    path = os.path.join(run.run_dir, "standing-orders.md")
    text = strip_comments(open(path).read()) if os.path.isfile(path) else ""
    text = re.sub(r"(?m)^# .*$", "", text).strip()
    return text, [line.strip() for line in text.splitlines() if line.strip()]


def stop_order(run):
    """The STOP line of the standing orders, or None."""
    _, lines = order_lines(run)
    return lines[0] if lines and re.match(r"^(\d+\.\s*)?STOP\b", lines[0]) else None


class Orders:
    def __init__(self, text, stop_line, level, rules, pr_manager):
        self.text, self.stop_line, self.level, self.rules, self.pr_manager = text, stop_line, level, rules, pr_manager
        self.merge = level == "any"  # record and close merge; `pr-manager` leaves merging to run.py pr-merge

    @property
    def stop(self):
        return self.stop_line is not None


class Session:
    """One row of `claude agents --json --all`, tied to a task.

    A row is tied by its session id when run.py recorded the id in the task's
    `sessions` meta (`index`). A live or finished row that is not recorded is tied
    by its working directory, a worktree folder inside this repository's
    .claude/worktrees/; a task folder is shared by every attempt, so its attempt is
    None. A stopped row (what `claude stop` leaves) has no status and the
    repository root as its directory: only a recorded id ties it. Names never count."""

    def __init__(self, row, wt_dir, index):
        self.row = row
        self.sid = str(row.get("id") or "")
        self.name = row.get("name") or ""
        self.cwd = row.get("cwd") or ""
        self.status = row.get("status")
        self.state = row.get("state")
        self.waiting = row.get("waitingFor")
        self.kind = self.task_id = self.attempt = self.wtname = None
        self.label, self.revision = "", 0  # the session's name as run.py recorded it (the CLI renames rows), its revision
        known = index.get(self.sid) if self.sid else None
        self.recorded = known is not None
        if known:
            self.task_id, self.kind, self.attempt, self.wtname = known[:4]
            if len(known) > 4:
                self.label, self.revision = known[4] or "", known[5] or 0
        elif self.state != "stopped" and self.cwd:
            real = os.path.realpath(self.cwd)
            folder = os.path.basename(real)
            if os.path.dirname(real) == wt_dir:
                named = VERIFY_WT.match(self.name or "")
                if (m := TASK_WT.match(folder)) and named and int(named.group(1)) == int(m.group(1)):
                    # a verifier in the task worktree (seat task) that no entry records: never the worker
                    self.kind, self.task_id, self.attempt, self.wtname = "verify", int(m.group(1)), int(named.group(2)), folder
                    self.label = self.name
                elif m := TASK_WT.match(folder):
                    self.kind, self.task_id, self.wtname = "task", int(m.group(1)), folder
                elif m := VERIFY_WT.match(folder):
                    self.kind, self.task_id, self.attempt, self.wtname = "verify", int(m.group(1)), int(m.group(2)), folder
        self.label = self.label or (self.wtname if self.kind == "verify" else "") or ""
        # A row with state "stopped", or state "done" or "failed" with status idle or none, has ended. (A `claude rm`
        # that refuses still ends the session and leaves a "done" row with no status.) idle/blocked and the like
        # stay live: the session asked the user.
        self.finished = self.state == "stopped" or (self.state in ("done", "failed") and self.status in ("idle", None, ""))
        self.live = not self.finished
        # A live row with no status and no pid has no process now (seen after the process is killed). The CLI can
        # start it again, so it is not finished: it is a ghost. The cap does not count it, and cleanup removes it.
        self.ghost = self.live and not self.status and not row.get("pid")
        # busy/blocked with no waitingFor: the turn ended while a background command of the session still runs. The CLI
        # reports `blocked` whatever the last message says, and the session goes on when the command ends (#263).
        self.background = self.live and self.status == "busy" and self.state == "blocked" and not self.waiting
        self.stuck = self.live and not self.background and (bool(self.waiting) or self.state == "blocked")
        self.unknown = self.live and not self.stuck and self.status != "busy"
        # A blocked row with no waitingFor finished its turn: claude reads its last message as a question. Only a
        # row with waitingFor waits on a prompt. No status means that no process runs the session.
        self.turn_over = self.finished or (self.state == "blocked" and not self.waiting
                                           and self.status in ("idle", None, ""))

    def worktree(self, root):
        """The worktree path, derived from the folder name, never from the row."""
        return os.path.join(root, ".claude", "worktrees", self.wtname)

    def describe(self):
        return f"{self.sid} ({self.name}, {self.status}/{self.state})"


def ls_shape(task):
    """A task as `tg ls` lists it: the fields of `show` without its results, baseline and claimant, and ids for the edges."""
    out = {k: v for k, v in task.items() if k not in ("baseline", "results", "claimant")}
    for key in ("depends_on", "blocks"):
        out[key] = [d["id"] if isinstance(d, dict) else d for d in out.get(key) or []]
    return out


def last_activity(run, session):
    """The newest sign of activity of a session (epoch seconds), its transcript's last write or its start, or None when its row
    gives neither."""
    path = find_transcript(run, session.worktree(run.root), session.sid, session.row)[0] if session.wtname else None
    times = [os.path.getmtime(path)] if path else []
    if isinstance(session.row.get("startedAt"), (int, float)):
        times.append(session.row["startedAt"] / 1000)
    return max(times, default=None)


def quiet_for(run, session, minutes):
    """True when the session's newest sign of activity, its transcript's last write or its start, is at least
    `minutes` old. False when the row gives neither time."""
    last = last_activity(run, session)
    return last is not None and time.time() - last >= minutes * 60


def transcript_folder(cwd):
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    return os.path.join(base, "projects", re.sub(r"[^A-Za-z0-9]", "-", os.path.abspath(cwd)))


def find_transcript(run, worktree, sid, row):
    """(path of the session's transcript, None), or (None, the reason there is none). Every session of a task
    shares its worktree, so they share one transcript folder; the id prefix tells them apart."""
    folder = transcript_folder(worktree)
    base = os.path.dirname(os.path.dirname(folder))
    row = row or {}
    ids = [str(i) for i in dict.fromkeys(filter(None, (row.get("sessionId"), row.get("id"), sid)))
           if re.fullmatch(r"[0-9A-Za-z-]+", str(i))]
    if not ids:
        return None, "no session id recorded"
    for prefix in ids:
        found = glob.glob(os.path.join(glob.escape(folder), glob.escape(prefix) + "*.jsonl"))
        if len(found) > 1:
            return None, "the session id matches several transcripts"
        if found:
            return found[0], None
    # The worktree's folder has no transcript. A full session id (a UUID) may be filed under another folder.
    for prefix in ids:
        if UUID.fullmatch(prefix):
            elsewhere = glob.glob(os.path.join(glob.escape(base), "projects", "*", glob.escape(prefix) + ".jsonl"))
            if len(elsewhere) > 1:
                return None, f"session id {prefix} matches several transcripts under {os.path.join(base, 'projects')}"
            if elsewhere:
                return elsewhere[0], None
    if not os.path.isdir(folder):
        return None, f"transcript folder {folder} not found"
    return None, f"no transcript {ids[0]}*.jsonl in {folder}"
