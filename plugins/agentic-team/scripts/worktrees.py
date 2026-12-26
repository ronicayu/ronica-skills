"""Git facts and steps on commits, branches and worktrees: is a change the same, merged, stale, in conflict."""

import contextlib
import fnmatch
import hashlib
import json
import mailbox as mbx
import os
import re
import shutil
import signal
import subprocess

import host as codehost
import merge_rules as mrules
from config import DISPOSABLE_DEFAULT, plain_checkout
from effects import effect
from lifecycle import (BRANCH_LINE, CHECK_FAIL, CHECK_PASS, CHECK_SKIPPED, COMMIT_SHA, DECISION_CARD, FINISHED, Refused,
                       tail_or_none, task_branch, unmerged, wanted_attempt)
from runtime import request_branch, task_worktree
from textutil import first_line


AFTER_REBASE_TIMEOUT = 600  # seconds that [merge] after_rebase runs at most
AFTER_REBASE_TAIL = 5  # lines of its output that an event keeps
AFTER_REBASE_CACHE = 100  # results that .agentic-team/after-rebase-cache.json keeps


def push_cwd(run, tid, commit):
    """Where a push of a task branch runs: the task's worktree, so that worktree-local hook state (a stamp in its git
    dir) applies, when it is a worktree of this repository, is at `commit` (the commit being pushed) and has no change
    to tracked files. Else None, the root."""
    wt = task_worktree(run, tid)
    if not os.path.isdir(wt):
        return None
    common = ("rev-parse", "--path-format=absolute", "--git-common-dir")
    top, there, here = (run.git("rev-parse", "--show-toplevel", cwd=wt, check=False), run.git(*common, cwd=wt, check=False),
                        run.git(*common, check=False))
    if 0 != top.returncode + there.returncode + here.returncode:
        return None
    if os.path.realpath(top.stdout.strip()) != os.path.realpath(wt):
        return None
    if os.path.realpath(there.stdout.strip()) != os.path.realpath(here.stdout.strip()):
        return None
    if run.git("rev-parse", "HEAD", cwd=wt, check=False).stdout.strip() != commit:
        return None
    if run.git("status", "--porcelain", "--untracked-files=no", cwd=wt, check=False).stdout.strip():
        return None
    return wt


def add_exclude(run, line):
    """Add one line to the repository's info/exclude, once. Every linked worktree reads that file from the common
    git dir. Other lines stay as they are."""
    path = (os.path.join(run.root, ".git", "info", "exclude") if plain_checkout(run.root)
            else os.path.join(run.root, run.git("rev-parse", "--git-path", "info/exclude").stdout.strip()))
    text = ""
    if os.path.isfile(path):
        with open(path) as fh:
            text = fh.read()
    if line in text.splitlines():
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as fh:
        fh.write(("" if not text or text.endswith("\n") else "\n") + line + "\n")


def worktree_list(run, cached=False):
    """`git worktree list --porcelain`. `cached` reuses the list cleanup read earlier in this command; cleanup drops it
    when it changes a worktree."""
    if not cached or run._worktrees is None:
        run._worktrees = run.git("worktree", "list", "--porcelain", check=False).stdout
    return run._worktrees


def registered_worktrees(run, cached=False):
    """Real paths of the worktrees git has registered, including stale ones whose folder is gone."""
    out = worktree_list(run, cached)
    return {os.path.realpath(line[len("worktree "):]) for line in out.splitlines() if line.startswith("worktree ")}


def commit_of(run, ref):
    out = run.git("rev-parse", "--verify", "-q", f"{ref}^{{commit}}", check=False)
    return out.stdout.strip() if out.returncode == 0 else None


