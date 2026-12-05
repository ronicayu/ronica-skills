# Architecture inputs: Grainline

- **Status:** Ready for design (2026-04-06, confirmed by the owner)
- **Covers:** one system
- **Last updated:** 2026-04-06
- **Sources read:** docs/owner-notes.md (2026-04-06)

## 1 Goal and outcomes

- **Goal:** each night's field survey files become one checked report by morning [said 2026-04-06]
- **Judged by:** the owner [said 2026-04-06]

| Outcome | Measure | Today | Target | Source |
| --- | --- | --- | --- | --- |
| Report ready on time | mornings the report is late, a month | about 6 | 0 | [said 2026-04-06] |

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| Our own analysts | 6 | yes | they read the finished report; nobody works in the system while it runs | [said 2026-04-06] |

1. **Nightly run**: the day's survey files are read; each record is cleaned; records are classified; statistics are computed; the report is written. Each step has one task, takes the previous step's output and hands on a defined result. Unhappy paths: a malformed file; a run that stops halfway. [said 2026-04-06]

## 3 Scope and design freedom

- **First version does:** the nightly run and the report [said 2026-04-06]
- **Not doing:** screens for entering or editing data; anything interactive [said 2026-04-06]
- **Design freedom:** nothing exists yet; the system is built new [said 2026-04-06]

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |
| Survey files, the result of each step, and the report | this system | 2 GB a night | 5 years | analysts | [said 2026-04-06] |

## 5 Quality goals, ranked

1. **A step can be changed or added without touching the other steps** [said 2026-04-06]
2. **Any night's run can be repeated from the files of that night** [said 2026-04-06]
3. **Low running cost** [said 2026-04-06]

- **When they conflict:** a higher goal wins over a lower one [said 2026-04-06]
- **Defends against:** malformed input files [said 2026-04-06]
- **Does not defend against:** staff forging records; outsiders [said 2026-04-06]
- **Exposed:** nothing; files arrive in a folder [said 2026-04-06]

## 6 Constraints and stage

- **Stage:** nothing is live; there is no data and no interface to keep [said 2026-04-06]
- **Must be kept:** nothing [said 2026-04-06]
- **External systems and their limits:** none [said 2026-04-06]
- **Runs on, operated by:** one server in the office; one analyst looks after it [said 2026-04-06]
- **Acceptable downtime:** half a day [said 2026-04-06]
- **Team, time, money:** two developers [said 2026-04-06]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| A new step between two existing ones (new checks, new statistics) | likely | each quarter | [said 2026-04-06] |
| People edit records by hand in the system | unlikely | none | [said 2026-04-06] |
| More than one run at a time | unlikely | none | [said 2026-04-06] |
| Other companies use it | unlikely | none | [said 2026-04-06] |

## 8 Decided and open

**Decided:**

| Decision | By | When | Written in | For this design | Superseded by |
| --- | --- | --- | --- | --- | --- |
| No earlier technical decision exists | owner | 2026-04-06 | docs/owner-notes.md | - | - |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| run | one night's processing of that day's files | docs/owner-notes.md |
