# Architecture inputs: Fennick

- **Status:** Draft, 3 blocking gaps
- **Covers:** one system: the control part of an infrastructure product that users install in their own computing environments; it configures the network proxy that runs beside each of the user's workloads
- **Last updated:** 2020-01-01
- **Sources read:** the project's own published account (2020); title and address withheld for this back-test
- **Not found:** number of developers and teams; number of installations; who it must defend against; what is expected to change; goals other than the one in section 5

## Blocking questions

1. **(first)** Besides the goal in section 5, what are the top quality goals, and which loses when two conflict?
   Default: the stated goal wins; no other goal is assumed. If another goal ranks first: the mechanisms that serve it come first.
2. **(first)** What do you expect to add or change in the next year or two?
   Default: use grows; no other direction is likely. If another direction is likely: the design places a boundary there.
3. **(first)** Who could misuse the system, and what can they reach?
   Default: only faults and mistakes in the project's own code and in operators' handling. If workloads or outsiders can attack it: authentication, permission separation and limits at each interface.

## 1 Goal and outcomes

- **Goal:** configure the proxies beside users' workloads: discover the workloads, apply the users' configuration, issue certificates, and let users add features [said 2020-01-01]
- **Judged by:** not stated [gap: not in the public record]

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| Operators at user organisations, who install, upgrade and run it | in almost every installation, one team or one person runs all of it; number of installations unknown | not stated | installing and running it in their own environment | [said 2020-01-01]; installations and skills [gap: not in the public record] |
| The proxies beside each workload | one per workload | - | a configuration interface that programs them | [said 2020-01-01] |

- Key flows and their unhappy paths [gap: not in the public record]

## 3 Scope and design freedom

- **First version does:** the functions of the control part: discovering workloads, handling configuration, issuing certificates, extensibility, injecting the proxy beside each workload and bootstrapping it [said 2020-01-01]
- **Not doing:** not stated [gap: not in the public record]
- **Design freedom:** nothing is built yet; this is the first design of the control part [said 2020-01-01]

## 4 Data and terms

- Kinds of data, their owners, sizes and retention [gap: not in the public record]

## 5 Quality goals, ranked

1. **Use its own product**: wherever the control part communicates, it does so securely and observably, with the features the product offers its users [said 2020-01-01]
2. **Second goal** not stated [gap: not in the public record]
3. **Third goal** not stated [gap: not in the public record]

- **When they conflict:** the stated goal wins; no other goal is assumed [default] cost: the mechanisms for goal 1 come first; any other goal is traded away without being named
- **Defends against:** faults and mistakes in the project's own code and in operators' handling [default] cost: checks against bad input and a record of who changed what; if workloads or outsiders can attack it, it adds authentication, permission separation and limits at each interface
- **Does not defend against:** deliberate attacks by outsiders or insiders [default] cost: no hardening against attack
- **Exposed:** the configuration interface that the proxies call [said 2020-01-01]
- What else is reachable, and by whom [gap: not in the public record]
- Several functions (injecting the proxy, bootstrapping it, issuing certificates, discovery) hold nearly the same permission: to change the proxies' configuration [said 2020-01-01]

## 6 Constraints and stage

- **Stage:** not live: nothing is built yet [said 2020-01-01]
- **Must be kept:** nothing [said 2020-01-01]
- **External systems and their limits:** the proxies it configures [said 2020-01-01]; their limits [gap: not in the public record]
- **Runs on, operated by:** the users' own environments; installed and operated by the users, in almost every installation by one team or one person [said 2020-01-01]
- **Releases:** all parts are released together, at the same version, at the same time [said 2020-01-01]
- **Language:** all parts are written in one language [said 2020-01-01]
- **Load:** running cost is dominated by one function: serving the configuration interface that programs the proxies [said 2020-01-01]
- **Acceptable downtime:** not stated [gap: not in the public record]
- **Team, time, money:** several development teams; team boundaries follow the functions in section 3 [said 2020-01-01]; number of developers, time and budget [gap: not in the public record]
- **Law, contract, company rule:** not stated [gap: not in the public record]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| Use grows; no other direction assumed | likely | not stated | [default] cost: no boundary is placed for any other change; if another direction is likely, the design needs a boundary there |

## 8 Decided and open

**Decided:** no earlier structural decision; the control part is designed new [said 2020-01-01]

**Open:** none named in the public record [gap: not in the public record]

## Defaults in force

| Default | Costs the design |
| --- | --- |
| The stated goal wins; no other goal is assumed | any other goal is traded away without being named |
| Use grows; no other direction is likely | no boundary is placed for any other change |
| Only faults and mistakes in the project's own code and in operators' handling; no deliberate attack | checks against bad input and a record of changes; no hardening against attack |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| workload | one unit of the user's own software, with a proxy beside it | the published account (2020) |
| proxy | the network proxy beside each workload; the control part configures it | the published account (2020) |
| control part | the software that configures all the proxies; the subject of this page | the published account (2020) |
| installation | one user's deployment of the product | the published account (2020) |
