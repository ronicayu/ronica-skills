# Patterns: who owns the data and how consistent it is

Read `../pattern-selection.md` first. The inputs page's data table (one owner per kind of data, who may see it, how long it is kept) decides most of this file.

Contents: one database with owned schemas · shared database between systems · database per service · system of record with versioned copies · separate read model · event log as the source of truth · artefact store with a metadata database · cache or read replica

## One database with owned schemas

- **Shape:** one database; each module owns its tables and is the only writer. Others read through the owner's interface.
- **Fits when:** one deployable or a few that release together; transactions span business areas; the team is small.
- **Costs:** one store to scale and to keep up; a schema change can still break a reader that bypassed the interface.
- **Goes wrong when:** "everyone can query everything" creeps in, and no table has one writer any more.
- **Start with:** a schema per module and a rule that only the owner writes.

## Shared database between systems

- **Shape:** two separately built systems read and write the same tables.
- **Fits when:** rarely by choice. It is acceptable for two parts owned by one team that always release together.
- **Costs:** the schema becomes a contract nobody versioned; neither system can change it alone; two writers to one record.
- **Goes wrong when:** the systems have different teams or release days. Every change needs both, and data ownership is disputed.
- **Start with:** if it already exists, name one writer per table first. That is the cheapest step out.

## Database per service

- **Shape:** each service has a private store. Other services get its data only through its API or its events.
- **Fits when:** services are deployed and scaled independently; teams must change their schema without asking.
- **Costs:** no transaction across services; reports that join across services need a separate copy; consistency becomes eventual.
- **Goes wrong when:** a business rule must hold across two services at once, and no saga or reservation was designed for it.
- **Start with:** only together with a real service split. It has no value inside one deployable.

## System of record with versioned copies

- **Shape:** each kind of data has one owner that may change it. Other parts hold copies stamped with the owner's version, and never edit them.
- **Fits when:** two parts both need the data, but only one understands it; the inputs say "one owner per kind of data"; people must be sure they all look at the same version.
- **Costs:** copies lag; every consumer must carry and check the version; a change means a new version, not an edit.
- **Goes wrong when:** a consumer edits its copy, or acts on a copy without checking that its version is current.
- **Start with:** a version stamp on what the owner hands out, and one check at the point where a person decides on it.

## Separate read model

- **Shape:** writes go to one model shaped for rules; reads come from another shaped for queries, fed from the first. Also called CQRS.
- **Fits when:** reads and writes differ sharply in shape or volume; a read view must combine data from several owners; a mirror must stay read-only.
- **Costs:** two models to keep in step; the read side lags; more code for the same data.
- **Goes wrong when:** it is applied to simple create-and-edit screens, or a decision is made on the lagging read side.
- **Start with:** one read-only view or mirror built from the owner's data, for the one screen that needs it.

## Event log as the source of truth

- **Shape:** every change is stored as an appended event; current state is computed by replaying them. Also called event sourcing.
- **Fits when:** the inputs demand a full history that can be replayed or audited; "what did we know at that time" is a real question; state is naturally a sequence of decisions.
- **Costs:** every reader needs a replay or a derived view; changing an event's shape is hard; simple queries get harder.
- **Goes wrong when:** it is chosen for tamper-evidence against an attacker the inputs do not name, or for data that is simply edited in place. An ordinary audit table answers "who changed what, when" at a fraction of the cost.
- **Start with:** an append-only audit record beside ordinary state. Move to replay only where state must be rebuilt from history.

## Artefact store with a metadata database

- **Shape:** files and generated outputs are stored whole, addressed by their content hash, and never changed; a database holds what each one is, which version, and who may see it.
- **Fits when:** the system takes in documents and produces drawings, reports or bundles; outputs must be reproducible from named inputs; "which exact file did they confirm" matters.
- **Costs:** two stores to back up together; unused artefacts need a clean-up rule; large files need size limits.
- **Goes wrong when:** meaning is put in file paths or names, or a file is overwritten in place.
- **Start with:** a hash and a version on every stored file, and the hash shown wherever a person confirms something.

## Cache or read replica

- **Shape:** a faster or separate copy serves reads; the primary store stays the only writer.
- **Fits when:** a measured read load or latency target that the primary cannot meet.
- **Costs:** stale reads; invalidation rules; one more thing to run.
- **Goes wrong when:** it is added before a measurement, or a guard such as "may I approve this" reads the stale copy.
- **Start with:** nothing, until a number in the inputs asks for it.