def add_worktree(run, name, ref):
    """Create .claude/worktrees/<name> on branch worktree-<name> at ref, where `claude --bg --worktree <name>`
    reuses it. An existing branch or folder is refused, never reused or reset."""
    path, branch = os.path.join(run.wt_dir, name), f"worktree-{name}"
    rel, facts, steps = f".claude/worktrees/{name}", [], []
    registered = path in registered_worktrees(run)
    if os.path.lexists(path):
        if registered:
            facts.append(f"folder {rel} is a git worktree")
            steps.append(f"`git worktree remove {rel}`")
        else:
            facts.append(f"folder {rel} is a plain folder, not a git worktree")
            steps.append(f"move or delete {rel} yourself")
    elif registered:
        facts.append(f"{rel} is a stale worktree registration (the folder is gone)")
        if path in worktree_locks(run):  # prune skips a locked registration
            steps.append(f"`git worktree unlock {rel}`")
        steps.append("`git worktree prune`")
    tip = commit_of(run, f"refs/heads/{branch}")
    if tip:
        want = commit_of(run, ref)
        count = run.git("rev-list", "--count", f"{want or ref}..{branch}", check=False)
        short = (want or ref)[:7]
        if tip == want:
            note = f"is at {short}; nothing is on it"
        elif count.returncode == 0 and count.stdout.strip() == "0":
            note = f"holds no commits beyond {short}; nothing is on it"
        elif count.returncode == 0:
            note = (f"holds {count.stdout.strip()} commit{'s' * (count.stdout.strip() != '1')} beyond {short}; "
                    "remove it only if you do not need them")
        else:
            note = "exists"
        facts.append(f"branch {branch} {note}")
        if not (registered and not os.path.lexists(path)):  # `branch -D` fails until the stale registration is pruned
            steps.append(f"`git branch -D {branch}`")
    if facts:
        raise Refused("; ".join(facts) + ". Nothing was created. To reuse this name: "
                      + ", then ".join(steps) + ", then rerun.")
    out = run.git("worktree", "add", "-q", "-b", branch, path, ref, check=False)
    if out.returncode != 0:
        raise Refused(f"git worktree add failed: {out.stderr.strip() or out.stdout.strip()}", 1)


def remove_worktree(run, name, ref):
    """Undo add_worktree after a failed start, only when nothing else lives there. Returns None when it
    removed them, else why it kept them. Best effort: the caller reports the original error."""
    path, branch = os.path.join(run.wt_dir, name), f"worktree-{name}"
    want = commit_of(run, ref)
    if not want or commit_of(run, f"refs/heads/{branch}") != want:
        return f"branch {branch} is no longer at {(want or ref)[:7]}"
    if os.path.isdir(path) and run.git("status", "--porcelain", cwd=path, check=False).stdout.strip():
        return "it has uncommitted changes"
    if os.path.isdir(path) and run.git("rev-parse", "HEAD", cwd=path, check=False).stdout.strip() != want:
        return f"it is not at {want[:7]}"
    run._sessions = None  # the failed start may have left a row
    try:
        real = os.path.realpath(path)
        if any(s.cwd and os.path.realpath(s.cwd) == real for s in run.sessions()):
            return "a session row uses it"
    except Refused as exc:
        return f"cannot tell whether a session uses it ({first_line(str(exc))})"
    run.git("worktree", "remove", "--force", path, check=False)
    run.git("branch", "-D", branch, check=False)
    return None


def drift_warning(run, name, ref, branch=True):
    """"" when the session's worktree is still at ref (and on its branch), else the warning for the event."""
    path = os.path.join(run.wt_dir, name)
    head = run.git("rev-parse", "HEAD", cwd=path, check=False).stdout.strip()
    on = run.git("branch", "--show-current", cwd=path, check=False).stdout.strip() == f"worktree-{name}"
    if head and head == commit_of(run, ref) and (on or not branch):
        return ""
    return f"the session's worktree is not at {ref[:7]}; claude may no longer reuse a prepared worktree"


