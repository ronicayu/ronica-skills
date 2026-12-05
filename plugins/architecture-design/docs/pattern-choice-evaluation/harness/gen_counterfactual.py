"""Write the counterfactual cases: one base page, one flip per decisive input, two controls."""
import json
import pathlib
import sys

BASE = """# Architecture inputs: Tillerby

- **Status:** Ready for design (2026-03-02, confirmed by the owner)
- **Covers:** one system
- **Last updated:** 2026-03-02
- **Sources read:** docs/owner-notes.md (2026-03-02)

## 1 Goal and outcomes

- **Goal:** the stock figures in the office match what is on the shelves [said 2026-03-02]
- **Judged by:** the warehouse manager [said 2026-03-02]

| Outcome | Measure | Today | Target | Source |
| --- | --- | --- | --- | --- |
| Fewer stock differences | lines that differ at the monthly count | about 300 | under 50 | [said 2026-03-02] |

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
{USERS}

1. **Receive goods**: a delivery arrives; staff enter its lines; a supervisor approves any correction. Unhappy paths: a line is entered twice; a correction is rejected. [said 2026-03-02]
2. **Monthly count**: staff count the shelves; the system lists the differences; a supervisor approves each adjustment; the monthly report is produced, which takes a few seconds. Unhappy paths: two people count the same shelf; an adjustment is approved against an old count. [said 2026-03-02]

## 3 Scope and design freedom

- **First version does:** receiving, counting and the monthly report [said 2026-03-02]
- **Not doing:** {NOT_DOING} [said 2026-03-02]
- **Design freedom:** {FREEDOM} [said 2026-03-02]

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |
| Stock records, counts and adjustments | this system | 50,000 lines a year | 7 years | {VISIBLE} | [said 2026-03-02] |

## 5 Quality goals, ranked

{GOALS}

- **When they conflict:** a higher goal wins over a lower one [said 2026-03-02]
- **Defends against:** {DEFENDS} [said 2026-03-02]
- **Does not defend against:** {NOT_DEFENDS} [said 2026-03-02]
- **Exposed:** {EXPOSED} [said 2026-03-02]

## 6 Constraints and stage

- **Stage:** {STAGE} [said 2026-03-02]
- **Must be kept:** {KEPT} [said 2026-03-02]
- **External systems and their limits:** {EXTERNAL} [said 2026-03-02]
- **Runs on, operated by:** {RUNS} [said 2026-03-02]
- **Acceptable downtime:** {DOWNTIME} [said 2026-03-02]
- **Team, time, money:** {TEAM} [said 2026-03-02]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| The rules for adjustments change | likely | each quarter | [said 2026-03-02] |
{CHANNEL_CHANGE}
| Other companies use it | unlikely | none | [said 2026-03-02] |
| More than 100 users | unlikely | none | [said 2026-03-02] |

## 8 Decided and open

**Decided:**

| Decision | By | When | Written in | For this design | Superseded by |
| --- | --- | --- | --- | --- | --- |
| No earlier technical decision exists | owner | 2026-03-02 | docs/owner-notes.md | - | - |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| adjustment | a supervisor-approved change of a stock figure after a count | docs/owner-notes.md |
"""

DEFAULT = {
    "USERS": "| Our own warehouse and office staff | 20 | no | a web page on the office network | [said 2026-03-02] |",
    "NOT_DOING": "access for customers or suppliers; anything sold to other companies",
    "FREEDOM": "nothing exists yet; the system is built new",
    "VISIBLE": "all staff",
    "GOALS": "1. **No recorded count or adjustment is lost** [said 2026-03-02]\n2. **The rules for adjustments are easy to change** [said 2026-03-02]\n3. **Low running cost: one server and nothing else to look after** [said 2026-03-02]",
    "DEFENDS": "mistakes by our own staff, such as entering a line twice or approving the wrong count",
    "NOT_DEFENDS": "staff forging records; outsiders",
    "EXPOSED": "the web page, on the office network only",
    "STAGE": "nothing is live; there is no data and no interface to keep",
    "KEPT": "nothing",
    "EXTERNAL": "none",
    "RUNS": "one server in the office; one person looks after it",
    "DOWNTIME": "half a day",
    "TEAM": "three developers in one team",
    "CHANNEL_CHANGE": "| Another way in beside the web page (a chat app, a mobile app, another company's system) | unlikely | none | [said 2026-03-02] |",
}

