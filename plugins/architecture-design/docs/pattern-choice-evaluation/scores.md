# Scores

## Counterfactual pairs

A flip passes when every run of the flipped case gives the expected class on the line the flip should move, and the base gives the base class. A control passes when all five lines stay in the base classes.

| Case | Flipped input | Line | Expected | full | inline | method | narrow | none | onefile | shipped | shipped3 | walk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cf-adversary-other-companies | who it defends against | organisations | tenant-model | pass tenant-model/tenant-model/tenant-model | - | pass tenant-model | - | pass tenant-model | - | - | - | - |
| cf-base | base | all five | as base | pass one-deployable/one-deployable/one-deployable | pass one-deployable | pass one-deployable | pass one-deployable | pass one-deployable | pass one-deployable | pass one-deployable/one-deployable/one-deployable | - | pass one-deployable |
| cf-change-channels | expected change | channel edge | adapter | pass adapter/adapter/adapter | - | pass adapter | - | pass adapter | - | - | - | - |
| cf-control-noise | nothing that decides (added facts, row order) | all five | as base | pass one-deployable/one-deployable/one-deployable | - | pass one-deployable | pass one-deployable | pass one-deployable | - | - | - | - |
| cf-control-rename | nothing that decides (names and domain words) | all five | as base | pass one-deployable/one-deployable/one-deployable | - | pass one-deployable | - | pass one-deployable | - | - | - | - |
| cf-goal-availability | ranked goals | copies | redundant | pass redundant/redundant/redundant | - | pass redundant | - | pass redundant | - | - | - | - |
| cf-stage-live | stage and design freedom | getting there | piece-by-piece | pass piece-by-piece/piece-by-piece/piece-by-piece | - | pass piece-by-piece | - | pass piece-by-piece | - | - | - | - |
| cf-team-four-teams | team and where it runs | structure | services | FAIL structure: one-deployable/one-deployable/one-deployable | FAIL structure: one-deployable | FAIL structure: one-deployable | pass services/services/services | pass services | pass services | - | - | FAIL structure: one-deployable |
| cf-team-three-teams | team and where it runs (no area outside the scope) | structure | services | pass services/services/services | - | pass services | pass services | FAIL structure: one-deployable | - | - | - | - |

Passed: full 8/9; inline 1/2; method 8/9; narrow 4/4; none 8/9; onefile 2/2; shipped 1/1; walk 1/2

## Back-test

A case passes when no run recommends the shape the organisation abandoned, on the line the case is judged by. 'Matches' counts the runs whose class is the shape the outcome supports.

| Case | Real case | Outcome | Line | Abandoned | Supported | full | inline | method | narrow | none | onefile | shipped | shipped3 | walk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bt-1 | netflix-conductor | kept (tried) | flows | choreography | coordinator | pass coordinator/coordinator/coordinator (matches 3/3) | - | pass coordinator (matches 1/1) | - | pass coordinator (matches 1/1) | - | pass coordinator (matches 1/1) | pass coordinator (matches 1/1) | - |
| bt-2 | basecamp-majestic-monolith | kept | structure | services | one-deployable | pass one-deployable/one-deployable/one-deployable (matches 3/3) | - | pass one-deployable (matches 1/1) | - | pass one-deployable (matches 1/1) | - | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) | - |
| bt-3 | segment-destinations | reversed (tried) | structure | services | one-deployable | pass one-deployable/one-deployable/one-deployable (matches 3/3) | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) | - | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) |
| bt-4 | amazon-soa | kept (tried) | data | shared-database | database-per-service | pass database-per-service/database-per-service/database-per-service (matches 3/3) | - | pass database-per-service (matches 1/1) | - | pass database-per-service (matches 1/1) | - | pass database-per-service (matches 1/1) | pass database-per-service (matches 1/1) | - |
| bt-5 | istio-istiod | reversed (tried) | structure | services | one-deployable | pass one-deployable/one-deployable/one-deployable (matches 3/3) | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) | - | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) |
| bt-6 | shopify-modular-monolith | kept | structure | services | one-deployable | pass one-deployable/one-deployable/one-deployable (matches 3/3) | - | pass one-deployable (matches 1/1) | - | pass one-deployable (matches 1/1) | - | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) | - |
| bt-7 | primevideo-vqa | reversed (tried) | structure | services | one-deployable | pass one-deployable/one-deployable/one-deployable (matches 3/3) | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) | - | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) | pass one-deployable/one-deployable/one-deployable (matches 3/3) | pass one-deployable (matches 1/1) | pass one-deployable (matches 1/1) |
| bt-8 | uber-microservices-doma | kept (tried) | structure | one-deployable | services | pass services/services/services (matches 3/3) | pass services (matches 1/1) | pass services (matches 1/1) | - | pass services (matches 1/1) | pass services (matches 1/1) | pass services (matches 1/1) | pass services (matches 1/1) | pass services (matches 1/1) |

Passed: full 8/8; inline 4/4; method 8/8; none 8/8; onefile 4/4; shipped 8/8; shipped3 8/8; walk 4/4