def detached_or_wrong(run, wt, rel, on, branch):
    """The refusal for a task worktree that is not on its branch, with a fix that loses no commit."""
    if on:
        return f"{rel} is on {on}, not {branch}; run git -C {rel} switch {branch}"
    head = run.git("rev-parse", "HEAD", cwd=wt, check=False).stdout.strip()
    tip = commit_of(run, f"refs/heads/{branch}")
    if not tip:
        return f"{rel} is on a detached HEAD at {head[:7]} and {branch} does not exist; run git -C {rel} switch -c {branch}"
    if head == tip or run.git("merge-base", "--is-ancestor", tip, head, check=False).returncode == 0:
        return (f"{rel} is on a detached HEAD at {head[:7]}, which holds {branch} (at {tip[:7]}); "
                f"run git -C {rel} switch -C {branch} (this keeps the commits)")
    return (f"{rel} is on a detached HEAD at {head[:7]}, which is not built on {branch} (at {tip[:7]}). Both hold "
            f"commits the other lacks, so a plain switch would lose one: keep the detached commit with "
            f"git -C {rel} branch <name> {head[:7]}, then decide which one {branch} should be")


def change_id(run, base, tip, context=0):
    """A hash of the change base..tip that survives a rebase: the diff with `context` lines around each change, without
    line numbers or blob ids. A binary file keeps its index line."""
    out = subprocess.run(["git", "-C", run.root, "diff", f"-U{context}", "--no-color", "--no-ext-diff", "--no-textconv",
                          "--ignore-submodules=none", "--full-index", "--no-renames", base, tip, "--"], capture_output=True)
    if out.returncode != 0:
        raise Refused(f"git diff failed: {first_line(out.stderr.decode('utf-8', 'replace'))}", 1)
    kept = []
    for block in re.split(rb"(?m)^(?=diff --git )", out.stdout):
        lines = block.split(b"\n")
        binary = any(line.startswith(b"Binary files ") for line in lines)
        for line in lines:
            if line.startswith(b"index ") and not binary:
                continue
            kept.append(b"@@" if line.startswith(b"@@ ") else line)
    return hashlib.sha256(b"\n".join(kept)).hexdigest()


def same_change(run, task, old_head, new_head, ref=None):
    """(True, "") when new_head carries the same change as old_head, else (False, reason).
    `ref` is what the change is compared with; the default is run.target_ref(task)."""
    ref = ref or run.target_ref(task)
    base_new = run.git("merge-base", new_head, ref, check=False).stdout.strip()
    if not base_new:
        return False, f"{new_head[:7]} shares no history with {ref}"
    if run.git("cat-file", "-e", f"{old_head}^{{commit}}", check=False).returncode != 0:
        return False, f"the verified commit {old_head} is gone"
    # Two spans of the old change. The merge base with the target covers every attempt on the branch and
    # survives repeated rebases. The attempt's base meta covers a stacked task (--base a dependency's
    # branch) whose dependency was merged and dropped by the rebase. Either may match the new span.
    bases = [run.git("merge-base", old_head, ref, check=False).stdout.strip()]
    meta_base = (task.get("meta") or {}).get("base")
    if meta_base and run.git("merge-base", "--is-ancestor", meta_base, old_head, check=False).returncode == 0:
        bases.append(meta_base)
    bases = [b for i, b in enumerate(bases) if b and b not in bases[:i]]
    if not bases:
        return False, "no base meta"
    try:
        new_id = change_id(run, base_new, new_head)
        same = any(change_id(run, base, old_head) == new_id for base in bases)
    except Refused as exc:
        return False, str(exc)
    return (True, "") if same else (False, "different diff")


def open_blocks(task, snap=None):
    """Ids of the tasks that wait on this one and are not done or dropped."""
    found = []
    for b in task.get("blocks") or []:
        if isinstance(b, dict):  # from `tg show`
            if b["derived_status"] not in FINISHED:
                found.append(b["id"])
        elif snap is None or b not in snap.by_id or snap.by_id[b]["status"] not in FINISHED:  # from `tg ls`
            found.append(b)
    return found


