#!/usr/bin/env python3
"""A scripted `tg` for the app's unit tests. It prints fixed JSON for each command and logs every call.

FAKE_TG_STATE names a folder with fake.json:
  {"version": {...reply of `version`...}, "commands": {"decisions": {...}, "graph-data": {...}, "projects": [...], "graph": "<html>"},
   "sleep": {"decisions": 0.5}, "exit": {"decisions": 1}, "stderr": "text", "garbage": ["decisions"], "child": ["version"],
   "by_project": {"name": {...the same keys, for that project...}}}
A key "graph-data:slim", "graph-data:details" or "graph:slim" in "commands" answers that command with `--finished=` that mode.
`child` starts a `sleep 60` that outlives the call (a test then checks that a timeout kills the whole process group).
Each call appends one JSON line to calls.jsonl: argv, the whole environment and the working directory.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

state = Path(os.environ["FAKE_TG_STATE"])
argv = sys.argv[1:]
project = next((a.split("=", 1)[1] for a in argv if a.startswith("--project=")), "")
command = next((a for a in argv if not a.startswith("--")), "")
config = json.loads((state / "fake.json").read_text())
config = {**config, **config.get("by_project", {}).get(project, {})}
start = time.time()
with (state / "calls.jsonl").open("a") as f:
    f.write(json.dumps({"argv": argv, "project": project, "command": command, "env": dict(os.environ), "cwd": os.getcwd(), "pid": os.getpid(), "start": start}) + "\n")
if command in config.get("child", []):
    child = subprocess.Popen(["sleep", "60"])
    (state / "child.pid").write_text(str(child.pid))
time.sleep(config.get("sleep", {}).get(command, 0))
with (state / "calls.jsonl").open("a") as f:
    f.write(json.dumps({"end": time.time(), "pid": os.getpid()}) + "\n")
if config.get("stderr"):
    print(config["stderr"], file=sys.stderr)
code = config.get("exit", {}).get(command, 0)
if code:
    sys.exit(code)
if command in config.get("garbage", []):
    print("not json {")
    sys.exit(0)
finished = next((a.split("=", 1)[1] for a in argv if a.startswith("--finished=")), None)
reply = config["version"] if command == "version" else config["commands"].get(f"{command}:{finished}", config["commands"].get(command))
print(reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False))
