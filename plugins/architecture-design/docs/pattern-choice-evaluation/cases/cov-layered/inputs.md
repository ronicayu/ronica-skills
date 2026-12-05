# Architecture inputs: Deskpin

- **Status:** Ready for design (2026-04-06, confirmed by the owner)
- **Covers:** one system
- **Last updated:** 2026-04-06
- **Sources read:** docs/owner-notes.md (2026-04-06)

## 1 Goal and outcomes

- **Goal:** staff find and book a free desk without asking around [said 2026-04-06]
- **Judged by:** the owner [said 2026-04-06]

| Outcome | Measure | Today | Target | Source |
| --- | --- | --- | --- | --- |
| Fewer double-booked desks | double bookings a week | about 10 | 0 | [said 2026-04-06] |

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| Our own office staff | 15 | no | a web page on the office network | [said 2026-04-06] |

1. **Book a desk**: a person picks a day and a free desk; the booking is saved. Unhappy paths: the desk was taken a second earlier. [said 2026-04-06]

## 3 Scope and design freedom

- **First version does:** booking a desk for a day, and a list of who sits where [said 2026-04-06]
- **Not doing:** meeting rooms, parking, visitors; anything for other companies [said 2026-04-06]
- **Design freedom:** nothing exists yet; the system is built new [said 2026-04-06]

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |
| Desks and bookings | this system | 15 bookings a day | 1 year | all staff | [said 2026-04-06] |

## 5 Quality goals, ranked

1. **The screens and rules can be reworked every week while we find out what staff want** [said 2026-04-06]
2. **Low running cost: one small server** [said 2026-04-06]
3. **No booking is lost** [said 2026-04-06]

- **When they conflict:** a higher goal wins over a lower one [said 2026-04-06]
- **Defends against:** mistakes by our own staff, such as booking the wrong day [said 2026-04-06]
- **Does not defend against:** staff forging records; outsiders [said 2026-04-06]
- **Exposed:** the web page, on the office network only [said 2026-04-06]

## 6 Constraints and stage

- **Stage:** nothing is live; there is no data and no interface to keep [said 2026-04-06]
- **Must be kept:** nothing [said 2026-04-06]
- **External systems and their limits:** none [said 2026-04-06]
- **Runs on, operated by:** one small server in the office; the developer looks after it [said 2026-04-06]
- **Acceptable downtime:** half a day [said 2026-04-06]
- **Team, time, money:** one developer, part time [said 2026-04-06]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| What a booking needs (half days, favourites, reminders) keeps changing as staff try it | likely | every week this year | [said 2026-04-06] |
| A second kind of thing to manage (rooms, parking) | unlikely | none | [said 2026-04-06] |
| Another way in beside the web page | unlikely | none | [said 2026-04-06] |
| Other companies use it | unlikely | none | [said 2026-04-06] |

## 8 Decided and open

**Decided:**

| Decision | By | When | Written in | For this design | Superseded by |
| --- | --- | --- | --- | --- | --- |
| No earlier technical decision exists | owner | 2026-04-06 | docs/owner-notes.md | - | - |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| booking | one person, one desk, one day | docs/owner-notes.md |