def decision_text(text, task, snap=None, extra=""):
    blocks = open_blocks(task, snap) or [task["id"]]
    return f'run.py add "{text}" --type decision --meta decider=operator{extra} {DECISION_CARD} --blocks {" ".join(map(str, blocks))}'


def merge_base(run):
    """The branch the pr-manager queues requests for: [merge] base, else the host's default branch."""
    return run.config["merge"]["base"] or run.target({})


def worktree_locks(run, cached=False):
    """{real path: lock reason} for the locked worktrees git lists. The reason is "" for a lock without one."""
    out = worktree_list(run, cached)
    locks, path = {}, None
    for line in out.splitlines():
        if line.startswith("worktree "):
            path = os.path.realpath(line[len("worktree "):])
        elif line == "locked" or line.startswith("locked "):
            locks[path] = line[len("locked"):].strip()
    return locks


def merge_refs(run, task):
    """The refs that hold merged work. Local mode: the local branch the task merges into (its `target` meta, else
    merge.base, else the branch the main checkout is on); a detached or unknown target gives none, so nothing
    counts as merged. pr mode: the head the request merged (`pushed`) and the fetched target branch; never the
    main checkout's HEAD."""
    meta, refs = task.get("meta") or {}, []
    if run.pr_mode:
        if meta.get("pushed"):
            refs.append(str(meta["pushed"]))
        try:
            branch = run.target(task)
        except codehost.HostError:
            branch = None
        if branch:
            refs.append(f"refs/remotes/{run.config['merge']['remote']}/{branch}")
    else:
        branch = (meta.get("target") or run.config["merge"]["base"]
                  or run.git("branch", "--show-current", check=False).stdout.strip())
        if branch:
            refs.append(f"refs/heads/{branch}")
    return [r for r in refs if run.git("rev-parse", "--verify", "-q", f"{r}^{{commit}}", check=False).returncode == 0]


def merged_into(run, task, commit):
    """True when `commit` is an ancestor of one of merge_refs, or when a commit with the same patch is in it (a
    rebase or cherry-pick merge gives the change a new SHA). `git cherry <ref> <commit> <commit>^` prints
    `- <sha>` when <ref> holds an equivalent patch."""
    for ref in merge_refs(run, task):
        if run.git("merge-base", "--is-ancestor", commit, ref, check=False).returncode == 0:
            return True
        parent = run.git("rev-parse", "--verify", "-q", f"{commit}^", check=False).stdout.strip()
        if parent:
            out = run.git("cherry", ref, commit, parent, check=False)
            if out.returncode == 0 and out.stdout.strip().startswith("-"):
                return True
    return False


def disposable_patterns(config):
    """DISPOSABLE_DEFAULT without each pattern that merge.disposable turns off with "!", then the other
    merge.disposable patterns."""
    extra = config["merge"]["disposable"]
    off = {p[1:] for p in extra if p.startswith("!")}
    return [p for p in DISPOSABLE_DEFAULT if p not in off] + [p for p in extra if not p.startswith("!")]


def disposable(path, patterns):
    """True when an ignored path (relative to the worktree root; a folder ends in "/") is regenerable: the path,
    or a folder on its path, matches one of `patterns`. A pattern that ends in "/" matches only a folder. A
    pattern with no other "/" matches one name; a pattern with a "/" inside matches the path from the worktree
    root down to that name. fnmatch rules, case counts, and "*" matches "/" too."""
    parts = [part for part in path.split("/") if part]
    for index, name in enumerate(parts):
        folder = index < len(parts) - 1 or path.endswith("/")
        prefix = "/".join(parts[:index + 1])
        for pattern in patterns:
            core = pattern.strip("/")
            if not core or (pattern.endswith("/") and not folder):
                continue
            if fnmatch.fnmatchcase(prefix if "/" in core else name, core):
                return True
    return False


