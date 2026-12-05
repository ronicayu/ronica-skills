# Architecture inputs: Harborline

- **Status:** Ready for design (2026-04-06, confirmed by the owner)
- **Covers:** one system
- **Last updated:** 2026-04-06
- **Sources read:** docs/owner-notes.md (2026-04-06)

## 1 Goal and outcomes

- **Goal:** each product team ships its own area without waiting for the others, and a fault in one area stays there [said 2026-04-06]
- **Judged by:** the owner [said 2026-04-06]

| Outcome | Measure | Today | Target | Source |
| --- | --- | --- | --- | --- |
| Releases not held up | releases a month blocked by another team's change | about 30 | 0 | [said 2026-04-06] |

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| Shoppers | 3 million accounts | no | web and mobile apps | [said 2026-04-06] |
| Our own staff | 400 | no | internal web pages | [said 2026-04-06] |

1. **Shop**: search, basket, checkout, payment, delivery tracking, recommendations. Unhappy paths: recommendations are down while people check out; search load is 50 times the load of the other areas on sale days. [said 2026-04-06]

## 3 Scope and design freedom

- **First version does:** the existing shop, area by area [said 2026-04-06]
- **Not doing:** new shop features during the change [said 2026-04-06]
- **Design freedom:** the application cannot be stopped for a rewrite; the change goes in while it stays in use [said 2026-04-06]

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |
| Catalogue, baskets, orders, payments, deliveries, recommendations | one owning team each | 2 million orders a year | 7 years | the owning team | [said 2026-04-06] |

## 5 Quality goals, ranked

1. **Each of the twelve teams deploys its own area on its own, several times a day** [said 2026-04-06]
2. **Checkout keeps working when another area fails or is overloaded** [said 2026-04-06]
3. **Running cost stays within budget plus 20 percent** [said 2026-04-06]

- **When they conflict:** a higher goal wins over a lower one [said 2026-04-06]
- **Defends against:** outside attackers; one area's overload reaching another [said 2026-04-06]
- **Does not defend against:** staff with production access acting in bad faith [said 2026-04-06]
- **Exposed:** the web and mobile apps, on the internet [said 2026-04-06]

## 6 Constraints and stage

- **Stage:** live for five years as one large application that all twelve teams change and release together once a week; it must keep working during the change [said 2026-04-06]
- **Must be kept:** the shop's behaviour for shoppers, and the payment and delivery connections [said 2026-04-06]
- **External systems and their limits:** payment provider; delivery companies [said 2026-04-06]
- **Runs on, operated by:** the company's cloud account; a platform team already provisions, deploys and monitors services automatically for every team, and a request can be traced across them [said 2026-04-06]
- **Acceptable downtime:** minutes for checkout; an hour for the other areas [said 2026-04-06]
- **Team, time, money:** twelve product teams of six to eight developers, each owning one area, and one platform team [said 2026-04-06]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| More teams and more areas | likely | each year | [said 2026-04-06] |
| Search load keeps growing faster than the rest | likely | each year | [said 2026-04-06] |
| Fewer teams | unlikely | none | [said 2026-04-06] |

## 8 Decided and open

**Decided:**

| Decision | By | When | Written in | For this design | Superseded by |
| --- | --- | --- | --- | --- | --- |
| No earlier technical decision exists | owner | 2026-04-06 | docs/owner-notes.md | - | - |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| area | a part of the shop that one team owns | docs/owner-notes.md |
