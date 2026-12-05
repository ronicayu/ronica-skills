# Architecture inputs: Tidewatch

- **Status:** Ready for design (2026-04-06, confirmed by the owner)
- **Covers:** one system
- **Last updated:** 2026-04-06
- **Sources read:** docs/owner-notes.md (2026-04-06)

## 1 Goal and outcomes

- **Goal:** every part that needs to know a shipment's status hears of each change, without the tracking part having to know who they are [said 2026-04-06]
- **Judged by:** the owner [said 2026-04-06]

| Outcome | Measure | Today | Target | Source |
| --- | --- | --- | --- | --- |
| Fewer missed status changes | status changes a month that a part did not hear of | about 500 | 0 | [said 2026-04-06] |

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| Our own operations staff | 40 | no | a web page | [said 2026-04-06] |
| Five internal parts that react to a status change: billing, customer notices, the customer portal, analytics, the partner feed | 5 | yes | they receive status changes | [said 2026-04-06] |

1. **Status change**: a carrier reports that a shipment moved; the tracking part records it; billing, customer notices, the portal, analytics and the partner feed each react in their own way and in their own time. Unhappy paths: the partner feed is offline for some hours and must catch up; a change is reported twice. [said 2026-04-06]

## 3 Scope and design freedom

- **First version does:** recording status changes and getting them to every part that reacts [said 2026-04-06]
- **Not doing:** the reacting parts themselves; they exist [said 2026-04-06]
- **Design freedom:** nothing exists yet; the system is built new [said 2026-04-06]

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |
| Shipments and their status changes | the tracking part | 400,000 changes a day | 3 years | all internal parts | [said 2026-04-06] |

## 5 Quality goals, ranked

1. **A new part that reacts to status changes is added without changing the tracking part** [said 2026-04-06]
2. **A part that is slow or offline for some hours misses nothing and holds up nobody** [said 2026-04-06]
3. **A status change reaches every part within a minute in normal operation** [said 2026-04-06]

- **When they conflict:** a higher goal wins over a lower one [said 2026-04-06]
- **Defends against:** mistakes by our own staff; a carrier reporting the same change twice [said 2026-04-06]
- **Does not defend against:** staff forging records; outsiders [said 2026-04-06]
- **Exposed:** the web page for staff; carriers' reports come in over an existing connection [said 2026-04-06]

## 6 Constraints and stage

- **Stage:** nothing is live; there is no data and no interface to keep [said 2026-04-06]
- **Must be kept:** nothing [said 2026-04-06]
- **External systems and their limits:** carriers report status changes; a report may arrive twice [said 2026-04-06]
- **Runs on, operated by:** the company's cloud account; two operations engineers look after it [said 2026-04-06]
- **Acceptable downtime:** an hour [said 2026-04-06]
- **Team, time, money:** one team of six developers for the tracking part; the reacting parts belong to three other teams [said 2026-04-06]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| More parts react to status changes (returns, fraud checks) | likely | two a year | [said 2026-04-06] |
| A part needs an answer back from tracking before it can continue | unlikely | none | [said 2026-04-06] |
| Other companies use it | unlikely | none | [said 2026-04-06] |

## 8 Decided and open

**Decided:**

| Decision | By | When | Written in | For this design | Superseded by |
| --- | --- | --- | --- | --- | --- |
| No earlier technical decision exists | owner | 2026-04-06 | docs/owner-notes.md | - | - |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| status change | one reported movement of one shipment | docs/owner-notes.md |
