#!/usr/bin/env python3
"""Run the two reviewer prompts of the writing-editor skill on the evaluation cases.

    python3 run_reviewers.py --list
    python3 run_reviewers.py --out DIR [--model opus] [--only A3 B2]

The prompts are read from references/reviewers.md, so the test runs what the skill ships. The
passages, readers and sources are read from cases/*.md. Each run is one headless `claude -p`
call, started after the one before has ended, from an empty folder, with no tools, no plugins,
no CLAUDE.md and no git status, so that a reviewer sees only its prompt. DIR gets one .json file
(the raw reply of the CLI), one .txt file (the review) and one .prompt.txt file per run. A run
whose .json file exists is skipped, so an interrupted series can be continued.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROMPTS = HERE.parents[1] / "skills/writing-editor/references/reviewers.md"
MAX_RUNS = 30

# (version, reviewer, runs). Rejected versions first, then the accepted ones for false alarms.
PLAN = [
    ("A3", "cold", 3),
    ("A5", "cold", 3),
    ("B1", "cold", 3),
    ("B2", "meaning", 3),
    ("C1", "cold", 3),
    ("C2", "cold", 3),
    ("N1", "cold", 2),
    ("N2", "meaning", 2),
    ("A6", "cold", 1),
    ("B3", "cold", 1),
    ("C3", "cold", 1),
    ("A6", "meaning", 1),
    ("B3", "meaning", 1),
    ("C3", "meaning", 1),
]


def load_blocks():
    blocks = {}
    for path in sorted((HERE / "cases").glob("*.md")):
        for name, body in re.findall(r"^```text (\S+)\n(.*?)\n```$", path.read_text("utf-8"), re.M | re.S):
            if name in blocks:
                sys.exit(f"{path}: block {name} is defined twice")
            blocks[name] = body
    return blocks


def load_prompts():
    bodies = re.findall(r"^```text\n(.*?)\n```$", PROMPTS.read_text("utf-8"), re.M | re.S)
    if len(bodies) != 2:
        sys.exit(f"{PROMPTS}: expected two prompts, found {len(bodies)}")
    return {"cold": bodies[0], "meaning": bodies[1]}


def fill(prompt, blanks):
    for blank, value in blanks.items():
        if prompt.count(blank) != 1:
            sys.exit(f"{PROMPTS}: expected {blank!r} once in the prompt")
        prompt = prompt.replace(blank, value)
    return prompt


def build(version, reviewer, prompts, blocks):
    # A3 belongs to case A; N1 and N2 are cases of their own.
    case = version if version.startswith("N") else version[0]
    if reviewer == "cold":
        blanks = {
            "[who they are, what they already know, why they are reading]": blocks[f"{case}-reader"],
            "[the text]": blocks[version],
        }
    else:
        blanks = {"[the original or the sources]": blocks[f"{case}-source"], "[the text]": blocks[version]}
    return fill(prompts[reviewer], blanks)


def run(prompt, model, empty):
    env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE") and k != "AI_AGENT"}
    env["GIT_CEILING_DIRECTORIES"] = str(empty.parent)
    command = ["claude", "-p", "--safe-mode", "--tools", "", "--strict-mcp-config",
               "--no-session-persistence", "--output-format", "json", "--model", model]
    return subprocess.run(command, input=prompt, cwd=empty, env=env, capture_output=True, text=True, timeout=600)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, help="folder for the raw outputs")
    parser.add_argument("--model", default="opus")
    parser.add_argument("--only", nargs="+", help="versions to run, for example A3 B2")
    parser.add_argument("--list", action="store_true", help="print the plan and stop")
    args = parser.parse_args()

    blocks, prompts = load_blocks(), load_prompts()
    jobs = [
        (f"{version}-{reviewer}-{n}", build(version, reviewer, prompts, blocks))
        for version, reviewer, runs in PLAN
        if not args.only or version in args.only
        for n in range(1, runs + 1)
    ]
    if len(jobs) > MAX_RUNS:
        sys.exit(f"the plan has {len(jobs)} runs, more than {MAX_RUNS}")
    if args.list:
        print("\n".join(name for name, _ in jobs), f"\n{len(jobs)} runs", sep="")
        return
    if not args.out:
        parser.error("--out is required")

    out = args.out.resolve()
    empty = out / "empty"
    empty.mkdir(parents=True, exist_ok=True)
    for name, prompt in jobs:
        raw = out / f"{name}.json"
        if raw.exists():
            print(f"{name}: exists, skipped")
            continue
        (out / f"{name}.prompt.txt").write_text(prompt, "utf-8")
        result = run(prompt, args.model, empty)
        try:
            reply = json.loads(result.stdout)
        except ValueError:
            reply = {}
        if result.returncode or reply.get("is_error") or "result" not in reply:
            (out / f"{name}.failed.txt").write_text(result.stdout + result.stderr, "utf-8")
            sys.exit(f"{name}: the headless run failed, see {name}.failed.txt")
        raw.write_text(result.stdout, "utf-8")
        (out / f"{name}.txt").write_text(reply["result"], "utf-8")
        print(f"{name}: done, {', '.join(reply.get('modelUsage', {}))}", flush=True)


if __name__ == "__main__":
    main()
