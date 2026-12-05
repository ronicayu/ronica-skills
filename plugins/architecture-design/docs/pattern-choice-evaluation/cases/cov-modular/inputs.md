# Architecture inputs: Fernhall

- **Status:** Ready for design (2026-04-06, confirmed by the owner)
- **Covers:** one system
- **Last updated:** 2026-04-06
- **Sources read:** docs/owner-notes.md (2026-04-06)

## 1 Goal and outcomes

- **Goal:** one product runs the whole training business instead of four spreadsheets [said 2026-04-06]
- **Judged by:** the owner [said 2026-04-06]

| Outcome | Measure | Today | Target | Source |
| --- | --- | --- | --- | --- |
| Less re-keying | items typed twice a week | about 200 | under 20 | [said 2026-04-06] |

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| Our own staff: course planners, booking desk, finance, certificate office | 25 | no | a web page | [said 2026-04-06] |

1. **Run a course**: planners publish a course; the booking desk takes bookings; finance invoices them; the certificate office issues certificates after attendance. Unhappy paths: a cancelled course with paid bookings; a certificate for a no-show. [said 2026-04-06]

## 3 Scope and design freedom

- **First version does:** four areas, each with its own rules and its own data: course catalogue, bookings, invoicing, certificates [said 2026-04-06]
- **Not doing:** access for trainees or customers; anything sold to other companies [said 2026-04-06]
- **Design freedom:** nothing exists yet; the system is built new [said 2026-04-06]

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |
| Courses | course catalogue | 300 a year | 10 years | all staff | [said 2026-04-06] |
| Bookings | bookings | 6,000 a year | 10 years | all staff | [said 2026-04-06] |
| Invoices and payments | invoicing | 6,000 a year | 10 years | finance only | [said 2026-04-06] |
| Certificates | certificates | 5,000 a year | 30 years | all staff | [said 2026-04-06] |

## 5 Quality goals, ranked

1. **A change in one area's rules does not break another area** [said 2026-04-06]
2. **Simple to run: one thing to deploy and one deployment pipeline** [said 2026-04-06]
3. **The split between the four areas can still be moved after the first year of use** [said 2026-04-06]

- **When they conflict:** a higher goal wins over a lower one [said 2026-04-06]
- **Defends against:** mistakes by our own staff [said 2026-04-06]
- **Does not defend against:** staff forging records; outsiders [said 2026-04-06]
- **Exposed:** the web page, on the office network only [said 2026-04-06]

## 6 Constraints and stage

- **Stage:** nothing is live; there is no data and no interface to keep [said 2026-04-06]
- **Must be kept:** nothing [said 2026-04-06]
- **External systems and their limits:** none [said 2026-04-06]
- **Runs on, operated by:** one server at a hosting company; one developer looks after it [said 2026-04-06]
- **Acceptable downtime:** half a day [said 2026-04-06]
- **Team, time, money:** one team of five developers who release together [said 2026-04-06]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| Where a rule belongs moves between areas, for example who owns cancellations | likely | during the first year | [said 2026-04-06] |
| Other companies use it | unlikely | none | [said 2026-04-06] |
| Another way in beside the web page | unlikely | none | [said 2026-04-06] |
| A second team with its own release days | unlikely | none | [said 2026-04-06] |

## 8 Decided and open

**Decided:**

| Decision | By | When | Written in | For this design | Superseded by |
| --- | --- | --- | --- | --- | --- |
| No earlier technical decision exists | owner | 2026-04-06 | docs/owner-notes.md | - | - |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| booking | one trainee on one course date | docs/owner-notes.md |
