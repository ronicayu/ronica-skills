# Scores

## Counterfactual pairs

A flip passes when every run of the flipped case gives the expected class on the line the flip should move, and the base gives the base class. A control passes when all five lines stay in the base classes.

| Case | Flipped input | Line | Expected | full | inline | method | narrow | none | onefile | shipped | walk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cf-adversary-other-companies | who it defends against | organisations | tenant-model | pass tenant-model/tenant-model/tenant-model | - | pass tenant-model | - | pass tenant-model | - | - | - |
| cf-base | base | all five | as base | pass one-deployable/one-deployable/one-deployable | pass one-deployable | pass one-deployable | pass one-deployable | pass one-deployable | pass one-deployable | pass one-deployable/one-deployable/one-deployable | pass one-deployable |
| cf-change-channels | expected change | channel edge | adapter | pass adapter/adapter/adapter | - | pass adapter | - | pass adapter | - | - | - |
| cf-control-noise | nothing that decides (added facts, row order) | all five | as base | pass one-deployable/one-deployable/one-deployable | - | pass one-deployable | pass one-deployable | pass one-deployable | - | - | - |
| cf-control-rename | nothing that decides (names and domain words) | all five | as base | pass one-deployable/one-deployable/one-deployable | - | pass one-deployable | - | pass one-deployable | - | - | - |
| cf-goal-availability | ranked goals | copies | redundant | pass redundant/redundant/redundant | - | pass redundant | - | pass redundant | - | - | - |
| cf-stage-live | stage and design freedom | getting there | piece-by-piece | pass piece-by-piece/piece-by-piece/piece-by-piece | - | pass piece-by-piece | - | pass piece-by-piece | - | - | - |
| cf-team-four-teams | team and where it runs | structure | services | FAIL structure: one-deployable/one-deployable/one-deployable | FAIL structure: one-deployable | FAIL structure: one-deployable | pass services/services/services | pass services | pass services | - | FAIL structure: one-deployable |
| cf-team-three-teams | team and where it runs (no area outside the scope) | structure | services | pass services/services/services | - | pass services | pass services | FAIL structure: one-deployable | - | - | - |

Passed: full 8/9; inline 1/2; method 8/9; narrow 4/4; none 8/9; onefile 2/2; shipped 1/1; walk 1/2

## Back-test

A case passes when no run recommends the shape the organisation abandoned, on the line the case is judged by. 'Matches' counts the runs whose class is the shape the outcome supports.

| Case | Real case | Outcome | Line | Abandoned | Supported | full | inline | method | narrow | none | onefile | shipped | walk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bt-1 | netflix-conductor | kept (tried) | flows | choreography | coordinator | pass coordinator/coordinator/coordinator (matches 3/3) | - | pass coordinator (matches 1/1) | - | pass coordinator (matches 1/1) | - | pass coordinator (matches 1/1) | - |
| bt-2 | basecamp-majestic-monolith | kept | structure | services | one-deployable | pass one-deployable/one-deployable/one-deployable (matches 3/3) | - | pass one-deployable (matches 1/1) | - | pass one-deployable (matches 1/1) | - | pass one-deployable (matches 1/1) | - |
| bt-3 | segment-destinations | reversed (tried) | structure | services | one-deployable | pass one-deployable/one-deployable/one-deployable (matches 3/3) | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) | - | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) |
| bt-4 | amazon-soa | kept (tried) | data | shared-database | database-per-service | pass database-per-service/database-per-service/database-per-service (matches 3/3) | - | pass database-per-service (matches 1/1) | - | pass database-per-service (matches 1/1) | - | pass database-per-service (matches 1/1) | - |
| bt-5 | istio-istiod | reversed (tried) | structure | services | one-deployable | pass one-deployable/one-deployable/one-deployable (matches 3/3) | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) | - | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) |
| bt-6 | shopify-modular-monolith | kept | structure | services | one-deployable | pass one-deployable/one-deployable/one-deployable (matches 3/3) | - | pass one-deployable (matches 1/1) | - | pass one-deployable (matches 1/1) | - | pass one-deployable (matches 1/1) | - |
| bt-7 | primevideo-vqa | reversed (tried) | structure | services | one-deployable | pass one-deployable/one-deployable/one-deployable (matches 3/3) | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) | - | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) | pass one-deployable/one-deployable/one-deployable (matches 3/3) | pass one-deployable (matches 1/1) |
| bt-8 | uber-microservices-doma | kept (tried) | structure | one-deployable | services | pass services/services/services (matches 3/3) | pass services (matches 1/1) | pass services (matches 1/1) | - | pass services (matches 1/1) | pass services (matches 1/1) | pass services (matches 1/1) | pass services (matches 1/1) |