def git_remove(run, path):
    """`git worktree remove`, never forced, of a folder that in_use() lets go: Claude Code's lock is taken off first, and put
    back when git refuses. None, or why the folder stays."""
    reason = worktree_locks(run, cached=True).get(path)
    if reason is not None:
        out = run.git("worktree", "unlock", path, check=False)
        if out.returncode != 0:
            return f"git worktree unlock said: {first_line(out.stderr or out.stdout)}"
    out = run.git("worktree", "remove", path, check=False)
    if out.returncode == 0:
        return None
    if reason is not None:
        run.git("worktree", "lock", "--reason", reason, path, check=False)
    return f"git worktree remove said: {first_line(out.stderr or out.stdout)}"


def dependency_state(run, task, base):
    """"merged" when a dependency of the task is merged and its pushed or verified head holds `base` (the stacked base is
    that dependency's branch), "open" when such a dependency is closed and waits for its merge, else None."""
    for dep in task.get("depends_on") or []:
        found = run.show(dep["id"])
        meta = found.get("meta") or {}
        heads = [h for h in (commit_of(run, str(meta.get(k) or "")) for k in ("pushed", "verdict_ref")) if h]
        if not any(run.git("merge-base", "--is-ancestor", base, h, check=False).returncode == 0 for h in heads):
            continue
        if found["status"] == "done" or meta.get("merged_at"):
            return "merged"
        if unmerged(found):
            return "open"
    return None


def stale_base(run, task, head, warn=False):
    """(base, target, stale) when the task's base meta is a commit of another request that the target does not hold
    (stacked: --base a dependency's branch) although the request merged: the target holds every commit's patch (a rebase
    merge), merging the base into the target changes nothing (a squash merge), or a dependency task that holds the base
    is merged (a squash merge that the target changed again). `stale` is the base's commits the target lacks, newest
    first. Else None: no base, the base is not under `head`, the target holds it, or the dependency is not merged. With
    `warn`, a base that no open dependency holds and that none of these found merged gets a warn line."""
    tid, attempt = task["id"], wanted_attempt(task) or 1
    base = commit_of(run, str((task.get("meta") or {}).get("base") or ""))
    if not base or run.git("merge-base", "--is-ancestor", base, head, check=False).returncode != 0:
        return None
    try:
        target = run.target_ref(task)
    except codehost.HostError as exc:  # the remote or host cannot be reached: the push says so
        if warn:
            run.emit("warn", tid, attempt, None, f"stacked base {base[:7]} not checked against the target: {first_line(str(exc))}")
        return None
    if run.git("merge-base", "--is-ancestor", base, target, check=False).returncode == 0:
        return None
    stale = run.git("rev-list", f"{target}..{base}", check=False).stdout.split()
    if not stale:
        return None
    cherry = run.git("cherry", target, base, check=False).stdout.split("\n")
    landed = bool(cherry) and all(line.startswith("- ") for line in cherry if line)
    if not landed:
        fork = run.git("merge-base", base, target, check=False).stdout.strip()
        merged = run.git("merge-tree", "--write-tree", f"--merge-base={fork}", target, base, check=False)
        tree = run.git("rev-parse", f"{target}^{{tree}}", check=False).stdout.strip()
        landed = merged.returncode == 0 and merged.stdout.split("\n", 1)[0].strip() == tree
        if merged.returncode not in (0, 1) and warn:  # git older than 2.40 has no --merge-base
            run.emit("warn", tid, attempt, None, f"git merge-tree --write-tree --merge-base failed ({first_line(merged.stderr)}); "
                     f"a squash merge of the stacked base {base[:7]} is not detected (needs git 2.40 or newer)")
    state = None if landed else dependency_state(run, task, base)
    if state == "merged":
        landed = True
    elif not landed and state is None and warn:
        run.emit("warn", tid, attempt, None, f"stacked base {base[:7]} is not in {target} and no open dependency holds it; "
                 f"its {len(stale)} commit{'s' * (len(stale) != 1)} may be stale in the request")
    return (base, target, stale) if landed else None