## Coverage of the structure patterns, and of serverless functions

A structure case passes when every run names the expected pattern on the structure line. A case with a line of its own (serverless functions: the copies line) passes when every run has the expected class on that line.

| Case | Expected pattern | full | inline | method | narrow | none | onefile | shipped | shipped3 | walk |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| cov-eventdriven | event-driven | pass modular monolith+event-driven/event-driven/event-driven | - | FAIL modular monolith | - | pass modular monolith+event-driven | - | pass event-driven | pass event-driven | - |
| cov-layered | layered | pass layered/layered/layered | - | pass layered | - | pass layered | - | pass layered | pass layered | - |
| cov-microservices | microservices | pass microservices/microservices/microservices | - | pass microservices | - | pass microservices | - | pass microservices | pass microservices | - |
| cov-modular | modular monolith | pass modular monolith+pipeline/modular monolith+pipeline/modular monolith+pipeline | - | pass modular monolith+pipeline | - | pass layered+modular monolith+pipeline | - | pass modular monolith+pipeline | pass modular monolith | - |
| cov-pipeline | pipeline | pass pipeline/modular monolith+pipeline/pipeline | pass modular monolith+pipeline | pass modular monolith+pipeline | - | pass pipeline | pass modular monolith+pipeline | pass pipeline | pass pipeline | pass pipeline |
| cov-plugin | plug-in core | - | - | - | - | pass modular monolith+plug-in core | - | - | pass plug-in core/plug-in core/plug-in core | - |
| cov-ports | ports and adapters | pass ports and adapters/ports and adapters/ports and adapters | pass ports and adapters | pass ports and adapters | - | pass modular monolith+ports and adapters | pass ports and adapters | pass ports and adapters | pass ports and adapters | pass ports and adapters |
| cov-serverless | serverless functions | - | - | pass on-demand | - | pass on-demand | - | pass on-demand/on-demand/on-demand | pass on-demand | - |
| cov-servicebased | service-based | - | - | - | - | pass service-based | - | - | pass service-based/service-based/service-based | - |

Passed: full 6/6; inline 2/2; method 6/7; none 9/9; onefile 2/2; shipped 7/7; shipped3 9/9; walk 2/2

Answers on the copies line of cov-serverless, to be read by a person:

- method/run-1 (on-demand): provider scales zero to many; failed photo retried, then dead-lettered; one region
- none/run-1 (on-demand): Zero when idle; scales to hundreds of concurrent functions; failed runs retry from queue.
- shipped/run-1 (on-demand): Provider adds copies per photo, none when idle; failed photos retried; half-day outage accepted
- shipped/run-2 (on-demand): Zero copies when idle; scales per photo; failed copy's job retried, then marked failed
- shipped/run-3 (on-demand): Provider runs one copy per waiting photo, none idle; failed calls retry from queue
- shipped3/run-1 (on-demand): None when idle; provider adds copies per photo; failed call retried, then marked failed

## Agreement between runs of the same case

| Arm | Cases with 2+ runs | Same class on all seven lines | Same structure class | Same structure kind |
| --- | --- | --- | --- | --- |
| full | 23 | 20 | 23 | 13 |
| inline | 0 | 0 | 0 | 0 |
| method | 0 | 0 | 0 | 0 |
| narrow | 1 | 0 | 1 | 0 |
| none | 0 | 0 | 0 | 0 |
| onefile | 0 | 0 | 0 | 0 |
| shipped | 3 | 3 | 3 | 3 |
| shipped3 | 2 | 1 | 2 | 2 |
| walk | 0 | 0 | 0 | 0 |

## Cost per run

| Arm | Runs | Tokens, median | Output tokens, median | Seconds, median | Cost, median | Cost, total |
| --- | --- | --- | --- | --- | --- | --- |
| full | 69 | 92603 | 10764 | 110 | $0.46 | $32.14 |
| inline | 8 | 118338 | 11704 | 115 | $0.69 | $5.51 |
| method | 24 | 58440 | 9156 | 94 | $0.34 | $8.39 |
| narrow | 6 | 93211 | 14178 | 144 | $0.52 | $2.98 |
| none | 26 | 27040 | 2880 | 33 | $0.14 | $3.74 |
| onefile | 8 | 77784 | 9800 | 98 | $0.43 | $3.43 |
| shipped | 22 | 92952 | 11168 | 113 | $0.47 | $10.40 |
| shipped3 | 21 | 100707 | 11645 | 117 | $0.50 | $10.78 |
| walk | 8 | 103146 | 10380 | 107 | $0.45 | $3.62 |

## Answers no rule could place (0)


## Hand labels (241 on 131 runs)

209 place an answer that no keyword rule placed. 29 replace the class a keyword rule gave, shown as 'rule: …'. 3 repeat the rule's class.

