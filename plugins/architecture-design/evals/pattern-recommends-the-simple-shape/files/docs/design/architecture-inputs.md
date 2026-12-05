# Architecture inputs: Tallyrow

- **Status:** Ready for design (2026-02-12, confirmed by the owner)
- **Covers:** the whole product: jobdesk and specgen
- **Last updated:** 2026-02-12
- **Sources read:** docs/owner-notes.md (2026-02-10)

## 1 Goal and outcomes

- **Goal:** fewer days from a customer's request to handover [said 2026-02-10]
- **Judged by:** the owner [said 2026-02-10]

| Outcome | Measure | Today | Target | Source |
| --- | --- | --- | --- | --- |
| Shorter lead time | days from request to handover | not measured | set after the baseline | [said 2026-02-10] |

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| Our own staff: sales, project lead, surveyor, purchasing, workshop, quality, finance | 14 | no | the team chat app only | [said 2026-02-10] |

1. **First specification**: a request file arrives in the job's chat group; a draft survey sheet is prepared; the surveyor confirms it; the specification and the parts list are generated, which takes a few minutes; purchasing receives the parts list. Unhappy paths: the surveyor sends back a corrected sheet; a confirmation arrives for a draft that was replaced. [said 2026-02-10]
2. **Change**: someone states a change in the chat; a new draft version is generated and compared with the current one; the surveyor confirms it; the project lead approves or rejects. Unhappy paths: rejection; two changes on the same version; a change after parts were ordered. [said 2026-02-10]

## 3 Scope and design freedom

- **First version does:** request and change through to specification and parts list [said 2026-02-10]
- **Not doing:** access for customers or suppliers; anything sold to other companies [said 2026-02-10]
- **Design freedom:** the design may replace the current structure of both parts [said 2026-02-10]

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |
| Specifications, parts lists and their versions | specgen | 30 jobs a year, a few versions each | 10 years | all staff on the job | [said 2026-02-10] |
| Jobs, people and roles, purchasing, approvals | jobdesk | 30 jobs a year | 10 years | staff; amounts only to finance and the project lead | [said 2026-02-10] |

**Terms with more than one meaning:** version; see Appendix A.

## 5 Quality goals, ranked

1. **Staff never enter the same thing twice** [said 2026-02-10]
2. **No change is lost, and everyone sees the same version** [said 2026-02-10]
3. **A changed specification is regenerated within ten minutes** [said 2026-02-10]
4. **The nine steps are easy to change** [said 2026-02-10]

- **When they conflict:** goal 2 wins over goal 3; goal 1 wins over goal 4 [said 2026-02-10]
- **Defends against:** mistakes by our own staff, such as confirming an old version or clicking twice [said 2026-02-10]
- **Does not defend against:** staff forging records; outsiders [said 2026-02-10]
- **Exposed:** the chat channel only. The API between the parts is not open to users [said 2026-02-10]

## 6 Constraints and stage

- **Stage:** nothing is live; there is no data and no interface to keep [said 2026-02-10]
- **Must be kept:** PostgreSQL [said 2026-02-10]
- **External systems and their limits:** the team chat platform: a button click must be acknowledged within 3 seconds or it is sent again; the bot connects outwards and has no public address; a file sent to a group may be at most 30 MB [found jobdesk/SPEC.md, undated]
- **Runs on, operated by:** one server in the office; the owner looks after it [said 2026-02-10]
- **Acceptable downtime:** half a day [said 2026-02-10]
- **Team, time, money:** two developers [said 2026-02-10]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| Another chat channel beside the current one | possible | within a year | [said 2026-02-10] |
| Other companies use it | unlikely | none | [said 2026-02-10] |
| Customers or suppliers enter the system | possible | not before 2027 | [said 2026-02-10] |
| The nine steps change | likely | during the trial | [said 2026-02-10] |

## 8 Decided and open

**Decided:**

| Decision | By | When | Written in | For this design | Superseded by |
| --- | --- | --- | --- | --- | --- |
| D8: PostgreSQL | owner | 2025-11-15 | docs/api-design.md | fixed | - |
| D1: several companies share one deployment | owner | 2025-11-15 | docs/api-design.md | open | - |
| D3: username and password login | owner | 2025-11-15 | docs/api-design.md | open | - |
| D10: specgen is independent of jobdesk | owner | 2025-11-15 | docs/api-design.md | open | - |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| version | a numbered state of a job's specification and parts list | docs/owner-notes.md |
| version | a revision letter on a released drawing | jobdesk/SPEC.md |
