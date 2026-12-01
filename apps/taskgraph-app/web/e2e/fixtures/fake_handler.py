"""A decision handler for the e2e suite. It writes real rows to the store, as `run.py decide` does.

handler.json next to TASKGRAPH_DB steers it: {"project": "vmt", "race": {"63": {"choice": "A", "via": "manager"}},
"fail": [id], "delivery": "socket"}. Each call is logged with the content of its files.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

state = Path(os.environ["TASKGRAPH_DB"]).parent
config = json.loads((state / "handler.json").read_text())
TG = Path(__file__).resolve().parents[5] / "plugins" / "taskgraph" / "skills" / "taskgraph" / "scripts" / "tg.py"

parser = argparse.ArgumentParser()
parser.add_argument("id", type=int)
parser.add_argument("--choice")
parser.add_argument("--note-file")
parser.add_argument("--custom-file")
parser.add_argument("--by")
parser.add_argument("--via")
parser.add_argument("--json", action="store_true")
parser.add_argument("--override", action="store_true")
args = parser.parse_args()

files = {flag: Path(path).read_text() for flag, path in (("note", args.note_file), ("custom", args.custom_file)) if path}
with (state / "handler-calls.jsonl").open("a") as f:
    f.write(json.dumps({"argv": sys.argv[1:], "files": files}) + "\n")


def tg(*cmd):
    done = subprocess.run([sys.executable, str(TG), "--project", config["project"], "--json", *cmd], capture_output=True, text=True)
    if done.returncode:
        print(done.stderr, file=sys.stderr)
        sys.exit(1)
    return json.loads(done.stdout) if done.stdout.strip() else None


def finish(code, **reply):
    print(json.dumps(reply))
    sys.exit(code)


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def label_of(choice):
    node = tg("show", str(args.id))
    return next((o["label"] for o in node["meta"].get("options", []) if o["key"] == choice), "")


def add_row(status, choice, via, by="operator", text=None, label=""):
    body = f"Choice: {choice}\nVia: {via}\nAt: {now()}\n"
    if choice == "custom":
        body += "Custom:\n" + "\n".join("    " + line for line in text.splitlines())
    else:
        body += f"Label: {label}\n" + (f"Note: {text}\n" if text else "")
    return tg("result", "add", str(args.id), "--kind", "decision", "--status", status, "--by", by, "--body", body, "--summary", f"{choice}: {label or 'custom'}")["id"]


if args.id in config.get("fail", []):
    print("the handler broke", file=sys.stderr)
    sys.exit(1)
task = tg("show", str(args.id))
rows = [r for r in tg("result", "ls", str(args.id), "--kind", "decision") or [] if r["status"] in ("DECIDED", "DEFAULTED")]
race = config.get("race", {}).get(str(args.id))
if race and not rows:
    add_row("DECIDED", race["choice"], race["via"], text=None, label=label_of(race["choice"]))
    tg("done", str(args.id))
    finish(3, state="already_decided")
if rows and not args.override:
    finish(5 if rows[0]["status"] == "DEFAULTED" else 3, state="defaulted" if rows[0]["status"] == "DEFAULTED" else "already_decided")
if task["status"] == "done" and not rows:
    finish(4, state="closed")
custom = files.get("custom")
if args.override:
    row = add_row("OVERRIDE", args.choice or "custom", "page", text=custom or files.get("note"), label=label_of(args.choice))
    finish(0, state="recorded", needs_replan=False, delivery=config.get("delivery", "socket"), row=row)
row = add_row("DECIDED", args.choice or "custom", "page", text=custom or files.get("note"), label=label_of(args.choice))
if custom:
    tg("edit", str(args.id), "--meta", "needs_replan=true")
    tg("start", str(args.id))
else:
    tg("done", str(args.id))
finish(0, state="recorded", needs_replan=bool(custom), delivery=config.get("delivery", "socket"), row=row)
