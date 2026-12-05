# Architecture inputs: Parcelgrid

- **Status:** Ready for design (2026-04-02, confirmed by the head of engineering)
- **Covers:** the Parcelgrid shipping platform
- **Last updated:** 2026-04-02
- **Sources read:** docs/engineering-review-2026-03.md

## 1 Goal and outcomes

- **Goal:** each product team ships its own changes without waiting for the others [said 2026-03-28]
- **Judged by:** the head of engineering [said 2026-03-28]

| Outcome | Measure | Today | Target | Source |
| --- | --- | --- | --- | --- |
| Faster delivery | time from merge to production | 7 days (one release a week) | under 1 day | [said 2026-03-28] |
| Checkout stays up | availability of checkout | 99.7 percent last year | 99.95 percent | [said 2026-03-28] |

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| Shippers | 2 million accounts | no | web and mobile apps over the public internet | [found docs/engineering-review-2026-03.md, 2026-03-20] |
| Partner organisations | 40 | yes | a public API with keys | [found docs/engineering-review-2026-03.md, 2026-03-20] |

1. **Checkout**: quote, pay, book a carrier. Unhappy paths: payment fails after booking; the carrier is down. [found docs/engineering-review-2026-03.md, 2026-03-20]
2. **Tracking and reports**: read-heavy; a slow report query took checkout down twice last year. [found docs/engineering-review-2026-03.md, 2026-03-20]

## 3 Scope and design freedom

- **First version does:** a structure in which teams release independently [said 2026-03-28]
- **Design freedom:** the structure may change, but the platform must stay up while it does: no big-bang cutover [said 2026-03-28]

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |
| Orders and payments | checkout team | 300,000 orders a day | 7 years | the shipper; the partner that created it | [found docs/engineering-review-2026-03.md, 2026-03-20] |
| Tracking events | tracking team | 5 million a day | 2 years | the shipper; the partner | [found docs/engineering-review-2026-03.md, 2026-03-20] |

## 5 Quality goals, ranked

1. **Each team releases on its own, every day** [said 2026-03-28]
2. **Checkout is available 99.95 percent of the time, whatever the other areas do** [said 2026-03-28]
3. **Running cost stays within today's budget plus 20 percent** [said 2026-03-28]

- **When they conflict:** goal 1 wins over goal 3; goal 2 wins over goal 3 [said 2026-03-28]
- **Defends against:** anyone on the internet; one partner organisation reading another's data [said 2026-03-28]
- **Does not defend against:** staff with production access [said 2026-03-28]
- **Exposed:** the public web and mobile API; the partner API [said 2026-03-28]

## 6 Constraints and stage

- **Stage:** live, with 2 million accounts and the partner API in use; both must keep working [said 2026-03-28]
- **Must be kept:** the partner API's contract [said 2026-03-28]
- **Runs on, operated by:** a cloud provider; a platform team of five runs automated deployment, tracing and on-call rotation today [found docs/engineering-review-2026-03.md, 2026-03-20]
- **Team, time, money:** six product teams of about eight engineers each; today one deployable with modules whose boundaries have been stable for two years [found docs/engineering-review-2026-03.md, 2026-03-20]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| White-label organisations run their own branded shops on the platform | likely | within a year | [said 2026-03-28] |
| A second cloud region | possible | two years | [said 2026-03-28] |

## 8 Decided and open

**Decided:**

| Decision | By | When | Written in | For this design | Superseded by |
| --- | --- | --- | --- | --- | --- |
| One release train a week | previous head of engineering | 2023 | docs/engineering-review-2026-03.md | open | - |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| partner | an organisation that books shipments through the API | docs/engineering-review-2026-03.md |
