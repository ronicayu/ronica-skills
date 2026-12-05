# Patterns: how the system is split and deployed

Read `../pattern-selection.md` first. Each entry gives the shape, the inputs it fits, what it costs, how it usually fails, and the smallest version. Ordered from fewest moving parts to most.

Contents: layered single deployable · modular monolith · ports and adapters · pipeline · microservices · event-driven

## Layered single deployable

- **Shape:** one deployable, split by technical layer: presentation, business logic, data access.
- **Fits when:** the system is small; the product is young and its architectural requirements are still evolving.
- **Costs:** a change often spans several layers; the layers set no boundary between business areas, so little stops one area from calling into another.
- **Goes wrong when:** the product grows several business areas. A change in one breaks another, and no boundary says where to cut.
- **Start with:** three layers and a rule that calls go downwards only.

## Modular monolith

- **Shape:** one deployable, split into modules by business capability. Each module owns its data and exposes a small interface; a check in the build stops other access.
- **Fits when:** several business areas in one product; the boundaries between them may still move; operations must stay simple: one deployable, one deployment pipeline.
- **Costs:** everything is released at once; a fault in one module can take the others down; the boundaries hold only while something enforces them.
- **Goes wrong when:** boundaries are by convention only and erode; or teams need to deploy independently of each other.
- **Start with:** two or three modules along the clearest ownership lines, one database with a schema per module, and an import rule in CI.

## Ports and adapters

- **Shape:** a core that holds the rules and knows nothing of the outside; adapters on the edge translate each channel, store or outside system. Also called hexagonal.
- **Fits when:** the inputs list a likely change of channel, supplier or storage; the core rules must be tested without the outside; an outside system's terms must not leak in.
- **Costs:** adapter code for every edge; where an edge never changes, it is one more layer to maintain.
- **Goes wrong when:** edges get adapters for changes nobody expects. Only an edge with several inputs or outputs, or one likely to change, earns one.
- **Start with:** one port for the edge the inputs call likely to change.

## Pipeline

- **Shape:** a fixed chain of stages; each takes the previous stage's output and produces the next input. Also called pipes and filters.
- **Fits when:** the work is a one-way transformation that splits into steps, each with its own task and a defined input and output.
- **Costs:** poor fit for interactive work.
- **Start with:** stages as plain functions with a recorded input and output, in one process.

## Microservices

- **Shape:** many small services, each with its own data store, deployed and scaled alone; they talk through APIs and events.
- **Fits when:** many teams must deploy independently; parts differ in scale, or one part's failure must not take down the rest; the organisation already provisions, deploys and monitors services automatically and can trace a request across them.
- **Costs:** remote calls that are slow and can fail; eventual consistency in place of transactions across services; a change to one service can break its consumers; automated deployment, monitoring and failure handling for every service.
- **Goes wrong when:** the team is small, the product is new, or the boundaries are guesses. The result can be a distributed monolith: services that must be deployed together.
- **Start with:** nothing smaller has this shape. Reach it from one deployable, by splitting off one proven boundary at a time.

## Event-driven

- **Shape:** parts publish events about what happened; other parts subscribe and react. No part calls another directly for these flows.
- **Fits when:** several parts must react to the same fact; producers should not know their consumers; consumers may be slow or offline for a while.
- **Costs:** the flow is not visible in any one place; ordering, duplicates and replays must be handled; debugging needs tracing.
- **Goes wrong when:** it carries request-and-answer flows, or commands styled as events, or a transaction that needs every part to agree on current state.
- **Start with:** one event for one fact with at least two real consumers, alongside direct calls for everything else.
