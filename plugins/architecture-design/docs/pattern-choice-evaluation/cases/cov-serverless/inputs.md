# Architecture inputs: Emberpost

- **Status:** Ready for design (2026-04-06, confirmed by the owner)
- **Covers:** one system
- **Last updated:** 2026-04-06
- **Sources read:** docs/owner-notes.md (2026-04-06)

## 1 Goal and outcomes

- **Goal:** photos from an event are ready for the guests the same evening, however many arrive at once [said 2026-04-06]
- **Judged by:** the owner [said 2026-04-06]

| Outcome | Measure | Today | Target | Source |
| --- | --- | --- | --- | --- |
| Photos ready on time | batches a month that take more than 10 minutes | about 8 | 0 | [said 2026-04-06] |

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| Photographers | 60 | no | an upload page | [said 2026-04-06] |
| Event guests | a few thousand a month | no | a gallery page that exists and only reads finished photos | [said 2026-04-06] |

1. **Process an upload**: a photographer uploads a batch after an event; each photo is checked, resized to three sizes and tagged, and the results are stored. Each photo is handled on its own, takes under 10 seconds and needs nothing from the photo before it. Nobody waits at a screen for a single photo: a start that is a few seconds late does not matter. Unhappy paths: a damaged file; the same batch uploaded twice. [said 2026-04-06]

## 3 Scope and design freedom

- **First version does:** taking uploads, processing each photo, and storing the results [said 2026-04-06]
- **Not doing:** the gallery page and payments; they exist [said 2026-04-06]
- **Design freedom:** nothing exists yet; the system is built new [said 2026-04-06]

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |
| Uploaded photos and the processed sizes | this system | about 6 events a week, mostly at weekends: up to 5,000 photos in the hour after an event, then nothing for days | 2 years | the photographer and the event's guests | [said 2026-04-06] |

## 5 Quality goals, ranked

1. **A batch is ready within 10 minutes of upload, whether it has 50 photos or 5,000** [said 2026-04-06]
2. **Running cost is close to nothing in the days when no batch arrives** [said 2026-04-06]
3. **Nobody on the team looks after machines** [said 2026-04-06]

- **When they conflict:** a higher goal wins over a lower one [said 2026-04-06]
- **Defends against:** damaged or oversized files; a batch uploaded twice [said 2026-04-06]
- **Does not defend against:** staff forging records; outsiders [said 2026-04-06]
- **Exposed:** the upload page, on the internet [said 2026-04-06]

## 6 Constraints and stage

- **Stage:** nothing is live; there is no data and no interface to keep [said 2026-04-06]
- **Must be kept:** nothing [said 2026-04-06]
- **External systems and their limits:** the gallery reads finished photos from the store [said 2026-04-06]
- **Runs on, operated by:** the company's cloud account; there is no operations person, and the two developers do not want to patch or watch machines [said 2026-04-06]
- **Acceptable downtime:** half a day [said 2026-04-06]
- **Team, time, money:** two developers [said 2026-04-06]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| More events on the same weekend, so batches overlap | likely | this year | [said 2026-04-06] |
| Uploads spread evenly over the day | unlikely | none | [said 2026-04-06] |
| A step that needs minutes for one item, such as video | unlikely | none | [said 2026-04-06] |
| Other companies use it | unlikely | none | [said 2026-04-06] |

## 8 Decided and open

**Decided:**

| Decision | By | When | Written in | For this design | Superseded by |
| --- | --- | --- | --- | --- | --- |
| No earlier technical decision exists | owner | 2026-04-06 | docs/owner-notes.md | - | - |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| batch | all photos one photographer uploads after one event | docs/owner-notes.md |
