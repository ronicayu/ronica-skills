"""A session provider for the e2e suite. provider.json next to TASKGRAPH_DB holds the reply; each call is logged."""
import json
import os
import sys
import time
from pathlib import Path

state = Path(os.environ["TASKGRAPH_DB"]).parent
request = json.loads(sys.stdin.read())
with (state / "provider-calls.log").open("a") as f:
    f.write(json.dumps({"at": time.time(), "tasks": request["tasks"]}) + "\n")
config = json.loads((state / "provider.json").read_text())
if config.get("fail"):
    print(config["fail"], file=sys.stderr)
    sys.exit(1)
tasks = {str(t): config["tasks"].get(str(t), {"sessions": []}) for t in request["tasks"]}
print(json.dumps({"version": 1, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "tasks": tasks, "manager": config.get("manager")}))
