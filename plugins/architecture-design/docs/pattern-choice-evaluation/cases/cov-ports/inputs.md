# Architecture inputs: Quillmark

- **Status:** Ready for design (2026-04-06, confirmed by the owner)
- **Covers:** one system
- **Last updated:** 2026-04-06
- **Sources read:** docs/owner-notes.md (2026-04-06)

## 1 Goal and outcomes

- **Goal:** a quotation is priced the same way whoever asks for it and wherever the prices come from [said 2026-04-06]
- **Judged by:** the owner [said 2026-04-06]

| Outcome | Measure | Today | Target | Source |
| --- | --- | --- | --- | --- |
| Fewer wrong quotations | corrected quotations a month | about 40 | under 5 | [said 2026-04-06] |

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| Our own sales staff | 12 | no | a web form | [said 2026-04-06] |
| Partner companies' ordering systems | 3 systems | yes | an interface for programs, from next year | [said 2026-04-06] |

1. **Quote**: a request comes in; current supplier prices are looked up; the pricing rules give the quotation; it is stored and sent back. Unhappy paths: the supplier price service does not answer; a price changed between request and acceptance. [said 2026-04-06]

## 3 Scope and design freedom

- **First version does:** pricing rules, quotations, and the web form for sales staff [said 2026-04-06]
- **Not doing:** orders and invoicing [said 2026-04-06]
- **Design freedom:** nothing exists yet; the system is built new [said 2026-04-06]

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |
| Quotations and the pricing rules | this system | 20,000 quotations a year | 7 years | sales staff | [said 2026-04-06] |

## 5 Quality goals, ranked

1. **The pricing rules are tested on their own, without the web form, the supplier price service or the database** [said 2026-04-06]
2. **A new way in, or a new price supplier, is added without touching the pricing rules** [said 2026-04-06]
3. **The supplier's own terms and codes do not appear in our rules** [said 2026-04-06]

- **When they conflict:** a higher goal wins over a lower one [said 2026-04-06]
- **Defends against:** mistakes by our own staff; a partner system sending a malformed request [said 2026-04-06]
- **Does not defend against:** staff forging records; outsiders [said 2026-04-06]
- **Exposed:** the web form; from next year an interface for partner systems [said 2026-04-06]

## 6 Constraints and stage

- **Stage:** nothing is live; there is no data and no interface to keep [said 2026-04-06]
- **Must be kept:** nothing [said 2026-04-06]
- **External systems and their limits:** a supplier price service, replaced by another supplier's service once already; it answers within 2 seconds or not at all [said 2026-04-06]
- **Runs on, operated by:** one server at a hosting company; one developer looks after it [said 2026-04-06]
- **Acceptable downtime:** half a day [said 2026-04-06]
- **Team, time, money:** one team of four developers [said 2026-04-06]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| Requests also arrive from partner ordering systems and from an email inbox | likely | within a year | [said 2026-04-06] |
| The supplier price service is replaced by another supplier's | likely | within two years | [said 2026-04-06] |
| The database product is replaced | possible | none | [said 2026-04-06] |
| Other companies use it | unlikely | none | [said 2026-04-06] |

## 8 Decided and open

**Decided:**

| Decision | By | When | Written in | For this design | Superseded by |
| --- | --- | --- | --- | --- | --- |
| No earlier technical decision exists | owner | 2026-04-06 | docs/owner-notes.md | - | - |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| quotation | a priced offer for one request, valid for 30 days | docs/owner-notes.md |
