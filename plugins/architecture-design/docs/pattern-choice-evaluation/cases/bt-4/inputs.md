# Architecture inputs: Thistlegate

- **Status:** Draft, 3 blocking gaps
- **Covers:** one system: the whole online business, from the web front end to the databases behind it
- **Last updated:** 2006-01-01
- **Sources read:** the organisation's own published account (an interview, 2006); title and address withheld for this back-test
- **Not found:** number of engineers and teams; outage data; what tooling exists; who the users are and how many; who it must defend against

## Blocking questions

1. **(first)** May the design change how the system is split, deployed and how its data is held (the arrangement under section 8, each line to be marked fixed or open), or must it fit inside that arrangement?
   Default: it may change them, provided the live business keeps working. If it must fit inside: only changes within the current application and databases are possible.
2. **(first)** Of the goals in section 5, which wins when two conflict?
   Default: the order listed. If different: the mechanisms that serve the top goal change.
3. **(first)** Who could misuse the system, and what can they reach?
   Default: only faults and mistakes in the organisation's own code and operations. If outsiders or untrusted insiders can reach it: authentication, permission separation and limits at each interface.

## 1 Goal and outcomes

- **Goal:** enable the business's continuing growth: very high scalability while keeping availability and performance [said 2006-01-01]
- **Judged by:** not stated [gap: not in the public record]
- The current front-end application can no longer scale [said 2006-01-01]

## 2 Users and key flows

- Who uses the business's web front end, and how many [gap: not in the public record]
- Key flows and their unhappy paths [gap: not in the public record]

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| Engineering teams that change the front end and the back-end processes | many teams; counts unknown | yes | the shared application code and the shared databases | [said 2006-01-01]; counts [gap: not in the public record] |

## 3 Scope and design freedom

- **First version does:** everything the business does online: the application holds all the business logic, all the display logic and all the functions the business is known for [said 2006-01-01]
- **Not doing:** not stated [gap: not in the public record]
- **Design freedom:** the design may change how the system is split, deployed and how its data is held, provided the live business keeps working [default] cost: the design must include a way to move the live business over; if the arrangement must stay, only changes inside the current application and databases are possible

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |
| The business's data, in several databases | none: the databases are a shared resource, used by many teams and processes | not stated | not stated | many teams and processes | [said 2006-01-01]; size and retention [gap: not in the public record] |

- The shared databases make it very hard to scale out the business as a whole [said 2006-01-01]

## 5 Quality goals, ranked

1. **Scalability**: the system keeps up with continuing growth of the business [said 2006-01-01]
2. **Availability** is kept while it grows [said 2006-01-01]
3. **Performance** is kept while it grows [said 2006-01-01]

- **When they conflict:** goal 1 wins over goal 2, and goal 2 over goal 3, in the order listed; the order is this page's guess [default] cost: the mechanisms for goal 1 come first; a different order changes which trade-offs the design makes
- **Defends against:** faults and mistakes in the organisation's own code and operations [default] cost: checks against bad input and a record of who changed what; if outsiders or untrusted insiders can reach the system, it adds authentication, permission separation and limits at each interface
- **Does not defend against:** deliberate attacks by outsiders or insiders [default] cost: no hardening against attack
- **Exposed:** the web front end [said 2006-01-01]
- What else is reachable from outside [gap: not in the public record]

## 6 Constraints and stage

- **Stage:** live: the business has run for years on one application on web servers, talking to databases at the back end, and keeps growing [said 2006-01-01]
- **Must be kept:** not stated [gap: not in the public record]
- **External systems and their limits:** not stated [gap: not in the public record]
- **Runs on, operated by:** web servers and several databases [said 2006-01-01]; who operates them [gap: not in the public record]
- **Isolation today:** parts that need to scale on their own share resources with other, unknown code paths; there is no isolation and, as a result, no clear ownership [said 2006-01-01]
- **Evolution today:** front-end and back-end processes are held back in how they can change, because many teams and processes share them [said 2006-01-01]
- **Acceptable downtime:** not stated [gap: not in the public record]
- **Team, time, money:** many teams [said 2006-01-01]; counts, time and budget [gap: not in the public record]
- **Law, contract, company rule:** not stated [gap: not in the public record]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| The business keeps growing | likely | ongoing | [said 2006-01-01] |

## 8 Decided and open

**Decided:**

| Decision | By | When | Written in | For this design | Superseded by |
| --- | --- | --- | --- | --- | --- |
| One application on web servers holds all business logic, display logic and functions | the organisation | before 2006 | the published account (2006) | not asked | - |
| Several databases at the back end, shared by many teams and processes | the organisation | before 2006 | the published account (2006) | not asked | - |

**Open:** none named in the public record [gap: not in the public record]

## Defaults in force

| Default | Costs the design |
| --- | --- |
| The design may change how the system is split, deployed and how its data is held, provided the live business keeps working | a way to move the live business over; if wrong, only changes inside the current application and databases are possible |
| The goals rank in the order listed | the mechanisms for scalability come first |
| Only faults and mistakes in the organisation's own code and operations; no deliberate attack | checks against bad input and a record of changes; no hardening against attack |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| front end | the application that serves the web pages and holds all business and display logic | the published account (2006) |
| back end | the several shared databases behind the front end | the published account (2006) |
