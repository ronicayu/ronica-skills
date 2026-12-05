# Architecture inputs: Ambery

- **Status:** Draft, 4 blocking gaps
- **Covers:** one system: the core codebase of a hosted business platform
- **Last updated:** 2019-01-01
- **Sources read:** the organisation's own published engineering account (2019); title and address withheld for this back-test
- **Not found:** number of teams and developers at the time; deploys per day; how the data is stored and shared; build and test times; who the platform's customers are and how many; who it must defend against; what is expected to change

## Blocking questions

1. **(first)** May the design change how the core codebase is split and deployed (the arrangement under section 8, to be marked fixed or open), or must it fit inside that arrangement?
   Default: it may change it, provided the live platform keeps working. If it must fit inside: only changes within today's codebase are possible.
2. **(first)** What is the third quality goal, and which goal loses when two conflict?
   Default: the order listed; no third goal is assumed. If different: the mechanisms that serve the top goal change.
3. **(first)** What do you expect to add or change in the next year or two?
   Default: use grows; no other direction is likely. If another direction is likely: the design places a boundary there.
4. Who could misuse the system, and what can they reach?
   Default: only faults and mistakes in the organisation's own code and operations. If outsiders or untrusted insiders can reach it: authentication, permission separation and limits at each interface.

## 1 Goal and outcomes

- **Goal:** make building and testing new features in the core codebase easier for the developers who work in it [said 2019-01-01]
- **Judged by:** the developers who work in the core codebase; their main pain points were collected in a survey of all of them [said 2019-01-01]

| Outcome | Measure | Today | Target | Source |
| --- | --- | --- | --- | --- |
| Fewer surprise failures | unrelated test failures after a small change | a harmless-looking change can trigger a cascade of them | not stated | [said 2019-01-01]; target [gap: not in the public record] |
| Less context needed | what a developer must know to make a simple change | a lot | not stated | [said 2019-01-01]; target [gap: not in the public record] |

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| Developers working in the core codebase | more than a thousand over more than ten years; the number at the time is unknown | yes | the one codebase | [said 2019-01-01]; number at the time [gap: not in the public record] |

- The platform's customers, how many, and how they reach it [gap: not in the public record]
- Key flows and their unhappy paths [gap: not in the public record]

## 3 Scope and design freedom

- **First version does:** the many functions of the platform, for example billing the businesses that use it, managing add-ons built by outside developers, keeping product catalogues up to date and arranging delivery [said 2019-01-01]
- **Not doing:** not stated [gap: not in the public record]
- **Design freedom:** the design may change how the core codebase is split and deployed, provided the live platform keeps working [default] cost: the design must include a way to move the live platform over; if the arrangement must stay, only changes inside today's codebase are possible

## 4 Data and terms

- How data is stored and which function owns which data [gap: not in the public record]

## 5 Quality goals, ranked

1. **Ease of change**: a change in one function does not break unrelated parts; a simple change needs little context [said 2019-01-01]
2. **Speed of building and testing new features**, which keeps getting harder [said 2019-01-01]
3. **Third goal** not stated [gap: not in the public record]

- **When they conflict:** goal 1 wins over goal 2, in the order listed; no third goal is assumed [default] cost: the mechanisms for goal 1 come first; a different order changes which trade-offs the design makes
- **Defends against:** faults and mistakes in the organisation's own code and operations [default] cost: checks against bad input and a record of who changed what; if outsiders or untrusted insiders can reach the system, it adds authentication, permission separation and limits at each interface
- **Does not defend against:** deliberate attacks by outsiders or insiders [default] cost: no hardening against attack
- **Exposed:** not stated [gap: not in the public record]

## 6 Constraints and stage

- **Stage:** live: the platform has been built and run for more than ten years [said 2019-01-01]
- **Today's code:** one very large codebase; all the functions were built in it with no boundaries between them [said 2019-01-01]
- **The organisation's diagnosis:** all the problems in section 1 come from the lack of boundaries between distinct functions in the code [said 2019-01-01]
- **Must be kept:** not stated [gap: not in the public record]
- **External systems and their limits:** not stated [gap: not in the public record]
- **Runs on, operated by:** not stated [gap: not in the public record]
- **Acceptable downtime:** not stated [gap: not in the public record]
- **Language:** the codebase is written in one language and one web framework [said 2019-01-01]
- **Team, time, money:** teams, time and budget not stated [gap: not in the public record]
- **Law, contract, company rule:** not stated [gap: not in the public record]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| Use grows; no other direction assumed | likely | not stated | [default] cost: no boundary is placed for any other change; if another direction is likely, the design needs a boundary there |

## 8 Decided and open

**Decided:**

| Decision | By | When | Written in | For this design | Superseded by |
| --- | --- | --- | --- | --- | --- |
| All functions of the platform are built in one codebase, with no boundaries between them | the organisation | before 2019 | the published account (2019) | not asked | - |

**Open:** none named in the public record [gap: not in the public record]

## Defaults in force

| Default | Costs the design |
| --- | --- |
| The design may change how the core codebase is split and deployed, provided the live platform keeps working | a way to move the live platform over; if wrong, only changes inside today's codebase are possible |
| Goal 1 wins over goal 2; no third goal is assumed | the mechanisms for ease of change come first |
| Use grows; no other direction is likely | no boundary is placed for any other change |
| Only faults and mistakes in the organisation's own code and operations; no deliberate attack | checks against bad input and a record of changes; no hardening against attack |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| core codebase | the one codebase that holds all the platform's functions | the published account (2019) |
| function | one business area of the platform, such as billing, add-ons, catalogues or delivery | the published account (2019) |
| add-on | software built by outside developers that businesses use with the platform | the published account (2019) |
