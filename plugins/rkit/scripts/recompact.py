#!/usr/bin/env python3
"""The SessionStart(compact) hook: tell the Manager what to do again after a context compaction.

Reads the hook input (JSON on stdin: session_id, cwd). Finds the project's run directory from cwd (the nearest
directory upward that holds .rkit.toml, then its .rkit/; the old names count too). Prints nothing unless session_id equals the
first line of <run dir>/rkit-manager-session, which run.py writes from $CLAUDE_CODE_SESSION_ID. Then it prints
hookSpecificOutput.additionalContext: a short fixed text that says to read agents/manager.md and to run `run.py prime`
now. The state, the standing orders and the manager orders come from `prime`, so they have one source and this output
stays small.
Any error: exit 0, no output. It never blocks a session start. Stdlib only.
"""

import json
import os
import sys

import names

PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def find_root(cwd):
    here = os.path.abspath(cwd)
    while True:
        if os.path.isfile(names.path(here, "config")):
            return here
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def build():
    run = os.path.join(PLUGIN, "scripts", "run")
    return "\n".join([
        "CONTEXT WAS JUST COMPACTED. This session is the Agentic Team Manager of this project. Before any other action:",
        f"1. Read {os.path.join(PLUGIN, 'agents', 'manager.md')} in full with the Read tool and follow it (ignore its "
        f"frontmatter). `${{CLAUDE_PLUGIN_ROOT}}` in it and in the files it names means {PLUGIN}. Write the real path "
        "in every Bash command. Read a principle file again before you apply it, even one you read before.",
        f"2. Run `\"{run}\" prime` now. It prints the state of every task in flight, the open decisions and asks, the "
        "standing orders and the manager orders. They override your summary where they differ.",
        f"3. Then act on `\"{run}\" record` and start `\"{run}\" wait` in the background if none is running.",
    ]) + "\n"


def main():
    data = json.load(sys.stdin)
    session, cwd = data.get("session_id"), data.get("cwd")
    if not isinstance(session, str) or not session or not isinstance(cwd, str):
        return
    root = find_root(cwd)
    if not root:
        return
    run_dir = names.path(root, "state")
    with open(os.path.join(run_dir, "rkit-manager-session"), encoding="utf-8") as fh:
        if fh.read().strip() != session:
            return
    text = build()
    sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}}))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
