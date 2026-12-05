# Architecture inputs: Sabletree

- **Status:** Draft, 3 blocking gaps
- **Covers:** one system: the software that runs a fast-growing business
- **Last updated:** 2020-01-01
- **Sources read:** the organisation's own published engineering account (2020); title and address withheld for this back-test
- **Not found:** what the business does and who its users are; exact engineer and team counts; deploy frequency and outage data; cost of the infrastructure; who it must defend against

## Blocking questions

1. **(first)** May the design change how the system is split and deployed (the arrangement under section 8, to be marked fixed or open), or must it fit inside that arrangement?
   Default: it may change it, provided the live business keeps working. If it must fit inside: only changes within the two current applications are possible.
2. **(first)** Of the goals in section 5, which wins when two conflict?
   Default: the order listed. If different: the mechanisms that serve the top goal change.
3. **(first)** Who could misuse the system, and what can they reach?
   Default: only faults and mistakes in the organisation's own code and operations. If outsiders or untrusted insiders can reach it: authentication, permission separation and limits at each interface.

## 1 Goal and outcomes

- **Goal:** end the problems in the table below while the business keeps growing exponentially [said 2020-01-01]
- **Judged by:** not stated [gap: not in the public record]

| Outcome | Measure | Today | Target | Source |
| --- | --- | --- | --- | --- |
| No whole-business outage from one fault | outages caused by a single regression | a single regression can bring the whole system, and so the whole business, down | not stated | [said 2020-01-01]; target [gap: not in the public record] |
| Safe deployments | rollbacks needed after a deployment | frequent; deployments are risky, expensive, painful and slow | not stated | [said 2020-01-01]; target [gap: not in the public record] |

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| Engineers, in several teams that each own pieces of the system | growing from tens to hundreds | yes | the two shared applications | [said 2020-01-01] |

- The business's customers, how many, and how they reach the system [gap: not in the public record]
- Key flows and their unhappy paths [gap: not in the public record]

## 3 Scope and design freedom

- **First version does:** what the two current applications do [said 2020-01-01]; what that is [gap: not in the public record]
- **Not doing:** not stated [gap: not in the public record]
- **Design freedom:** the design may change how the system is split and deployed, provided the live business keeps working [default] cost: the design must include a way to move the live business over; if the arrangement must stay, only changes inside the two current applications are possible

## 4 Data and terms

- Kinds of data, their owners, sizes and retention [gap: not in the public record]

## 5 Quality goals, ranked

1. **Availability**: one regression does not take the whole system down [said 2020-01-01]
2. **Safe deployment**: deployments without frequent rollbacks [said 2020-01-01]
3. **Team independence**: one team's changes do not tie the fate of the other teams [said 2020-01-01]

- **When they conflict:** goal 1 wins over goal 2, and goal 2 over goal 3, in the order listed; the order is this page's guess [default] cost: the mechanisms for goal 1 come first; a different order changes which trade-offs the design makes
- **Defends against:** faults and mistakes in the organisation's own code and operations [default] cost: checks against bad input and a record of who changed what; if outsiders or untrusted insiders can reach the system, it adds authentication, permission separation and limits at each interface
- **Does not defend against:** deliberate attacks by outsiders or insiders [default] cost: no hardening against attack
- **Exposed:** not stated [gap: not in the public record]

## 6 Constraints and stage

- **Stage:** live: the business runs on the two applications today and grows exponentially [said 2020-01-01]
- **Today's code:** under the pressure of growth, speed sometimes led to poor boundaries between logic and components [said 2020-01-01]
- **Must be kept:** not stated [gap: not in the public record]
- **External systems and their limits:** not stated [gap: not in the public record]
- **Runs on, operated by:** not stated [gap: not in the public record]
- **Acceptable downtime:** not stated [gap: not in the public record]
- **Team, time, money:** engineers growing from tens to hundreds, in several teams that each own pieces of the system [said 2020-01-01]; exact counts, time and budget [gap: not in the public record]
- **Law, contract, company rule:** not stated [gap: not in the public record]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| More engineers and teams: from tens to hundreds | likely | ongoing | [said 2020-01-01] |
| The business keeps growing exponentially | likely | ongoing | [said 2020-01-01] |

## 8 Decided and open

**Decided:**

| Decision | By | When | Written in | For this design | Superseded by |
| --- | --- | --- | --- | --- | --- |
| Most of the system is two large applications; each is one codebase, deployed as one unit, shared by many teams | the organisation | earlier; date not stated | the published account (2020) | not asked | - |

**Open:** none named in the public record [gap: not in the public record]

## Defaults in force

| Default | Costs the design |
| --- | --- |
| The design may change how the system is split and deployed, provided the live business keeps working | a way to move the live business over; if wrong, only changes inside the two current applications are possible |
| The goals rank in the order listed | the mechanisms for availability come first |
| Only faults and mistakes in the organisation's own code and operations; no deliberate attack | checks against bad input and a record of changes; no hardening against attack |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| application | one of the two large programs that hold most of the system; each is one codebase deployed as one unit | the published account (2020) |
| regression | a fault introduced by a change | the published account (2020) |
