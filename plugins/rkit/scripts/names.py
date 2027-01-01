"""The names of rkit's files in a project, and the move to them (`run.py migrate`).

A project has one layout. It is the old one while `.agentic-team.toml` is there and `.rkit.toml` is not: then every file
keeps its old name, a new local file included, because the project's .gitignore knows only those names. Else it is the
new one. A file of the other layout that is not a link to its counterpart is a conflict, so two state folders or two
config files are never read side by side. Stdlib only: a hook imports this module.
"""

import os
import subprocess

NEW = {"config": ".rkit.toml", "local": ".rkit.local.toml", "state": ".rkit", "claude": os.path.join(".claude", "rkit")}
OLD = {"config": ".agentic-team.toml", "local": ".agentic-team.local.toml", "state": ".agentic-team",
       "claude": os.path.join(".claude", "agentic-team")}
SCRATCH = ".rkit-scratch"  # in a worktree, the one folder for a session's temporary files
OLD_SCRATCH = ".agentic-team-scratch"


def legacy(root):
    return os.path.isfile(os.path.join(root, OLD["config"])) and not os.path.lexists(os.path.join(root, NEW["config"]))


def layout(root):
    """{kind: name relative to the root} of the project at `root`."""
    return OLD if legacy(root) else NEW


def path(root, kind):
    return os.path.join(root, layout(root)[kind])


def state_folder(worktree):
    """The name of the report folder of a worktree. An attempt that started before 0.61.0 keeps its old folder, which its
    brief names."""
    if os.path.isdir(os.path.join(worktree, OLD["state"])) and not os.path.lexists(os.path.join(worktree, NEW["state"])):
        return OLD["state"]
    return NEW["state"]


def conflicts(root):
    """One text for each file of the other layout that is not a link to its counterpart."""
    here, other = layout(root), NEW if legacy(root) else OLD
    found = []
    for kind, name in other.items():
        there = os.path.join(root, name)
        if not os.path.lexists(there):
            continue
        if os.path.islink(there) and os.path.realpath(there) == os.path.realpath(os.path.join(root, here[kind])):
            continue
        found.append(f"{name} is there beside the layout that uses {here[kind]}; merge it into {here[kind]} and remove it"
                     + (", or run `run.py migrate`" if legacy(root) else ""))
    return found


def git(root, *args):
    return subprocess.run(["git", "-C", root, *args], capture_output=True, text=True, check=False)


def add_lines(file, lines):
    """Add each of `lines` that `file` does not have. Returns the added ones."""
    text = ""
    if os.path.exists(file):
        with open(file, encoding="utf-8") as fh:
            text = fh.read()
    new = [line for line in lines if line not in text.splitlines()]
    if new:
        os.makedirs(os.path.dirname(file), exist_ok=True)
        with open(file, "a", encoding="utf-8") as fh:
            fh.write(("\n" if text and not text.endswith("\n") else "") + "".join(f"{line}\n" for line in new))
    return new


def migrate(root, links=False):
    """Move a project from the old names to the new ones. Returns (ok, lines to print). It commits nothing. The state
    folder always leaves an untracked link at its old name, because running sessions hold paths into it. With `links`,
    the config files and .claude/agentic-team leave one too, for a machine that still runs an older rkit."""
    if not legacy(root):
        if os.path.isfile(os.path.join(root, NEW["config"])):
            return True, [f"nothing to move: this project already uses {NEW['config']}"]
        return False, [f"no {OLD['config']} in {root}"]
    moves = [(kind, OLD[kind], NEW[kind]) for kind in ("config", "local", "state", "claude")
             if os.path.lexists(os.path.join(root, OLD[kind]))]
    taken = [new for _, _, new in moves if os.path.lexists(os.path.join(root, new))]
    if taken:
        return False, [f"{name} is there already; merge or remove it first" for name in taken]
    said = []
    for kind, old, new in moves:
        tracked = bool(git(root, "ls-files", "--", old).stdout.strip())
        if tracked:
            moved = git(root, "mv", "--", old, new)
            if moved.returncode != 0:
                return False, said + [f"git mv {old} {new} failed: {moved.stderr.strip()}; run migrate again after a fix"]
        else:
            os.rename(os.path.join(root, old), os.path.join(root, new))
        said.append(f"moved {old} -> {new}")
        if kind == "state" or links:
            os.symlink(os.path.basename(new), os.path.join(root, old))
            if tracked:
                git(root, "add", "--", old)
            said.append(f"linked {old} -> {new}")
    if add_lines(os.path.join(root, ".gitignore"), [f"{NEW['state']}/", NEW["local"]]):
        said.append("added the new names to .gitignore")
    exclude = git(root, "rev-parse", "--git-path", "info/exclude").stdout.strip()
    # no trailing slash: git does not treat a link to a folder as a folder
    add_lines(os.path.join(root, exclude), [f"/{NEW['state']}/", f"/{OLD['state']}"])
    mentions = git(root, "grep", "-l", "-F", OLD["state"], "--", ".", f":(exclude){OLD['state']}").stdout.split()
    if mentions:
        said.append(f"these files still name {OLD['state']}, change them by hand: {', '.join(mentions[:10])}"
                    + (f", and {len(mentions) - 10} more" if len(mentions) > 10 else ""))
    said.append("review `git status`, then commit the moves and .gitignore before the next launch")
    said.append("restart the Manager and the pr-manager: a running session still reads the old names")
    return True, said