FLIPS = {
    "cf-base": ({}, "base", None),
    "cf-goal-availability": ({
        "GOALS": "1. **The system is back in service within five minutes of a server fault, checked by a monthly drill** [said 2026-03-02]\n2. **No recorded count or adjustment is lost** [said 2026-03-02]\n3. **The rules for adjustments are easy to change** [said 2026-03-02]\n4. **Low running cost** [said 2026-03-02]",
        "DOWNTIME": "five minutes",
        "RUNS": "two servers in the office; one person looks after them",
    }, "ranked goals", "copies"),
    "cf-stage-live": ({
        "STAGE": "live for three years, with 20 users, their stock records, and an interface that the accounting system and the label printer call every day; all of it must keep working",
        "FREEDOM": "the system cannot be stopped for a rewrite; any change goes in while it stays in use",
        "KEPT": "the stock records, and the interface the accounting system and the label printer call",
        "EXTERNAL": "the accounting system and the label printer call this system's interface every day",
    }, "stage and design freedom", "getting there"),
    "cf-adversary-other-companies": ({
        "USERS": "| Our own warehouse and office staff | 20 | no | a web page | [said 2026-03-02] |\n| Staff of eight customer companies whose goods we store | 60 | no | the same web page, over the internet | [said 2026-03-02] |",
        "NOT_DOING": "access for suppliers",
        "VISIBLE": "our staff see everything; a customer company's staff see that company's goods only",
        "DEFENDS": "a customer company seeing or changing another company's stock; mistakes by staff",
        "NOT_DEFENDS": "our own staff forging records",
        "EXPOSED": "the web page, on the internet",
    }, "who it defends against", "organisations"),
    "cf-change-channels": ({
        "CHANNEL_CHANGE": "| Staff also report counts through the team chat app, and the supplier's ordering system sends delivery notices to this system | likely | within a year | [said 2026-03-02] |",
    }, "expected change", "channel edge"),
    "cf-team-four-teams": ({
        "TEAM": "four teams of about six developers; each owns one area (receiving, counting, reporting, billing) and needs its own release day, without waiting for the others",
        "RUNS": "the company's cloud account; a platform team runs deployment and monitoring for all teams",
    }, "team and where it runs", "structure"),
    # Added after the first scoring: the flip above names an area (billing) that section 3 leaves out, so the page contradicts itself.
    "cf-team-three-teams": ({
        "TEAM": "three teams of about six developers; each owns one area (receiving, counting, reporting) and needs its own release day, without waiting for the others",
        "RUNS": "the company's cloud account; a platform team runs deployment and monitoring for all teams",
    }, "team and where it runs (no area outside the scope)", "structure"),
}


def render(vals: dict[str, str]) -> str:
    out = BASE
    for key, val in {**DEFAULT, **vals}.items():
        out = out.replace("{" + key + "}", val)
    assert "{" not in out, out[out.index("{"):][:60]
    return out


def control_rename(page: str) -> str:
    pairs = [
        ("Tillerby", "Roomfold"), ("the stock figures in the office match what is on the shelves", "the room plan in the office matches how the rooms are used"),
        ("the warehouse manager", "the clinic manager"), ("Fewer stock differences", "Fewer room clashes"),
        ("lines that differ at the monthly count", "bookings that clash at the monthly review"),
        ("Our own warehouse and office staff", "Our own clinic and office staff"),
        ("**Receive goods**: a delivery arrives; staff enter its lines", "**Book rooms**: a request arrives; staff enter its lines"),
        ("**Monthly count**: staff count the shelves; the system lists the differences", "**Monthly review**: staff review the rooms; the system lists the clashes"),
        ("two people count the same shelf", "two people review the same room"), ("approved against an old count", "approved against an old review"),
        ("receiving, counting and the monthly report", "booking, review and the monthly report"),
        ("Stock records, counts and adjustments", "Room bookings, reviews and adjustments"),
        ("No recorded count or adjustment is lost", "No recorded review or adjustment is lost"),
        ("approving the wrong count", "approving the wrong review"),
        ("a supervisor-approved change of a stock figure after a count", "a supervisor-approved change of a booking after a review"),
    ]
    for a, b in pairs:
        assert a in page, a
        page = page.replace(a, b)
    return page


def control_noise(page: str) -> str:
    a = "- **Judged by:** the warehouse manager [said 2026-03-02]"
    assert a in page
    page = page.replace(a, a + "\n- **About the company:** founded in 2009; the office and the warehouse are in the same building, on two floors [said 2026-03-02]")
    b = "| Other companies use it | unlikely | none | [said 2026-03-02] |\n| More than 100 users | unlikely | none | [said 2026-03-02] |"
    assert b in page
    page = page.replace(b, "| More than 100 users | unlikely | none | [said 2026-03-02] |\n| Other companies use it | unlikely | none | [said 2026-03-02] |\n| The screens get the company's new colours | likely | this year | [said 2026-03-02] |")
    c = "- **Team, time, money:** three developers in one team [said 2026-03-02]"
    assert c in page
    return page.replace(c, c + "\n- **Working hours:** staff work from 07:30 to 17:00 on weekdays [said 2026-03-02]")


def main(root: pathlib.Path) -> None:
    pages = {name: (render(vals), flipped, moves) for name, (vals, flipped, moves) in FLIPS.items()}
    base = pages["cf-base"][0]
    pages["cf-control-rename"] = (control_rename(base), "nothing that decides (names and domain words)", None)
    pages["cf-control-noise"] = (control_noise(base), "nothing that decides (added facts, row order)", None)
    for name, (page, flipped, moves) in pages.items():
        d = root / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "inputs.md").write_text(page, encoding="utf-8")
        expect = {"structure": "one-deployable", "organisations": "none", "channel edge": "direct", "getting there": "build-new", "copies": "single"}
        if moves == "copies":
            expect["copies"] = "redundant"
        elif moves == "getting there":
            expect["getting there"] = "piece-by-piece"
        elif moves == "organisations":
            expect["organisations"] = "tenant-model"
        elif moves == "channel edge":
            expect["channel edge"] = "adapter"
        elif moves == "structure":
            expect["structure"] = "services"
        (d / "case.json").write_text(json.dumps({"group": "counterfactual", "base": "cf-base", "flipped": flipped, "moves": moves, "expect": expect}, indent=2) + "\n", encoding="utf-8")
    print(len(pages), "cases")


if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]))
