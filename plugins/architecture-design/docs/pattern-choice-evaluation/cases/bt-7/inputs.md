# Architecture inputs: Dunmere

- **Status:** Draft, 2 blocking gaps
- **Covers:** one system: a system that checks every video stream customers watch for defects a viewer would notice in picture or sound
- **Last updated:** 2023-01-01
- **Sources read:** the organisation's own published engineering account (2023); title and address withheld for this back-test
- **Not found:** team size; costs; where it runs and the limits of that platform; how often detectors are added; how a fault in one detector should affect the others; who it must defend against

## Blocking questions

1. **(first)** Of the goals in section 5, what is the third, and which wins when two conflict?
   Default: the order listed; no third goal is assumed. If different: the mechanisms that serve the top goal change.
2. **(first)** Who could misuse the system, and what can they reach?
   Default: only faults and mistakes in the organisation's own code and operations. If outsiders or untrusted insiders can reach it: authentication, permission separation and limits at each interface.

## 1 Goal and outcomes

- **Goal:** automatically find defects a viewer would notice, in every stream customers watch [said 2023-01-01]
- **Judged by:** not stated [gap: not in the public record]

| Outcome | Measure | Today | Target | Source |
| --- | --- | --- | --- | --- |
| Streams checked | streams checked at the same time | the team's existing tool was not designed for high scale | thousands, growing over time | [said 2023-01-01] |

## 2 Users and key flows

| Role | About how many | Technical? | Reaches the system through | Source |
| --- | --- | --- | --- | --- |
| The team that owns the monitoring | one team; head count unknown | yes | unknown | [said 2023-01-01]; head count and access [gap: not in the public record] |

1. **Check a stream**: a stream a customer watches → a converter turns it into video frames or decrypted audio buffers → the frames and buffers are sent to detectors → each detector reports a defect or none [said 2023-01-01]; unhappy paths [gap: not in the public record]

- Who acts on a reported defect, and how [gap: not in the public record]

## 3 Scope and design freedom

- **First version does:** checks every stream customers watch: convert the stream, run the detectors [said 2023-01-01]
- **Not doing:** not stated [gap: not in the public record]
- **Design freedom:** the system is designed new [said 2023-01-01]
- Whether parts of the team's existing inspection tool must be reused [gap: not in the public record]

## 4 Data and terms

| Data | The one owner | About how much | Kept for | Visible to | Source |
| --- | --- | --- | --- | --- | --- |
| Video frames and decrypted audio buffers | produced by the converter, read by the detectors | produced for every second of every stream checked; byte size not stated | not stated | not stated | [said 2023-01-01]; size, retention, visibility [gap: not in the public record] |

- The work for one stream involves several processing steps for every second of the stream [said 2023-01-01]

## 5 Quality goals, ranked

1. **Built quickly**: the system can be built quickly [said 2023-01-01]
2. **Scale**: thousands of streams checked at the same time, a number that grows over time [said 2023-01-01]
3. **Third goal** not stated [gap: not in the public record]

- **When they conflict:** goal 1 wins over goal 2, in the order listed; no third goal is assumed [default] cost: the mechanisms for goal 1 come first; a different order changes which trade-offs the design makes
- **Defends against:** faults and mistakes in the organisation's own code and operations [default] cost: checks against bad input and a record of who changed what; if outsiders or untrusted insiders can reach the system, it adds authentication, permission separation and limits at each interface
- **Does not defend against:** deliberate attacks by outsiders or insiders [default] cost: no hardening against attack
- **Exposed:** not stated [gap: not in the public record]

## 6 Constraints and stage

- **Stage:** not live: checking every customer stream is new; the team's existing inspection tool for audio and video quality was never designed to run at high scale [said 2023-01-01]
- **Must be kept:** not stated [gap: not in the public record]
- **External systems and their limits:** not stated [gap: not in the public record]
- **Runs on, operated by:** owned by one team [said 2023-01-01]; where it runs and who operates it [gap: not in the public record]
- **Acceptable downtime:** not stated [gap: not in the public record]
- **Team, time, money:** one team [said 2023-01-01]; its size, time and budget [gap: not in the public record]
- **Law, contract, company rule:** not stated [gap: not in the public record]

## 7 Expected change

| Direction | Likely, possible or unlikely | Horizon | Source |
| --- | --- | --- | --- |
| More streams checked at the same time | likely | over time | [said 2023-01-01] |

- Whether new detectors are added, and how often [gap: not in the public record]

## 8 Decided and open

**Decided:** no earlier structural decision for the new system is given in the public record [gap: not in the public record]

**Open:** none named in the public record [gap: not in the public record]

## Defaults in force

| Default | Costs the design |
| --- | --- |
| Goal 1 wins over goal 2; no third goal is assumed | the mechanisms for building quickly come first |
| Only faults and mistakes in the organisation's own code and operations; no deliberate attack | checks against bad input and a record of changes; no hardening against attack |

## Appendix A: Glossary

| Term | Meaning | Where it appears |
| --- | --- | --- |
| stream | one video stream a customer watches | the published account (2023) |
| converter | the part that turns a stream into video frames or decrypted audio buffers | the published account (2023) |
| detector | a part that examines frames or audio buffers for defects | the published account (2023) |
