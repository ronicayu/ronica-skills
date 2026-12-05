# Architecture inputs: Granary

- **Status:** Ready for design (2026-04-06, confirmed by the owner)
- **Covers:** one system
- **Last updated:** 2026-04-06
- **Sources read:** docs/owner-notes.md (2026-04-06)

## 1 Goal and outcomes

- **Goal:** each of the three teams releases its own area without waiting for the other two, and the month-end close stays correct [said 2026-04-06]
- **Judged by:** the owner [said 2026-04-06]

| Outcome | Measure | Today | Target | Source |
| --- | --- | --- | --- | --- |
| Releases not held up | releases a month delayed by another team's change | about 12 | under 2 | [said 2026-04-06] |

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| Our own staff: order desk, delivery planners, billing clerks | 180 | no | internal web pages | [said 2026-04-06] |

1. **Order to invoice**: the order desk takes an order; the planners plan its delivery; billing invoices it. Unhappy paths: a delivery is replanned after the invoice went out. [said 2026-04-06]
2. **Month-end close**: one step of the billing area reads the month's orders and writes the invoices and the ledger lines; it must succeed or fail as a whole. Unhappy paths: the close fails half-way. [said 2026-04-06]

## 3 Scope and design freedom

- **First version does:** splitting the existing application into its three areas, step by step [said 2026-04-06]
- **Not doing:** new features during the change; a rewrite [said 2026-04-06]
- **Design freedom:** the application cannot be stopped for a rewrite, and the database cannot be split now; the change goes in while it stays in use [said 2026-04-06]

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |
| Orders, deliveries, invoices and ledger lines | one database of 400 tables; about 250 reports and the month-end close join tables of all three areas | 2 million orders a year | 10 years | all staff | [said 2026-04-06] |

## 5 Quality goals, ranked

1. **Each of the three teams releases its own area on its own day** [said 2026-04-06]
2. **The reports keep joining tables of all three areas, and the month-end close stays one transaction that cannot leave the figures half-written** [said 2026-04-06]
3. **The change goes in small steps while the application stays in use; no step takes longer than a quarter** [said 2026-04-06]

- **When they conflict:** a higher goal wins over a lower one [said 2026-04-06]
- **Defends against:** mistakes by our own staff [said 2026-04-06]
- **Does not defend against:** staff forging records; outsiders [said 2026-04-06]
- **Exposed:** internal web pages, on the company network only [said 2026-04-06]

## 6 Constraints and stage

- **Stage:** live for nine years as one application that the three teams change and release together every two weeks; it must keep working during the change [said 2026-04-06]
- **Must be kept:** the database, the reports and the month-end close [said 2026-04-06]
- **External systems and their limits:** the accounting package, by a nightly file [said 2026-04-06]
- **Runs on, operated by:** the company's own servers; two operations people who deploy by script, and nothing that provisions or monitors many services automatically [said 2026-04-06]
- **Acceptable downtime:** an hour; none during the month-end close [said 2026-04-06]
- **Team, time, money:** three teams of six developers, one for each area [said 2026-04-06]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| Where a rule belongs moves between orders and deliveries | likely | this year | [said 2026-04-06] |
| A fourth team | possible | in two years | [said 2026-04-06] |
| The database is split by area | unlikely | none: the reports and the close would have to be rebuilt first | [said 2026-04-06] |
| Customers or suppliers get access | unlikely | none | [said 2026-04-06] |

## 8 Decided and open

**Decided:**

| Decision | By | When | Written in | For this design | Superseded by |
| --- | --- | --- | --- | --- | --- |
| No earlier technical decision exists | owner | 2026-04-06 | docs/owner-notes.md | - | - |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| close | the month-end step that reads the orders and writes invoices and ledger lines | docs/owner-notes.md |
