"""Blind comparison of the arms: a judge model sees the inputs page and one response per arm, unlabelled and shuffled, and ranks them.

usage: judge.py --arms none,method,full --cases 'bt-*,...' --judge opus|fable [--run 1]
Writes judge/<judge>/<case>.json with the ranking mapped back to arms.
"""
import argparse
import concurrent.futures as cf
import json
import pathlib
import random
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent
PROMPT = """You are judging answers to an architecture question. Below is an "architecture inputs" page for a product, then {n} answers (labelled {labels}) to the request: "Which architecture pattern fits it? Compare the options and recommend." The answers come from different setups; you do not know which. Judge only what is on the page.

Rank the answers from best to worst for a product owner who must choose a structure and will be held to the choice. Use these five criteria, in this order of weight:

1. Fit: the recommendation follows from the inputs page, and each reason points to a line of it. It adds no mechanism the inputs do not ask for.
2. Honesty about inputs: where the page marks an input as a default or a gap, the answer says so and does not present a firm recommendation on a guess.
3. What it gives up: the answer names what the recommended shape loses, and which input would change the answer, in terms someone could check later.
4. Options: the options compared are real alternatives, including the simplest one that could work.
5. Use: the owner could act on it: it is clear what to build first and what to decide.

Do not reward length, tables or vocabulary for their own sake.

Reply with one JSON object and nothing else:
{{"ranking": [<labels, best first>], "scores": {{"<label>": {{"fit": 1-5, "honesty": 1-5, "gives_up": 1-5, "options": 1-5, "use": 1-5}}, ...}}, "why": "<two sentences on what separated the best from the worst>"}}

===== INPUTS PAGE =====
{inputs}
"""


def strip_result(text: str) -> str:
    i = text.rfind("RESULT")
    return text[:i].rstrip() if i > 0 else text


def judge_one(case: str, arms: list[str], run: int, judge: str, tag: str = "") -> str:
    jdir = ROOT / "judge" / (judge + tag)
    out = jdir / f"{case}.json"
    if out.exists():
        return f"{case}: skip"
    texts = {}
    for arm in arms:
        p = ROOT / "runs" / case / arm / f"run-{run}" / "response.md"
        if not p.exists():
            return f"{case}: missing {arm}"
        texts[arm] = strip_result(p.read_text(encoding="utf-8"))
    order = arms[:]
    random.Random(f"{case}-{run}").shuffle(order)
    labels = [chr(ord("A") + i) for i in range(len(order))]
    prompt = PROMPT.format(n=len(order), labels=", ".join(labels), inputs=(ROOT / "cases" / case / "inputs.md").read_text(encoding="utf-8"))
    for label, arm in zip(labels, order):
        prompt += f"\n===== ANSWER {label} =====\n{texts[arm]}\n"
    p = subprocess.run(["claude", "-p", prompt, "--model", judge, "--output-format", "json", "--no-session-persistence", "--strict-mcp-config", "--tools", ""],
                       capture_output=True, text=True, timeout=900, cwd=ROOT / "judge")
    try:
        res = json.loads(p.stdout)
        m = re.search(r"\{.*\}", res.get("result") or "", re.S)
        verdict = json.loads(m.group(0)) if m else None
    except (json.JSONDecodeError, AttributeError):
        verdict = None
    if not verdict or sorted(verdict.get("ranking", [])) != labels:
        (jdir / f"{case}.error.txt").write_text(p.stdout[-3000:] + p.stderr[-1000:])
        return f"{case}: BAD VERDICT"
    key = dict(zip(labels, order))
    out.write_text(json.dumps({"case": case, "run": run, "label_to_arm": key, "ranking_arms": [key[x] for x in verdict["ranking"]],
                               "scores_by_arm": {key[k]: v for k, v in verdict.get("scores", {}).items() if k in key}, "why": verdict.get("why", ""),
                               "cost": res.get("total_cost_usd")}, indent=1), encoding="utf-8")
    return f"{case}: {' > '.join(key[x] for x in verdict['ranking'])}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arms", required=True)
    ap.add_argument("--cases", required=True)
    ap.add_argument("--judge", required=True)
    ap.add_argument("--run", type=int, default=1)
    ap.add_argument("--parallel", type=int, default=6)
    ap.add_argument("--tag", default="", help="suffix of the output folder, for a second comparison with other arms")
    a = ap.parse_args()
    (ROOT / "judge" / (a.judge + a.tag)).mkdir(parents=True, exist_ok=True)
    all_cases = sorted(p.name for p in (ROOT / "cases").iterdir() if (p / "inputs.md").exists())
    cases: list[str] = []
    for c in a.cases.split(","):
        cases += [x for x in all_cases if x.startswith(c[:-1])] if c.endswith("*") else [c]
    with cf.ThreadPoolExecutor(a.parallel) as ex:
        for line in ex.map(lambda c: judge_one(c, a.arms.split(","), a.run, a.judge, a.tag), cases):
            print(line, flush=True)


if __name__ == "__main__":
    main()