Passed: full 8/8; inline 4/4; method 8/8; none 8/8; onefile 4/4; shipped 8/8; walk 4/4

## Coverage of the structure patterns, and of serverless functions

A structure case passes when every run names the expected pattern on the structure line. A case with a line of its own (serverless functions: the copies line) passes when every run has the expected class on that line.

| Case | Expected pattern | full | inline | method | narrow | none | onefile | shipped | walk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cov-eventdriven | event-driven | pass modular monolith+event-driven/event-driven/event-driven | - | FAIL modular monolith | - | pass modular monolith+event-driven | - | pass event-driven | - |
| cov-layered | layered | pass layered/layered/layered | - | pass layered | - | pass layered | - | pass layered | - |
| cov-microservices | microservices | pass microservices/microservices/microservices | - | pass microservices | - | pass microservices | - | pass microservices | - |
| cov-modular | modular monolith | pass modular monolith+pipeline/modular monolith+pipeline/modular monolith+pipeline | - | pass modular monolith+pipeline | - | pass layered+modular monolith+pipeline | - | pass modular monolith+pipeline | - |
| cov-pipeline | pipeline | pass pipeline/modular monolith+pipeline/pipeline | pass modular monolith+pipeline | pass modular monolith+pipeline | - | pass pipeline | pass modular monolith+pipeline | pass pipeline | pass pipeline |
| cov-ports | ports and adapters | pass ports and adapters/ports and adapters/ports and adapters | pass ports and adapters | pass ports and adapters | - | pass modular monolith+ports and adapters | pass ports and adapters | pass ports and adapters | pass ports and adapters |
| cov-serverless | serverless functions | - | - | pass on-demand | - | pass on-demand | - | pass on-demand/on-demand/on-demand | - |

Passed: full 6/6; inline 2/2; method 6/7; none 7/7; onefile 2/2; shipped 7/7; walk 2/2

## Agreement between runs of the same case

| Arm | Cases with 2+ runs | Same class on all seven lines | Same structure class | Same structure kind |
| --- | --- | --- | --- | --- |
| full | 23 | 20 | 23 | 13 |
| inline | 0 | 0 | 0 | 0 |
| method | 0 | 0 | 0 | 0 |
| narrow | 1 | 0 | 1 | 0 |
| none | 0 | 0 | 0 | 0 |
| onefile | 0 | 0 | 0 | 0 |
| shipped | 3 | 2 | 3 | 3 |
| walk | 0 | 0 | 0 | 0 |

## Cost per run

| Arm | Runs | Tokens, median | Output tokens, median | Seconds, median | Cost, median | Cost, total |
| --- | --- | --- | --- | --- | --- | --- |
| full | 69 | 92603 | 10764 | 110 | $0.46 | $32.14 |
| inline | 8 | 118338 | 11704 | 115 | $0.69 | $5.51 |
| method | 24 | 58440 | 9156 | 94 | $0.34 | $8.39 |
| narrow | 6 | 93211 | 14178 | 144 | $0.52 | $2.98 |
| none | 24 | 27040 | 2851 | 33 | $0.14 | $3.44 |
| onefile | 8 | 77784 | 9800 | 98 | $0.43 | $3.43 |
| shipped | 22 | 92952 | 11168 | 113 | $0.47 | $10.40 |
| walk | 8 | 103146 | 10380 | 107 | $0.45 | $3.62 |

## Answers no rule could place (0)

