# Patterns: how the system is split and deployed

Read `../pattern-selection.md` first. Each entry gives the shape, the inputs it fits, what it costs, how it usually fails, and the smallest version. Ordered from fewest moving parts to most.

Contents: layered single deployable · modular monolith · ports and adapters · plug-in core · pipeline · service-based · microservices · event-driven

## Layered single deployable

- **Shape:** one deployable, split by technical layer: presentation, business logic, data access.
- **Fits when:** one small team; one business area; the product is young and its boundaries are not yet known.
- **Costs:** every feature touches every layer; nothing stops one business area from reaching into another.
- **Goes wrong when:** the product grows several business areas. A change in one breaks another, and no boundary says where to cut.
- **Start with:** three layers and a rule that calls go downwards only.

## Modular monolith

- **Shape:** one deployable, split into modules by business capability. Each module owns its data and exposes a small interface; a check in the build stops other access.
- **Fits when:** one team, or a few that release together; several business areas that change at different speeds; the product is not live or is early, so boundaries may still move; operations must stay simple (one server, one person on call).
- **Costs:** one release train; one module's load or fault can take the others down; the boundaries hold only while something enforces them.
- **Goes wrong when:** boundaries are by convention only and erode; or two teams need to release on different days.
- **Start with:** two or three modules along the clearest ownership lines, one database with a schema per module, and an import rule in CI.

## Ports and adapters

- **Shape:** a core that holds the rules and knows nothing of the outside; adapters on the edge translate each channel, store or outside system. Also called hexagonal.
- **Fits when:** the inputs list a likely change of channel, supplier or storage; the core rules must be tested without the outside; an outside system's terms must not leak in.
- **Costs:** an interface and a translation for every edge, including the ones that never change.
- **Goes wrong when:** every dependency gets a port "in case". The inputs name which edges are likely to change: only those earn one.
- **Start with:** one port for the edge the inputs call likely to change.

## Plug-in core

- **Shape:** a small stable core and independent plug-ins that add behaviour through a fixed contract. Also called microkernel.
- **Fits when:** the product is one core flow with many variants: per customer, per format, per rule set; variants are added often and by different people.
- **Costs:** the plug-in contract is hard to change once plug-ins exist; behaviour that spans plug-ins has no home.
- **Goes wrong when:** plug-ins start to depend on each other, or the "core" keeps growing variant-specific branches.
- **Start with:** the core plus two real variants as plug-ins, so the contract is shaped by more than one case.

## Pipeline

- **Shape:** a fixed chain of stages; each takes the previous stage's output and produces the next input. Also called pipes and filters.
- **Fits when:** the work is a one-way transformation: parse, enrich, check, render; each stage's output is worth keeping and inspecting; re-running from a stage must give the same result.
- **Costs:** poor fit for interactive back-and-forth; a change to an early format ripples down.
- **Goes wrong when:** stages reach back into earlier state, or share a mutable store, and the chain stops being re-runnable.
- **Start with:** stages as plain functions with a recorded input and output, in one process.

## Service-based

- **Shape:** a handful of coarse services, each a business area, deployed separately; often still one database with clear table ownership.
- **Fits when:** two to four teams that need separate release days; one area has a different load or uptime need; a modular monolith's boundaries are already proven.
- **Costs:** network calls between areas; a deployment pipeline, monitoring and on-call per service; a shared database still couples releases.
- **Goes wrong when:** it is chosen before the boundaries are known. A wrong boundary across a network is far more expensive to move than one inside a process.
- **Start with:** split off the one area whose load, release rhythm or team differs most.

## Microservices

- **Shape:** many small services, each with its own data store, deployed and scaled alone; they talk through APIs and events.
- **Fits when:** many teams must release independently, daily; parts differ sharply in scale or uptime; the organisation already runs automated deployment, tracing and on-call for many services.
- **Costs:** distributed transactions, eventual consistency, versioned contracts, and a platform to run it all. The largest operating cost in this file.
- **Goes wrong when:** the team is small, the product is not live, or the boundaries are guesses. The result is a distributed monolith: all the cost, none of the independence.
- **Start with:** nothing smaller has this shape. Reach it from service-based, one proven boundary at a time.

## Event-driven

- **Shape:** parts publish events about what happened; other parts subscribe and react. No part calls another directly for these flows.
- **Fits when:** several parts must react to the same fact; producers should not know their consumers; consumers may be slow or offline for a while.
- **Costs:** the flow is not visible in any one place; ordering, duplicates and replays must be handled; debugging needs tracing.
- **Goes wrong when:** it carries request-and-answer flows, or a decision that needs fresh data. An event is a fact about the past, not a question.
- **Start with:** one event for one fact with at least two real consumers, alongside direct calls for everything else.
