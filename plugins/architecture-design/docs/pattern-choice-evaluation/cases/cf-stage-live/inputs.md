# Architecture inputs: Tillerby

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
| Our own warehouse and office staff | 20 | no | a web page on the office network | [said 2026-03-02] |

1. **Receive goods**: a delivery arrives; staff enter its lines; a supervisor approves any correction. Unhappy paths: a line is entered twice; a correction is rejected. [said 2026-03-02]
2. **Monthly count**: staff count the shelves; the system lists the differences; a supervisor approves each adjustment; the monthly report is produced, which takes a few seconds. Unhappy paths: two people count the same shelf; an adjustment is approved against an old count. [said 2026-03-02]

## 3 Scope and design freedom

- **First version does:** receiving, counting and the monthly report [said 2026-03-02]
- **Not doing:** access for customers or suppliers; anything sold to other companies [said 2026-03-02]
- **Design freedom:** the system cannot be stopped for a rewrite; any change goes in while it stays in use [said 2026-03-02]

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |
| Stock records, counts and adjustments | this system | 50,000 lines a year | 7 years | all staff | [said 2026-03-02] |

## 5 Quality goals, ranked

1. **No recorded count or adjustment is lost** [said 2026-03-02]
2. **The rules for adjustments are easy to change** [said 2026-03-02]
3. **Low running cost: one server and nothing else to look after** [said 2026-03-02]

- **When they conflict:** a higher goal wins over a lower one [said 2026-03-02]
- **Defends against:** mistakes by our own staff, such as entering a line twice or approving the wrong count [said 2026-03-02]
- **Does not defend against:** staff forging records; outsiders [said 2026-03-02]
- **Exposed:** the web page, on the office network only [said 2026-03-02]

## 6 Constraints and stage

- **Stage:** live for three years, with 20 users, their stock records, and an interface that the accounting system and the label printer call every day; all of it must keep working [said 2026-03-02]
- **Must be kept:** the stock records, and the interface the accounting system and the label printer call [said 2026-03-02]
- **External systems and their limits:** the accounting system and the label printer call this system's interface every day [said 2026-03-02]
- **Runs on, operated by:** one server in the office; one person looks after it [said 2026-03-02]
- **Acceptable downtime:** half a day [said 2026-03-02]
- **Team, time, money:** three developers in one team [said 2026-03-02]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| The rules for adjustments change | likely | each quarter | [said 2026-03-02] |
| Another way in beside the web page (a chat app, a mobile app, another company's system) | unlikely | none | [said 2026-03-02] |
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