def restore_head(run, wt, head):
    """Put the clean task worktree `wt` back at `head`, also when the check changed a tracked file. False when that fails."""
    run.git("reset", "--hard", head, cwd=wt, check=False)
    return run.git("rev-parse", "HEAD", cwd=wt, check=False).stdout.strip() == head


def after_rebase_check(run, cwd):
    """(state, why) of [merge] after_rebase run in `cwd`: CHECK_PASS when it is not set or exits 0, CHECK_FAIL with the
    exit code and the last lines of its output, CHECK_SKIPPED when it ran too long (its process group is killed)."""
    command = run.config["merge"]["after_rebase"]
    if not command:
        return CHECK_PASS, ""
    effect()
    proc = subprocess.Popen(command, shell=True, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            errors="replace", stdin=subprocess.DEVNULL, start_new_session=True)
    try:
        output, _ = proc.communicate(timeout=AFTER_REBASE_TIMEOUT)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(OSError):
            os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        return CHECK_SKIPPED, f"`{command}` ran longer than {AFTER_REBASE_TIMEOUT} seconds"
    if proc.returncode == 0:
        return CHECK_PASS, ""
    lines = output.strip().splitlines()[-AFTER_REBASE_TAIL:]
    return CHECK_FAIL, f"`{command}` exited {proc.returncode}" + (": " + " | ".join(lines) if lines else "")


def check_cache_lock(run):
    return mbx.locked(os.path.join(run.run_dir, "locks", "after-rebase-cache.lock"), mbx.lock_seconds(10))


def check_cache_read(run):
    try:
        with open(os.path.join(run.run_dir, "after-rebase-cache.json"), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, list) and len(v) == 2} if isinstance(data, dict) else {}


def check_cache_put(run, key, state, why):
    """Keep a pass or a failure of after_rebase under `key` (command, head, merge); nothing without a command."""
    if not run.config["merge"]["after_rebase"]:
        return
    try:
        with check_cache_lock(run):
            cache = check_cache_read(run)
            cache.pop(key, None)
            cache[key] = [state, why]
            temp = os.path.join(run.run_dir, f".after-rebase-cache.json.{os.getpid()}")
            with open(temp, "w", encoding="utf-8") as fh:
                json.dump(dict(list(cache.items())[-AFTER_REBASE_CACHE:]), fh)
            os.replace(temp, os.path.join(run.run_dir, "after-rebase-cache.json"))
    except (OSError, mbx.Fail):
        pass


def check_head(run, task, sha, merge=None):
    """(state, why) of after_rebase for a commit that no task worktree holds: it runs in a temporary detached worktree
    of `sha`, which is removed again. With `merge`, that commit is merged into `sha` first, without a commit: the tree
    a rebase onto `sha` would give. A pass or a failure is kept in .agentic-team/after-rebase-cache.json under the two
    commits and the command, so a later `record` does not run the command again; CHECK_SKIPPED (a machine problem)
    is never kept."""
    command = run.config["merge"]["after_rebase"]
    if not command:
        return CHECK_PASS, ""
    key = "\0".join([command, sha, merge or ""])
    try:
        with check_cache_lock(run):
            hit = check_cache_read(run).get(key)
    except mbx.Fail:
        hit = None
    if hit:
        return hit[0], hit[1]
    path = os.path.join(run.root, ".claude", "worktrees", f"after-rebase-{task['id']}")
    effect()
    if os.path.isfile(path):
        os.remove(path)
    shutil.rmtree(path, ignore_errors=True)
    run.git("worktree", "prune", check=False)
    added = run.git("worktree", "add", "-q", "--detach", path, sha, check=False)
    if added.returncode != 0:
        return CHECK_SKIPPED, f"git worktree add failed: {first_line(added.stderr)}"
    try:
        merged = run.git("merge", "--no-commit", "--no-ff", merge, cwd=path, check=False) if merge else None
        if merged is not None and merged.returncode != 0:
            return CHECK_SKIPPED, f"git merge failed: {first_line(merged.stderr or merged.stdout)}"
        state, why = after_rebase_check(run, path)
    finally:
        run.git("worktree", "remove", "--force", path, check=False)
        shutil.rmtree(path, ignore_errors=True)
        run.git("worktree", "prune", check=False)
    if state != CHECK_SKIPPED:
        check_cache_put(run, key, state, why)
    return state, why