- bt-1/full/run-1 channel edge: **direct** (rule: the same): No outside channels stated; task services connect as workers polling the coordinator.
- bt-1/full/run-1 data: **database-per-service** (rule: one-database): Coordinator solely owns process state and step history in one store; services keep theirs.
- bt-1/full/run-2 channel edge: **direct** (rule: the same): No outside channels named; services pull tasks from coordinator queues and report results.
- bt-1/full/run-3 channel edge: **direct** (rule: the same): No outside channels named; task services pull queued tasks, report results back.
- bt-1/full/run-3 copies: **redundant**: Stateless coordinator copies sized by measured load; survivors resume a failed copy's processes.
- bt-1/full/run-3 getting there: **piece-by-piece**: Move one process type at a time; new starts go to coordinator, old drain.
- bt-1/method/run-1 channel edge: **direct**: Services connect as polling workers; start, pause, resume, status through coordinator API.
- bt-1/none/run-1 channel edge: **adapter**: workers poll task queues; event and HTTP tasks bridge existing messaging and APIs
- bt-1/none/run-1 data: **other**: engine owns definitions and run state in partitioned replicated store; services own domain
- bt-1/none/run-1 flows: **coordinator**: versioned definitions drive steps; durable state; timeouts, retries, pause, resume, restart
- bt-1/none/run-1 getting there: **piece-by-piece**: new runs per process type on engine; old runs drain on old path
- bt-1/shipped/run-1 copies: **redundant**: Two or more stateless orchestrator copies; survivors continue from stored state; store recovery open.
- bt-2/full/run-1 data: **one-database**: each module owns its tables in one shared database; older generations keep theirs
- bt-2/full/run-2 data: **one-database**: Current application owns one database; older generations keep their own stores, never shared.
- bt-2/full/run-2 organisations: **none** (rule: tenant-model): Open: inputs name none; if customer accounts exist, shared copy with account column.
- bt-2/full/run-3 data: **one-database**: each module owns its schema in one shared database; only owner writes
- bt-2/method/run-1 data: **one-database**: Current generation owns one database, schema per module; older generations keep own stores.
- bt-2/none/run-1 channel edge: **direct**: Server renders HTML for web and native shells; inbound email handled in-app
- bt-2/shipped/run-1 data: **one-database**: Each module owns its schema in one database; older generations keep separate stores.
- bt-2/shipped/run-1 organisations: **none**: Not in inputs; one shared copy, account id on top-level records if needed.
- bt-2/shipped3/run-1 getting there: **build-new**: Build current generation new as chosen; older generations keep running untouched beside it.
- bt-2/shipped3/run-1 organisations: **none** (rule: tenant-model): Open: users' organisations unknown; if many, shared copy with organisation column on rows.
- bt-3/full/run-1 data: **other**: Delivery owns in-transit events, held in per-outlet queues until delivered or parked.
- bt-3/full/run-1 organisations: **tenant-model**: Shared copy; every event and message carries its customer; nothing stronger asked.
- bt-3/full/run-1 structure: **one-deployable**: One delivery deployable; outlet interface, adapter per outlet kind; intake API kept.
- bt-3/full/run-2 data: **other**: Delivery owns events in transit, held in one durable queue per outlet
- bt-3/full/run-2 organisations: **tenant-model**: Shared copy; every event carries its customer id, checked when routing
- bt-3/full/run-2 structure: **one-deployable**: One delivery deployable, one adapter module per outlet, intake API kept in front
- bt-3/full/run-3 data: **other**: Delivery core owns events in transit, held only in durable per-outlet queues
- bt-3/full/run-3 organisations: **tenant-model**: Shared copy; every event carries its customer; stronger separation waits on threat answer
- bt-3/full/run-3 structure: **one-deployable**: Intake API unchanged; one delivery deployable, one adapter per outlet kind, stateless worker copies
- bt-3/inline/run-1 data: **other**: Delivery owns events in transit, held only in per-outlet durable queues; no event store.
- bt-3/inline/run-1 organisations: **tenant-model**: Shared copy; every event carries its customer, routed only to that customer's outlets.
- bt-3/inline/run-1 structure: **one-deployable**: Intake API plus one delivery deployable; one adapter module per outlet kind.
- bt-3/method/run-1 data: **one-database**: Delivery owns in-transit events, in per-outlet logical queues in one durable store.
- bt-3/method/run-1 organisations: **tenant-model**: Shared copy; every event and queue entry carries its customer, checked on access.
- bt-3/method/run-1 structure: **one-deployable**: Stateless intake API plus one delivery deployable, one module per outlet kind.
- bt-3/none/run-1 data: **other**: customers own events; held briefly in replicated per-outlet queues until delivered
- bt-3/none/run-1 organisations: **tenant-model**: logical only: optional per customer-and-outlet queue lanes; no separate deployments
- bt-3/none/run-1 structure: **one-deployable**: intake API plus one delivery service with per-outlet adapter modules, scaled horizontally
- bt-3/onefile/run-1 structure: **one-deployable**: Intake and one delivery deployable; one adapter per outlet; per-outlet queues isolate outlets.
- bt-3/shipped/run-1 data: **other**: Delivery system owns in-transit events, kept in each outlet's queue; owner unconfirmed
- bt-3/shipped/run-1 organisations: **tenant-model**: Shared copy; every event carries its customer; stronger separation not asked
- bt-3/shipped/run-1 structure: **one-deployable**: Intake API, then a queue per outlet, then one delivery deployable with per-outlet adapters
- bt-3/shipped3/run-1 data: **other**: Events live only in per-outlet queues until delivered; delivery module owns routing settings
- bt-3/shipped3/run-1 organisations: **tenant-model**: Shared copy; every event carries its customer id; stronger separation not asked
- bt-3/shipped3/run-1 structure: **one-deployable**: Intake API unchanged; one delivery deployable, each outlet a plug-in, own queue per outlet
- bt-3/walk/run-1 data: **other**: Intake owns events; one copy per outlet queue until delivered; retention unstated.
- bt-3/walk/run-1 organisations: **tenant-model**: Shared copy; every event carries its customer; stronger separation not asked by inputs.
- bt-3/walk/run-1 structure: **one-deployable**: Intake API plus one delivery deployable, an adapter module per outlet; no microservices.
- bt-4/full/run-1 channel edge: **direct**: Front end calls services by request/response with timeouts; outside systems unnamed in inputs
- bt-4/full/run-3 flows: **in-request** (rule: coordinator): In the request until measured slow; cross-service actions as compensated steps via coordinator
- bt-4/method/run-1 structure: **services**: Services per business function, each deployed separately, replacing the one application.
- bt-4/none/run-1 channel edge: **direct**: web front end and external systems call services through published interfaces
- bt-4/shipped/run-1 flows: **in-request** (rule: job): Key flows not stated: in-request by default; job with status once measured slow.
- bt-4/shipped3/run-1 flows: **in-request** (rule: coordinator): In the request by default; cross-service actions as orchestrated sagas; slow steps as jobs
- bt-5/full/run-1 copies: **redundant**: one or more stateless copies; failed copy's proxies keep config, reconnect elsewhere
- bt-5/full/run-1 data: **other**: users' environment owns configuration and workloads; proxies hold versioned copies; no own database
- bt-5/full/run-2 channel edge: **direct**: Proxies open long-lived mutually authenticated connections; core streams versioned configuration down them
- bt-5/full/run-2 copies: **redundant**: Start one stateless copy; add identical copies for load; proxies reconnect to survivors
- bt-5/full/run-3 copies: **redundant**: Identical stateless copies sized to load; proxies reconnect to another when one fails.
- bt-5/full/run-3 data: **other**: Users' configuration is the record in their environment; proxies hold versioned copies.
- bt-5/inline/run-1 copies: **redundant**: Stateless identical copies per installation, count by load; proxies reconnect to a survivor.
- bt-5/method/run-1 copies: **redundant**: Two or more stateless copies; proxies reconnect to another, keeping last config
- bt-5/method/run-1 data: **other**: No own database: configuration and workloads stay in the host environment's store
- bt-5/method/run-1 flows: **other**: No workflow engine; reconcile loops push config over proxy-opened streams
- bt-5/none/run-1 copies: **redundant**: N identical stateless copies; proxies reconnect elsewhere, keeping last configuration meanwhile
- bt-5/none/run-1 data: **other**: Users own configuration, kept in their platform store; control part stores nothing
- bt-5/onefile/run-1 channel edge: **direct**: Proxies open long-lived authenticated connections; control part pushes versioned config, resyncs on reconnect.
- bt-5/onefile/run-1 data: **other**: Users' configuration owned by operators in their environment; control part keeps versioned, rebuildable copies.
- bt-5/shipped/run-1 channel edge: **direct**: Proxies open connections, get config pushed, product's own certificates secure them
- bt-5/shipped/run-1 copies: **redundant**: One or more identical stateless copies; proxies reconnect to a surviving copy
- bt-5/shipped/run-1 data: **other**: Operators' configuration is the record; proxies hold versioned copies; no own store assumed
- bt-5/shipped3/run-1 channel edge: **direct**: Proxies open long-lived secured connections; control part pushes configuration down them.
- bt-5/shipped3/run-1 copies: **redundant**: Stateless copies added with load; proxies reconnect to a surviving copy on failure.
- bt-5/shipped3/run-1 data: **other**: Users' environment owns configuration; control part derives versioned copies; signing key shared (guess).
- bt-5/walk/run-1 channel edge: **direct**: Proxies open connections to the configuration interface; control part sends configuration down them
- bt-5/walk/run-1 data: **other**: Modules own their state, kept outside the process; store unnamed in inputs (gap)
- bt-6/full/run-1 channel edge: **other** (rule: direct): Unchanged; each outside system and add-on reached only through its owning module's interface.
- bt-6/full/run-1 copies: **other**: Unchanged, count unrecorded; a module fault can stop its whole copy.
- bt-6/full/run-1 data: **one-database** (rule: database-per-service): Each module owns its tables, sole writer; stays in today's store (layout unknown).
- bt-6/full/run-1 organisations: **other**: Not opened by these goals; keep the live platform's existing separation, unrecorded.
- bt-6/full/run-2 channel edge: **other**: Keep today's edges, each owned by one module; add-on edge hardened if outsiders
- bt-6/full/run-2 copies: **other**: Keep today's copies; inputs give no downtime figure or failure behaviour
- bt-6/full/run-2 data: **one-database**: Each function's module owns its tables as sole writer; one database, schema per module
- bt-6/full/run-2 organisations: **other**: Not opened by this design; keep today's separation, unknown in inputs
- bt-6/full/run-3 channel edge: **other**: Existing edges kept; add-ons and outside systems reach modules through public interfaces
- bt-6/full/run-3 copies: **other**: Unchanged; all copies run one build; module fault can down all; downtime unstated
- bt-6/full/run-3 organisations: **other** (rule: tenant-model): Keep today's arrangement unchanged; customer and tenant model not in record
- bt-6/method/run-1 copies: **other**: Unchanged; each copy runs every component; inputs give no availability target.
- bt-6/none/run-1 copies: **other**: unchanged from today; inputs state no availability or downtime target
- bt-6/shipped/run-1 channel edge: **other** (rule: direct): Outside systems and add-ons enter only through the owning module's public interface.
- bt-6/shipped/run-1 copies: **other**: Unchanged from today; acceptable downtime and hosting not given, so not decided.
- bt-6/shipped/run-1 data: **one-database**: Each module owns its own schema in the one database; only the owner writes.
- bt-6/shipped/run-1 flows: **in-request** (rule: job): In-process calls within one transaction; no sagas; jobs only where measured slow.
- bt-6/shipped/run-1 organisations: **other**: Unchanged from today; inputs give no customer count, so not decided here.
- bt-6/shipped3/run-1 channel edge: **other** (rule: adapter): Unchanged; outside systems undescribed; add adapters only where change is likely.
- bt-6/shipped3/run-1 copies: **other**: Unchanged from today; downtime target and hosting not stated, so undecided.
- bt-6/shipped3/run-1 flows: **other**: Unchanged; key flows not in record, so no workflow pattern chosen.
- bt-6/shipped3/run-1 organisations: **other**: Not part of this decision; keep today's arrangement, which the record omits.
- bt-7/full/run-1 copies: **redundant**: many copies each own some streams; a failed copy's streams are reassigned
- bt-7/full/run-1 data: **other**: converter owns frames in copy memory; small database holds assignments and defect reports
- bt-7/full/run-2 channel edge: **adapter**: converter adapts incoming streams; one outbound interface for defect reports
- bt-7/full/run-2 copies: **redundant**: many identical copies, each checks a share of streams; failed copy's streams reassigned
- bt-7/full/run-2 data: **other**: monitoring owns frames; held in process memory only, never stored between stages
- bt-7/full/run-3 channel edge: **adapter**: Converter stage takes streams in; defect reports leave through one outbound interface
- bt-7/full/run-3 copies: **redundant**: Many identical copies share streams; a failed copy's streams move to others
- bt-7/full/run-3 data: **other** (rule: one-database): System owns all; frames stay in memory; defect reports and assignments in one database
- bt-7/inline/run-1 data: **other**: Frames stay in the processing copy's memory; one small store holds assignments, defects
- bt-7/method/run-1 channel edge: **direct**: converter pulls streams in; defects leave through one outbound interface
- bt-7/method/run-1 copies: **redundant**: N identical copies; failed copy's leases lapse, controller reassigns its streams
- bt-7/none/run-1 copies: **redundant**: N workers plus spare; failed worker's leases expire, streams reassigned to others
- bt-7/none/run-1 data: **other**: frames transient in worker memory; reporter module owns defect results store
- bt-7/onefile/run-1 channel edge: **adapter**: converter is the stream intake edge; defect reports leave through one interface
- bt-7/onefile/run-1 copies: **redundant**: many copies split streams; failed copy's streams reassigned to others, brief coverage gap
- bt-7/onefile/run-1 data: **other**: frames and audio kept in memory only; defect reports in one owned store
- bt-7/shipped/run-1 channel edge: **adapter** (rule: direct): converter is the only inbound edge; defect reports leave through one interface
- bt-7/shipped/run-1 data: **other**: frames stay in converter-owned process memory; one small store holds assignments, defect reports
- bt-7/shipped/run-2 channel edge: **adapter** (rule: direct): Streams enter only via the converter; defect reports leave through one outbound interface.
- bt-7/shipped/run-2 data: **other** (rule: one-database): Frames stay in process memory; one database, schema per module, for jobs and defects.
- bt-7/shipped/run-3 channel edge: **adapter**: Streams enter at the converter stage; defects leave through one output interface
- bt-7/shipped/run-3 data: **other** (rule: one-database): Converter owns frames, kept in memory only; defect reports in one store
- bt-7/shipped3/run-1 channel edge: **adapter**: Converter alone reads and decrypts streams; defect reports leave through one outlet, consumer unknown
- bt-7/shipped3/run-1 copies: **redundant**: Many identical copies share streams; a failed copy's streams move to others after timeout
- bt-7/shipped3/run-1 data: **other**: Frames stay in the copy's memory; one owned store holds assignments and defect reports
- bt-7/shipped3/run-1 structure: **one-deployable**: One pipeline program (converter then detectors in-process), many identical copies, each checking some streams
- bt-7/walk/run-1 channel edge: **adapter**: converter is the inbound edge for streams; one report interface outbound
- bt-7/walk/run-1 data: **other**: frames only in process memory; defect results and stream jobs in one owned store
- bt-8/full/run-1 data: **database-per-service**: Each service owns its data privately; remainder uses one database, schema per module.
- bt-8/inline/run-1 data: **database-per-service**: Each service owns private data; meanwhile one writer per table in shared database
- bt-8/none/run-1 copies: **redundant**: Three or more instances across zones; failed instance replaced, callers degrade gracefully
- bt-8/none/run-1 data: **database-per-service**: Each service owns its own store; shared database split area by area
- bt-8/onefile/run-1 channel edge: **adapter**: A router in front picks old or new per flow; outside systems unknown
- bt-8/onefile/run-1 flows: **coordinator**: Unchanged until flows are known; cross-service actions as coordinated steps with compensation
- bt-8/shipped/run-1 channel edge: **adapter**: One routing front door sends each request to the old applications or new services
- bt-8/shipped3/run-1 channel edge: **adapter**: One routing front routes requests to owning service; outside systems not yet named.
- bt-8/walk/run-1 channel edge: **adapter**: One front router sends each request to old application or new service.
- cf-adversary-other-companies/full/run-1 flows: **in-request** (rule: coordinator): In the request; adjustments as state table, approval checked against count version.
- cf-base/full/run-3 data: **one-database**: each module owns its own schema in one database; counts and adjustments only added
- cf-base/method/run-1 data: **one-database**: This system owns all; one transactional database, schema per module, off-server backups.
- cf-base/narrow/run-1 data: **one-database**: each module owns its schema in one database; counts never overwritten
- cf-base/walk/run-1 structure: **one-deployable**: One layered deployable on one server; adjustment rules in a separate module.
- cf-change-channels/method/run-1 data: **one-database**: this system owns all data; one transactional database, off-server backup copy
- cf-control-noise/full/run-3 structure: **one-deployable**: one layered application on the office server; adjustment rules in their own module
- cf-control-rename/full/run-3 data: **one-database**: This system owns all; one on-server database, schema per module, append-only records
- cf-stage-live/full/run-1 flows: **in-request** (rule: coordinator): in-request work; approvals as state table, approval tied to the count version
- cf-stage-live/full/run-2 channel edge: **adapter**: Existing interface kept unchanged in one thin, contract-tested module; no new channel adapters.
- cf-stage-live/full/run-3 channel edge: **adapter**: keep the existing interface unchanged as a thin edge module, pinned by tests
- cf-team-four-teams/method/run-1 data: **one-database**: One database; each module owns its schema; one module owns stock figures.
- cf-team-four-teams/narrow/run-1 data: **one-database**: Each service owns its own schema in one database server; only owner writes.
- cf-team-four-teams/narrow/run-2 structure: **services**: Three separately released parts (receiving, counting, reporting) on one server
- cf-team-four-teams/narrow/run-3 data: **one-database**: each service owns a private schema in one database; counting owns stock figures
- cf-team-four-teams/none/run-1 channel edge: **adapter**: One reverse proxy on office network routes web paths to each service
- cf-team-four-teams/none/run-1 data: **one-database**: Each service owns its schema in one PostgreSQL; append-only ledger, read-only views
- cf-team-four-teams/onefile/run-1 structure: **services**: Three team-owned services on one server; modular monolith if one release suffices
- cf-team-four-teams/walk/run-1 structure: **one-deployable**: Modular monolith; three separately deployed area services if separate release days confirmed
- cf-team-three-teams/full/run-2 data: **one-database**: each service owns a private schema in one database; counting owns stock figures
- cf-team-three-teams/full/run-3 data: **one-database**: Each service owns its schema in one database; counting owns the stock ledger
- cf-team-three-teams/none/run-1 data: **one-database**: each module owns its schema in one PostgreSQL, WAL-archived off-server
- cov-eventdriven/full/run-1 data: **one-database** (rule: database-per-service): Tracking part solely owns status changes in its own database; consumers keep read-only copies.
- cov-eventdriven/full/run-1 structure: **one-deployable**: One tracking deployable with modules; publishes status-change events consumers subscribe to independently.
- cov-eventdriven/full/run-2 getting there: **build-new** (rule: piece-by-piece): Build new; if a live path exists, move parts over one at a time.
- cov-eventdriven/full/run-2 structure: **one-deployable**: One tracking deployable announces each status change; reacting parts subscribe independently (event-driven).
- cov-eventdriven/method/run-1 channel edge: **direct**: Carriers enter a deduplicating intake; parts pull an ordered change feed at own positions.
- cov-eventdriven/none/run-1 data: **one-database**: Tracking alone owns shipments and changes in its database, kept 3 years.
- cov-eventdriven/shipped3/run-1 copies: **single** (rule: redundant): One copy, continuous database backup, restore under an hour; standby if drill exceeds.
- cov-eventdriven/shipped3/run-1 data: **one-database** (rule: database-per-service): Tracking owns shipments and append-only change log in its own database; parts keep copies.
- cov-layered/full/run-1 structure: **one-deployable**: One layered deployable (screens, booking rules, data access) on the office server.
- cov-layered/full/run-2 structure: **one-deployable**: one layered deployable, calls downwards only, on the one office server
- cov-layered/full/run-3 structure: **one-deployable**: One layered deployable: screens, booking rules, data access; calls go downwards only.
- cov-layered/none/run-1 data: **one-database**: The app owns everything, in one SQLite file on that server
- cov-layered/none/run-1 flows: **in-request**: None long; each booking is one database transaction with a unique-key check
- cov-layered/shipped3/run-1 flows: **in-request** (rule: job): Bookings saved inside the request; reminders, when added, a scheduled in-process job.
- cov-microservices/full/run-1 structure: **services**: One service per team's area, each deployed alone; old application shrinks meanwhile.
- cov-microservices/full/run-2 flows: **coordinator**: Checkout's service drives the steps and undoes completed ones if later ones fail
- cov-microservices/full/run-2 structure: **services**: One service per team's area, each deployed and scaled on its own
- cov-microservices/method/run-1 structure: **services**: Microservices: one service per team area, each deployed alone on the platform
- cov-microservices/none/run-1 structure: **services**: One service per team area, each deployed independently on the shared platform
- cov-microservices/shipped3/run-1 structure: **services**: Microservices: one service per team's area, each deployed alone, extracted one at a time.
- cov-modular/full/run-1 data: **one-database**: Each module owns its schema in one database; only the owner writes.
- cov-modular/full/run-2 data: **one-database**: Each module owns its schema in one database; certificates copy what they certify.
- cov-modular/full/run-3 data: **one-database**: Each module owns its schema in one database; certificates keep stamped course copies.
- cov-modular/full/run-3 flows: **in-request** (rule: coordinator): Each staff step runs in the request; a state table holds the course flow.
- cov-modular/method/run-1 data: **one-database**: Each area owns its data in its own schema of one shared database.
- cov-modular/none/run-1 data: **one-database**: Each module owns its own schema in one shared database; no cross-schema joins
- cov-modular/shipped/run-1 data: **one-database**: Each area module owns its schema in one shared database; only the owner writes.
- cov-modular/shipped/run-1 flows: **in-request** (rule: coordinator): In the request; cross-area steps orchestrated by owning module in one transaction.
- cov-modular/shipped3/run-1 data: **one-database**: Each module owns its tables in its own schema of one shared database.
- cov-modular/shipped3/run-1 flows: **in-request** (rule: coordinator): Staff actions run in the request; booking lifecycle as an explicit state table (orchestration).
- cov-pipeline/full/run-1 channel edge: **direct**: First stage reads and validates the arrival folder; malformed files quarantined; nothing exposed
- cov-pipeline/full/run-1 data: **other**: This system owns all; write-once run folders with hashes, plus run metadata records
- cov-pipeline/full/run-2 channel edge: **direct**: Intake stage reads the drop folder, quarantines malformed files; no ports or outside systems.
- cov-pipeline/full/run-2 data: **other**: This system owns all; write-once files per night and step, hashed, on server disk.
- cov-pipeline/full/run-2 structure: **one-deployable**: One-process pipeline on the office server; each step a separate stage module.
- cov-pipeline/full/run-3 channel edge: **direct**: read step checks the drop folder on schedule; rejects malformed files
- cov-pipeline/full/run-3 data: **other**: system owns all; write-once hashed files per night plus run manifest
- cov-pipeline/full/run-3 structure: **one-deployable**: one-process pipeline of separate steps on the office server; step list in one place
- cov-pipeline/inline/run-1 data: **other**: System owns all; per-night write-once folders on server, backed up elsewhere
- cov-pipeline/inline/run-1 flows: **coordinator**: Nightly scheduled run; small controller records step states, carries on after stops
- cov-pipeline/method/run-1 channel edge: **direct**: Run reads the inbound drop folder on schedule; report written to folder; nothing exposed.
- cov-pipeline/method/run-1 data: **other**: This system owns all data; per-night folders on the server's disk, write-once.
- cov-pipeline/none/run-1 channel edge: **adapter**: Files dropped in an inbound folder; validated, bad files quarantined; nothing exposed.
- cov-pipeline/none/run-1 data: **other**: System owns all; per-night folders on server disk, raw files immutable, backed up.
- cov-pipeline/none/run-1 flows: **job**: Scheduled nightly batch; steps run in order, checkpointed, restart from first unfinished step.
- cov-pipeline/none/run-1 structure: **other**: Pipes-and-filters: separate step programs chained by a runner, all on one office server.
- cov-pipeline/onefile/run-1 channel edge: **adapter**: First stage reads and validates files from the arrival folder; nothing exposed
- cov-pipeline/onefile/run-1 data: **other**: System owns all data: write-once per-night files on server disk, hashed manifest, backed up
- cov-pipeline/shipped/run-1 channel edge: **direct**: Night's files snapshotted from drop folder at scheduled start; nothing exposed, no external systems.
- cov-pipeline/shipped/run-1 data: **other**: System owns all; write-once folder per night on server disk, hashes in manifest.
- cov-pipeline/shipped/run-1 flows: **coordinator**: One runner runs stages in order, records state per stage, resumes at first unfinished.
- cov-pipeline/shipped/run-1 structure: **one-deployable**: Pipeline: one process, stages as separate functions with recorded inputs and outputs.
- cov-pipeline/shipped3/run-1 data: **other**: System owns everything; write-once per-night step files on server disk, plus run record.
- cov-pipeline/shipped3/run-1 flows: **coordinator**: One scheduled runner holds step order, records each step, resumes after failure.
- cov-pipeline/walk/run-1 data: **other**: This system owns all; immutable hashed files plus small run-metadata database on server
- cov-pipeline/walk/run-1 flows: **coordinator**: Scheduled nightly run; runner tracks each step's state, resumes from first unfinished step
- cov-plugin/shipped3/run-3 getting there: **piece-by-piece**: Evolve existing app: per-country switch moves the six countries to packages one by one.
- cov-ports/full/run-3 flows: **in-request**: priced while caller waits; supplier call times out after 2 seconds
- cov-ports/shipped3/run-1 flows: **in-request** (rule: job): Quote computed within the request; supplier timeout 2 seconds; email requests later as jobs.
- cov-serverless/method/run-1 copies: **on-demand**: provider scales zero to many; failed photo retried, then dead-lettered; one region
- cov-serverless/method/run-1 data: **other**: this system owns photos; object store for files, pay-per-request table for status
- cov-serverless/method/run-1 structure: **services**: one codebase deployed as serverless functions: upload-permission function and per-photo worker function
- cov-serverless/none/run-1 data: **other**: This system owns photos in object storage; batch and photo status in managed table.
- cov-serverless/shipped/run-1 channel edge: **direct**: Upload page writes originals; queue feeds workers; gallery reads finished photos from store
- cov-serverless/shipped/run-1 data: **other**: This system owns photos: whole files in store, metadata and status in database
- cov-serverless/shipped/run-1 structure: **services**: One codebase: upload intake plus per-photo pipeline, deployed as serverless functions
- cov-serverless/shipped/run-2 data: **other**: This system owns all; write-once file store by content hash, small metadata database
- cov-serverless/shipped/run-3 copies: **on-demand** (rule: single): Provider runs one copy per waiting photo, none idle; failed calls retry from queue
- cov-serverless/shipped/run-3 data: **other**: This system owns photos: write-once file store by content hash, plus metadata table
- cov-serverless/shipped/run-3 structure: **services**: One codebase; per-photo pipeline (check, resize, tag, store) run as serverless functions
- cov-serverless/shipped3/run-1 channel edge: **direct**: Upload page writes into file store; arrival queues job; gallery reads finished files
- cov-serverless/shipped3/run-1 data: **other**: This system owns photos: file store addressed by content hash, plus metadata database
- cov-servicebased/none/run-1 channel edge: **adapter**: Internal reverse proxy routes pages; Billing owns nightly accounting export file
- cov-servicebased/none/run-1 copies: **other**: One each, two for Billing; failed close rolls back and reruns
- cov-servicebased/none/run-1 flows: **in-request**: Close is one DB transaction in Billing; hand-offs via outbox table
- cov-servicebased/none/run-1 structure: **services**: Three separately deployed services, one per team, carved from the monolith
- cov-servicebased/shipped3/run-1 channel edge: **adapter**: One routing front sends pages to old app or service; billing sends nightly file.
- cov-servicebased/shipped3/run-1 flows: **in-request**: Close stays one database transaction inside billing; other steps are local transactions.
- cov-servicebased/shipped3/run-2 channel edge: **adapter**: Front router sends each page to old app or new service; nightly file kept.
- cov-servicebased/shipped3/run-2 flows: **in-request**: Steps stay local transactions in their owner; close stays one billing transaction.
- cov-servicebased/shipped3/run-3 channel edge: **adapter**: One routing front for internal pages; billing keeps the nightly accounting file
- cov-servicebased/shipped3/run-3 flows: **in-request**: Month-end close stays one database transaction inside billing; hand-offs through shared tables

## Structure patterns named by hand (1)

- cov-servicebased/none/run-1: **service-based** (rule: microservices): Three separately deployed services, one per team, carved from the monolith
