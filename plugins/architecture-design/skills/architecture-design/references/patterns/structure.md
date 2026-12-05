# Patterns: how the system is split and deployed

Read `../pattern-selection.md` first. Each entry gives the shape, the inputs it fits, what it costs, how it usually fails, and the smallest version. Ordered from fewest moving parts to most.

Contents: layered single deployable · modular monolith · ports and adapters · plug-in core · pipeline · service-based · microservices · event-driven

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

## Plug-in core

- **Shape:** a small core that holds the general flow, and independent plug-ins that add features or variants through a contract the core defines. Also called microkernel.
- **Fits when:** the system is a product, or is released like one, and gains features over time that not every user gets; one core flow has variants, such as rules that differ by region, that are added, removed and changed with little effect on the core; people outside the core team write the additions, without the core's source code.
- **Costs:** the contract needs careful design, governance and a versioning scheme from the start; once others build on it, it must keep working for them, and keeping old plug-ins working while the core changes is costly; a faulty plug-in can damage the whole product, so the core has to guard against it.
- **Goes wrong when:** plug-ins get access to the core's internals, so the core can no longer change freely; variants are built into the core, so their authors wait for the core's release, their faults become its faults, and the core keeps growing; plug-ins require each other in particular versions, and a set from unrelated authors has likely never been tested together.
- **Start with:** one extension point for a variant that already exists more than once, used first by the core team's own plug-ins. Open the contract to others only after it has survived a change.

## Pipeline

- **Shape:** a fixed chain of stages; each takes the previous stage's output and produces the next input. Also called pipes and filters.
- **Fits when:** the work is a one-way transformation that splits into steps, each with its own task and a defined input and output.
- **Costs:** poor fit for interactive work.
- **Start with:** stages as plain functions with a recorded input and output, in one process.

## Service-based

- **Shape:** a small number of coarse services, around ten rather than hundreds, each a business area, deployed separately; they may keep one shared database.
- **Fits when:** a single deployable is being split, and a full move to small services is too much change at once, or its database cannot be split; the data is still joined across the areas, and a shared database keeps it consistent; boundaries are still settling, and coarse services need less reworking between services.
- **Costs:** calls between services cross the network and each adds delay, though there are fewer than between small services; a coarse service is harder to develop and test than a small one, and its release needs more planning; a shared database couples the services through its schema, so schema changes must be coordinated across them, and one service's long operations slow the others.
- **Goes wrong when:** with many services on the shared database, it becomes a bottleneck, and a fault in it can bring down every service that uses it; services write each other's tables, or read them without the owner knowing, so no service can change its own safely.
- **Start with:** the one business area whose releases are held up most, split off as its own service on the same database. Give each service its own tables and let no service write another's.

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
