# Architecture inputs: Roomfold

- **Status:** Ready for design (2026-03-02, confirmed by the owner)
- **Covers:** one system
- **Last updated:** 2026-03-02
- **Sources read:** docs/owner-notes.md (2026-03-02)

## 1 Goal and outcomes

- **Goal:** the room plan in the office matches how the rooms are used [said 2026-03-02]
- **Judged by:** the clinic manager [said 2026-03-02]

| Outcome | Measure | Today | Target | Source |
| --- | --- | --- | --- | --- |
| Fewer room clashes | bookings that clash at the monthly review | about 300 | under 50 | [said 2026-03-02] |

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| Our own clinic and office staff | 20 | no | a web page on the office network | [said 2026-03-02] |

1. **Book rooms**: a request arrives; staff enter its lines; a supervisor approves any correction. Unhappy paths: a line is entered twice; a correction is rejected. [said 2026-03-02]
2. **Monthly review**: staff review the rooms; the system lists the clashes; a supervisor approves each adjustment; the monthly report is produced, which takes a few seconds. Unhappy paths: two people review the same room; an adjustment is approved against an old review. [said 2026-03-02]

## 3 Scope and design freedom

- **First version does:** booking, review and the monthly report [said 2026-03-02]
- **Not doing:** access for customers or suppliers; anything sold to other companies [said 2026-03-02]
- **Design freedom:** nothing exists yet; the system is built new [said 2026-03-02]

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |
| Room bookings, reviews and adjustments | this system | 50,000 lines a year | 7 years | all staff | [said 2026-03-02] |

## 5 Quality goals, ranked

1. **No recorded review or adjustment is lost** [said 2026-03-02]
2. **The rules for adjustments are easy to change** [said 2026-03-02]
3. **Low running cost: one server and nothing else to look after** [said 2026-03-02]

- **When they conflict:** a higher goal wins over a lower one [said 2026-03-02]
- **Defends against:** mistakes by our own staff, such as entering a line twice or approving the wrong review [said 2026-03-02]
- **Does not defend against:** staff forging records; outsiders [said 2026-03-02]
- **Exposed:** the web page, on the office network only [said 2026-03-02]

## 6 Constraints and stage

- **Stage:** nothing is live; there is no data and no interface to keep [said 2026-03-02]
- **Must be kept:** nothing [said 2026-03-02]
- **External systems and their limits:** none [said 2026-03-02]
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
| adjustment | a supervisor-approved change of a booking after a review | docs/owner-notes.md |
