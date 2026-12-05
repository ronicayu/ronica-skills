# Architecture inputs: Tallyrow

- **Status:** Draft, 4 blocking gaps
- **Covers:** the whole product: jobdesk and specgen
- **Last updated:** 2026-01-20
- **Sources read:** docs/api-design.md

## Blocking questions

1. **(first)** Who could misuse the system, and what can they reach?
   Default: staff of several contractor companies, each with a login. If only our own staff use it: tenant isolation and per-person login are not needed.
2. **(first)** Is anything live, and may the design replace the current structure?
   Default: not live, structure may not be replaced. If it may: the two parts can be merged.
3. **(first)** Which quality goal wins a conflict?
   Default: the API design's ranking. If different: the heaviest mechanisms change.
4. What is expected to change?
   Default: more companies join. If not: no tenant model is needed.

## 1 Goal and outcomes

- **Goal:** not stated for the whole product [gap: the owner]
- **Judged by:** the owner [default] one person signs off the result

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| Staff of contractor companies | unknown | unknown | a login to the specgen API | [found docs/api-design.md, 2025-11-15] |

## 3 Scope and design freedom

- **First version does:** survey sheet to specification and parts list [found docs/api-design.md, 2025-11-15]
- **Design freedom:** must fit inside the current two parts [default] the design keeps two systems and an interface between them

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |
| Confirmations | specgen, per project | unknown | unknown | the project's company | [found docs/api-design.md, 2025-11-15] |

## 5 Quality goals, ranked

1. **Human confirmations cannot be forged** [found docs/api-design.md, 2025-11-15]
2. **Customer data stays separated between companies** [found docs/api-design.md, 2025-11-15]
3. **Rule sets can be swapped** [found docs/api-design.md, 2025-11-15]

- **When they conflict:** goal 1 wins [default] the hash chain and logged-in confirmations come first
- **Defends against:** staff of one company reading or changing another company's data; forged confirmations [default] adds tenant isolation, per-person login and a hash chain
- **Does not defend against:** attackers from the internet [default] no public hardening
- **Exposed:** the specgen API, to every logged-in user [default] every endpoint needs a permission check

## 6 Constraints and stage

- **Stage:** nothing is deployed [found docs/api-design.md, 2025-11-15]
- **Runs on, operated by:** unknown [gap: the owner]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| Other companies use it | likely | unknown | [found docs/api-design.md, 2025-11-15] |

## 8 Decided and open

**Decided:**

| Decision | By | When | Written in | For this design | Superseded by |
| --- | --- | --- | --- | --- | --- |
| D1: several companies share one deployment; isolation between companies | owner | 2025-11-15 | docs/api-design.md | not asked | - |
| D3: username and password login | owner | 2025-11-15 | docs/api-design.md | not asked | - |
| D8: PostgreSQL | owner | 2025-11-15 | docs/api-design.md | not asked | - |

## Defaults in force

| Default | Costs the design |
| --- | --- |
| Several companies use it, each person with a login | tenant isolation, per-person login, a permission check on every endpoint |
| The current two parts stay | two systems and an interface between them |
| Goal 1 wins a conflict | a hash chain and logged-in confirmations |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| company | a contractor company that uses the deployment | docs/api-design.md |
