# Architecture inputs: Corvel

- **Status:** Draft, 3 blocking gaps
- **Covers:** one system: the multi-step processes that set up each new catalogue item before customers can use it
- **Last updated:** 2016-01-01
- **Sources read:** the organisation's own published engineering account (2016); title and address withheld for this back-test
- **Not found:** how many teams and separate services take part in the processes; failure or delay incidents; latency needs per step; where it runs; who it must defend against; which goal wins a conflict

## Blocking questions

1. **(first)** May the design change how the set-up processes are run today (the arrangement under section 8, each line to be marked fixed or open), or must it fit inside that arrangement?
   Default: it may change it, provided running processes keep working. If it must fit inside: only changes within each application are possible.
2. **(first)** Of the goals in section 5, which wins when two conflict?
   Default: the order listed. If different: the mechanisms that serve the top goal change.
3. **(first)** Who could misuse the system, and what can they reach?
   Default: only faults and mistakes in the organisation's own code and operations. If outsiders or untrusted insiders can reach it: authentication, permission separation and limits at each interface.

## 1 Goal and outcomes

- **Goal:** keep the item set-up processes working as business needs and their complexity grow, and be able to tell what is left to do for any item [said 2016-01-01]
- **Judged by:** not stated [gap: not in the public record]

| Outcome | Measure | Today | Target | Source |
| --- | --- | --- | --- | --- |
| Processes run at the needed scale | set-up processes running at the same time | unknown | millions | [said 2016-01-01]; today's figure [gap: not in the public record] |
| Progress of an item can be read | can the team answer "what is left before item X is set up?" | almost no systematic way | able to answer it | [said 2016-01-01] |

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| Engineers of the platform team that runs the processes | one team; head count unknown | yes | unknown | [said 2016-01-01]; head count and access [gap: not in the public record] |

1. **Set up an item**: an item needs to be set up → a series of asynchronous tasks runs on several separate services → the item is ready for customers. Some of these processes run for several days. Unhappy paths: a process must be paused, resumed or restarted; nobody can tell what is still left for an item. [said 2016-01-01]

- Other people who use the processes' results, and how many [gap: not in the public record]

## 3 Scope and design freedom

- **First version does:** runs the set-up processes for new items, including ones that last several days [said 2016-01-01]
- **Not doing:** not stated [gap: not in the public record]
- **Design freedom:** the design may change how the processes are run, provided running processes keep working [default] cost: the design must include a way to move running processes over; if the current arrangement must stay, the design shrinks to changes inside each application

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |
| State of each running process | a database used to manage process state; which application owns it is not stated | unknown | unknown | unknown | [said 2016-01-01]; owner, size, retention, visibility [gap: not in the public record] |

**Core, supporting, generic:** not stated [gap: not in the public record]

## 5 Quality goals, ranked

1. **Scale**: millions of set-up processes running at the same time [said 2016-01-01]
2. **Control of each process**: a process can be paused, resumed and restarted [said 2016-01-01]
3. **Visibility**: the team can answer, for any item, what is left before it is set up [said 2016-01-01]

- **When they conflict:** goal 1 wins over goal 2, and goal 2 over goal 3, in the order listed; the order is this page's guess [default] cost: the mechanisms for goal 1 come first; a different order changes which trade-offs the design makes
- **Defends against:** faults and mistakes in the organisation's own code and operations [default] cost: checks against bad input and a record of who changed what; if outsiders or untrusted insiders can reach the system, it adds authentication, permission separation and limits at each interface
- **Does not defend against:** deliberate attacks by outsiders or insiders [default] cost: no hardening against attack
- **Exposed:** not stated [gap: not in the public record]

## 6 Constraints and stage

- **Stage:** live: the set-up processes run today, as asynchronous tasks on several separate services [said 2016-01-01]
- **Must be kept:** not stated [gap: not in the public record]
- **External systems and their limits:** not stated [gap: not in the public record]
- **Runs on, operated by:** run by one platform team [said 2016-01-01]; where it runs [gap: not in the public record]
- **Acceptable downtime:** not stated [gap: not in the public record]
- **Team, time, money:** one platform team [said 2016-01-01]; its size, time and budget [gap: not in the public record]
- **Law, contract, company rule:** not stated [gap: not in the public record]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| More processes, and more complex ones, as business needs grow | likely | not stated | [said 2016-01-01] |
| Processes running at the same time reach millions | likely: stated as a requirement | not stated | [said 2016-01-01] |

## 8 Decided and open

**Decided:**

| Decision | By | When | Written in | For this design | Superseded by |
| --- | --- | --- | --- | --- | --- |
| The steps of a process are chained by applications publishing and subscribing to messages, calling each other directly, and keeping process state in a database; the flow of each process is written inside the code of several applications | the organisation | before 2016 | the published account (2016) | not asked | - |
| The tasks of a process run on several separate services | the organisation | before 2016 | the published account (2016) | not asked | - |

**Open:** none named in the public record [gap: not in the public record]

## Defaults in force

| Default | Costs the design |
| --- | --- |
| The design may change how the processes are run, provided running processes keep working | a way to move running processes over; if wrong, only changes inside each application are possible |
| The goals rank in the order listed | the mechanisms for scale come first |
| Only faults and mistakes in the organisation's own code and operations; no deliberate attack | checks against bad input and a record of changes; no hardening against attack |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| item | one entry in the catalogue that must be set up before customers can use it | the published account (2016) |
| process | the multi-step set-up of one item; some last several days | the published account (2016) |
| task | one asynchronous step of a process, run on one of the separate services | the published account (2016) |
