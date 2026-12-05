# Architecture inputs: Brackwater

- **Status:** Draft, 3 blocking gaps
- **Covers:** one system: receiving customers' event data and forwarding each event to the outside tools ("outlets") that take it
- **Last updated:** 2018-01-01
- **Sources read:** the organisation's own published engineering account (2018); title and address withheld for this back-test
- **Not found:** exact team size; the date of the decision; deploy frequency and incident counts; how events are kept; who it must defend against; goals other than timely delivery

## Blocking questions

1. **(first)** May the design change how event intake, queueing and delivery are split and deployed (the arrangement under section 8, to be marked fixed or open), or must it fit inside that arrangement?
   Default: it may change them, provided delivery keeps running. If it must fit inside: only changes within today's intake API and shared queue are possible.
2. **(first)** Besides timely delivery, what are the second and third quality goals, and which loses when two conflict?
   Default: timely delivery wins; no other goal is assumed. If another goal ranks first: the mechanisms that serve it come first.
3. **(first)** Who could misuse the system, and what can they reach?
   Default: only faults and mistakes in the organisation's own code and operations. If outsiders or untrusted insiders can reach it: authentication, permission separation and limits at each interface.

## 1 Goal and outcomes

- **Goal:** each event reaches its outlets on time; a slow or failing outlet must not delay delivery to the others [said 2018-01-01]
- **Judged by:** not stated [gap: not in the public record]

| Outcome | Measure | Today | Target | Source |
| --- | --- | --- | --- | --- |
| No added delay | time from intake to delivery at each outlet | rises for every outlet when one outlet slows or goes down | no increase in wait time anywhere | [said 2018-01-01] |

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| Customers whose events are forwarded | unknown | unknown | an intake API | [said 2018-01-01]; count and skills [gap: not in the public record] |
| Outlets: outside tools that receive events, for example analytics tools, testing tools or a custom web hook | over a hundred kinds | - | the system calls each outlet's API | [said 2018-01-01] |

1. **Deliver an event**: an event arrives at the intake API → it goes onto one shared queue → it is sent to the API of each outlet that takes it. Unhappy paths: an outlet is slow or down; its retries flood the shared queue and delay delivery to every outlet. [said 2018-01-01]

## 3 Scope and design freedom

- **First version does:** forwards events to over a hundred kinds of outlet [said 2018-01-01]
- **Not doing:** not stated [gap: not in the public record]
- **Design freedom:** the design may change how intake, queueing and delivery are split and deployed, provided delivery keeps running [default] cost: the design must include a way to move live traffic over; if the arrangement must stay, only changes inside the intake API and shared queue are possible

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |
| Customers' events in transit | not stated | hundreds of thousands a second | not stated | not stated | [said 2018-01-01]; owner, retention, visibility [gap: not in the public record] |

- Load differs widely per outlet: some receive a handful of events a day, others thousands a second [said 2018-01-01]

## 5 Quality goals, ranked

1. **Timely delivery**: no increase in wait time anywhere, including when one outlet is slow or down [said 2018-01-01]
2. **Second goal** not stated [gap: not in the public record]
3. **Third goal** not stated [gap: not in the public record]

- **When they conflict:** timely delivery wins; no other goal is assumed [default] cost: the mechanisms for timely delivery come first; any other goal is traded away without being named
- **Defends against:** faults and mistakes in the organisation's own code and operations [default] cost: checks against bad input and a record of who changed what; if outsiders or untrusted insiders can reach the system, it adds authentication, permission separation and limits at each interface
- **Does not defend against:** deliberate attacks by outsiders or insiders [default] cost: no hardening against attack
- **Exposed:** the intake API, to customers [said 2018-01-01]
- Whether anything else is reachable from outside [gap: not in the public record]

## 6 Constraints and stage

- **Stage:** live: customers rely on the timeliness of delivery; the intake API and the shared queue run today [said 2018-01-01]
- **Must be kept:** not stated [gap: not in the public record]
- **External systems and their limits:** over a hundred kinds of outlet API, outside the organisation's control; an outlet being slow or down is a known case [said 2018-01-01]; their rate and size limits [gap: not in the public record]
- **Runs on, operated by:** not stated [gap: not in the public record]
- **Acceptable downtime:** not stated [gap: not in the public record]
- **Team, time, money:** a small team [said 2018-01-01]; its exact size, time and budget [gap: not in the public record]
- **Law, contract, company rule:** not stated [gap: not in the public record]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| More kinds of outlet: about three new ones a month on average | likely | ongoing | [said 2018-01-01] |

## 8 Decided and open

**Decided:**

| Decision | By | When | Written in | For this design | Superseded by |
| --- | --- | --- | --- | --- | --- |
| One intake API passes events to one shared queue, from which all outlets are served | the organisation | before 2018 | the published account (2018) | not asked | - |

**Open:** none named in the public record [gap: not in the public record]

## Defaults in force

| Default | Costs the design |
| --- | --- |
| The design may change how intake, queueing and delivery are split and deployed, provided delivery keeps running | a way to move live traffic over; if wrong, only changes inside the intake API and shared queue are possible |
| Timely delivery wins; no other goal is assumed | any other goal is traded away without being named |
| Only faults and mistakes in the organisation's own code and operations; no deliberate attack | checks against bad input and a record of changes; no hardening against attack |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| event | one record of customer data that arrives at the intake API | the published account (2018) |
| outlet | an outside tool whose API receives events; over a hundred kinds | the published account (2018) |
| shared queue | the one queue between the intake API and all outlets | the published account (2018) |