def fetch_head(run, task, new):
    """The empty string when the request branch is fetched and holds `new`, else why not. This does not touch the
    task worktree."""
    meta, remote = task["meta"], run.config["merge"]["remote"]
    pr_branch = request_branch(run, task)
    fetched = run.git("fetch", remote, f"refs/heads/{pr_branch}", check=False)
    if fetched.returncode != 0:
        return first_line(fetched.stderr)
    return "" if commit_of(run, new) else f"{new[:7]} is not on {remote}/{pr_branch}"


def in_target(run, task, sha=None, by_tree=False):
    """(True, how) when the task's commit is in its target branch, else (False, why). First merged_into: the
    commit, or one with the same patch, is in the fetched target. Else `git merge-tree --write-tree <target> <commit>`:
    when merging the commit into the target gives the target's own tree, the target holds the change already (a squash
    merge, or a rebase merge of several commits). A conflict, or a change the target does not have, is no proof. `sha`
    defaults to the verified commit; publish passes the head it is about to push, with `by_tree`: only ancestry of the target or an unchanged target tree count, not the patch of the top commit alone
    (`git cherry` sees one commit, so a partial overlap or a later revert would pass it)."""
    sha = str(sha or task["meta"]["verdict_ref"])
    ref = run.target_ref(task)
    if not commit_of(run, sha):
        return False, f"{sha[:7]} is not in this clone"
    if by_tree:
        if run.git("merge-base", "--is-ancestor", sha, ref, check=False).returncode == 0:
            return True, f"{sha[:7]} is in {ref}"
    elif merged_into(run, task, sha):
        return True, f"{sha[:7]} is in {ref}"
    out = run.git("merge-tree", "--write-tree", ref, sha, check=False)
    if out.returncode not in (0, 1):
        return False, f"git merge-tree failed: {first_line(out.stderr) or 'no output'}"
    tree = out.stdout.split("\n", 1)[0].strip() if out.returncode == 0 else ""
    if tree and tree == run.git("rev-parse", "--verify", "-q", f"{ref}^{{tree}}", check=False).stdout.strip():
        return True, f"{ref} holds the change of {sha[:7]}"
    return False, f"{ref} does not hold the change of {sha[:7]}"


def target_name(run, task):
    """The name of the branch the task merges into: run.target in pr mode; in local mode the target meta, merge.base, else
    the branch of the main checkout (as merge_refs)."""
    if run.pr_mode:
        return run.target(task)
    return (str((task.get("meta") or {}).get("target") or "") or run.config["merge"]["base"]
            or run.git("branch", "--show-current", check=False).stdout.strip() or "HEAD")


