# Architecture inputs: Wrenfield

- **Status:** Draft, 4 blocking gaps
- **Covers:** one system: the current generation of a large hosted software product
- **Last updated:** 2016-01-01
- **Sources read:** the organisation's own published account (2016); title and address withheld for this back-test
- **Not found:** what the product is for and who its users are; traffic and data volumes; deploy frequency; incident history; how the older generations are run; who it must defend against; what is expected to change

## Blocking questions

1. **(first)** May the design choose freely how the current generation of the product is split and deployed, or must it keep the way it is built today?
   Default: it may choose freely; the older generations keep running as they are. If it must keep today's build: only changes inside it are possible.
2. **(first)** Of the goals in section 5, which wins when two conflict?
   Default: the order listed. If different: the mechanisms that serve the top goal change.
3. **(first)** What do you expect to add or change in the next year or two?
   Default: use grows; no other direction is likely. If another direction is likely: the design places a boundary there.
4. Who could misuse the system, and what can they reach?
   Default: only faults and mistakes in the organisation's own code and operations. If outsiders or untrusted insiders can reach it: authentication, permission separation and limits at each interface.

## 1 Goal and outcomes

- **Goal:** not stated [gap: not in the public record]
- **Judged by:** not stated [gap: not in the public record]
- In the organisation's words, the situation is "a very broad scope, deep commitments, and a very small budget" [said 2016-01-01]

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| Users of the product | millions | unknown | six platforms: the web, two phone platforms, two desktop platforms, and email | [said 2016-01-01]; whether they are technical [gap: not in the public record] |

- Key flows and their unhappy paths [gap: not in the public record]

## 3 Scope and design freedom

- **First version does:** the current generation of the product: hundreds of screens of various kinds, on six platforms [said 2016-01-01]
- **Size:** about 200 request-handling classes with about 900 methods, and a domain model of about 190 classes with about 1,500 methods [said 2016-01-01]
- **Not doing:** not stated [gap: not in the public record]
- **Design freedom:** the design may choose freely how the current generation is split and deployed; the older generations keep running as they are [default] cost: the design may change how the product is built; if today's build must stay, only changes inside it are possible

## 4 Data and terms

- Kinds of data, their owners, sizes and retention [gap: not in the public record]

## 5 Quality goals, ranked

1. **Breadth**: the product covers hundreds of screens on six platforms [said 2016-01-01]
2. **Commitments kept**: the older generations of the product keep working indefinitely [said 2016-01-01]
3. **Small budget**: the work fits a team of about 12 programmers and 7 designers [said 2016-01-01]

- **When they conflict:** goal 1 wins over goal 2, and goal 2 over goal 3, in the order listed; the order is this page's guess [default] cost: the mechanisms for goal 1 come first; a different order changes which trade-offs the design makes
- **Defends against:** faults and mistakes in the organisation's own code and operations [default] cost: checks against bad input and a record of who changed what; if outsiders or untrusted insiders can reach the system, it adds authentication, permission separation and limits at each interface
- **Does not defend against:** deliberate attacks by outsiders or insiders [default] cost: no hardening against attack
- **Exposed:** the product on its six platforms, to its users [said 2016-01-01]

## 6 Constraints and stage

- **Stage:** live: millions of users; a back catalogue of older generations of the product that the organisation has committed to maintain indefinitely [said 2016-01-01]
- **Must be kept:** the older generations of the product, maintained indefinitely [said 2016-01-01]
- **External systems and their limits:** not stated [gap: not in the public record]
- **Runs on, operated by:** kept running by the programmers themselves [said 2016-01-01]; where it runs [gap: not in the public record]
- **Acceptable downtime:** not stated [gap: not in the public record]
- **Team, time, money:** one small team: about 12 programmers, many of them busy keeping the systems built over the past years running, and 7 designers [said 2016-01-01]; time and money [gap: not in the public record]
- **Law, contract, company rule:** not stated [gap: not in the public record]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| Use grows; no other direction assumed | likely | not stated | [default] cost: no boundary is placed for any other change; if another direction is likely, the design needs a boundary there |

## 8 Decided and open

**Decided:** no earlier structural decision is given in the public record [gap: not in the public record]

**Open:** none named in the public record [gap: not in the public record]

## Defaults in force

| Default | Costs the design |
| --- | --- |
| The design may choose freely how the current generation is split and deployed; older generations keep running as they are | the design may change how the product is built; if wrong, only changes inside today's build are possible |
| The goals rank in the order listed | the mechanisms for breadth come first |
| Use grows; no other direction is likely | no boundary is placed for any other change |
| Only faults and mistakes in the organisation's own code and operations; no deliberate attack | checks against bad input and a record of changes; no hardening against attack |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| platform | one way users reach the product: the web, a phone platform, a desktop platform, or email | the published account (2016) |
| generation | one major version of the product; older generations stay in service | the published account (2016) |