def conflicts_with_target(run, task, head, p=None, checked=False):
    """The `rebase` round kind: (True, onto, why) when the change at `head` conflicts with the task's target, as the host
    says (request `p` is DIRTY) or as `git merge-tree --write-tree <target> <head>` finds; else (False, onto, why). `onto`
    is the target commit: the fetched remote branch in pr mode, the local target branch in local mode. With `checked`, a
    change that merges cleanly but fails [merge] after_rebase on the merged tree counts as a conflict too; when that check
    cannot run, the answer is (None, onto, why)."""
    name = target_name(run, task)
    onto = commit_of(run, run.target_ref(task) if run.pr_mode else f"refs/heads/{name}")
    if not onto:
        return False, None, f"the target branch {name} is not in this clone"
    if p is not None and p.merge_state == "DIRTY":
        return True, onto, f"{run.host().label(p.number)} conflicts with {name} (the host says so)"
    if not commit_of(run, head):
        return False, onto, f"{head[:7]} is not a commit in this clone"
    out = run.git("merge-tree", "--write-tree", onto, head, check=False)
    if out.returncode == 1 and COMMIT_SHA.fullmatch(out.stdout.split("\n", 1)[0].strip()):  # exit 1 with a tree: a conflict
        return True, onto, f"it conflicts with {name} at {onto[:7]} (git merge-tree)"
    if out.returncode != 0:
        return False, onto, f"git merge-tree failed: {first_line(out.stderr) or 'no output'}"
    if checked:
        state, bad = check_head(run, task, onto, merge=head)
        if state == CHECK_FAIL:
            return True, onto, f"{head[:7]} merges into {name} at {onto[:7]} without a conflict, but after_rebase failed: {bad}"
        if state == CHECK_SKIPPED:
            return None, onto, f"after_rebase could not run on {head[:7]} merged into {name} at {onto[:7]}: {bad}"
    return False, onto, f"{head[:7]} merges into {name} at {onto[:7]} with no conflict"


def git_operation(run, wt):
    """The git operation in progress in worktree `wt` that `git <op> --abort` undoes: rebase, merge, cherry-pick, or None."""
    for op, names in (("rebase", ("rebase-merge", "rebase-apply")), ("merge", ("MERGE_HEAD",)),
                      ("cherry-pick", ("CHERRY_PICK_HEAD",))):
        for name in names:
            if os.path.exists(os.path.join(wt, run.git("rev-parse", "--git-path", name, cwd=wt).stdout.strip())):
                return op
    return None


def branch_at(run, tid, attempt, worker, ref, task=None):
    """(branch, ref): the task branch, checked to still be at `ref`. With `task`, a branch at another
    head is accepted when it carries the same change, and the new head is returned."""
    branch = (tail_or_none(BRANCH_LINE.search(worker["body"])) if worker else None) or task_branch(tid)
    out = run.git("rev-parse", "--verify", f"refs/heads/{branch}", check=False)
    if out.returncode != 0:
        raise Refused(f"branch {branch} not found; the output is gone, re-verify or pass --ref with checksums")
    tip = out.stdout.strip()
    if tip.startswith(ref):
        return branch, ref
    if task is None:
        raise Refused(f"branch {branch} is at {tip}, not {ref}: the output changed after the verdict; re-verify")
    same, why = same_change(run, task, ref, tip)
    if not same:
        raise Refused(f"branch {branch} is at {tip[:7]}, not {ref[:7]}: the change differs ({why}); re-verify")
    return branch, tip


def diff_output(run, before, after, *args, paths=()):
    out = subprocess.run(["git", "-C", run.root, *mrules.DIFF, *args, before, after, "--", *paths], capture_output=True)
    if out.returncode != 0:
        raise Refused(f"git diff {before[:12]} {after[:12]} failed: {first_line(out.stderr.decode('utf-8', 'replace'))}", 1)
    return out.stdout.decode("utf-8", "backslashreplace")


def read_diff(run, before, after):
    """What the merge rules read of a change: (its entries, the line counts of each file)."""
    return (mrules.parse_names(diff_output(run, before, after, "--name-status")),
            mrules.parse_counts(diff_output(run, before, after, "--numstat")))


def git_ok(cwd, *cmd):
    """The stdout of a git command in `cwd`, or None when it fails."""
    try:
        done = subprocess.run(["git", "-c", "core.fsmonitor=false", *cmd], cwd=cwd, check=False, capture_output=True,
                              text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None
