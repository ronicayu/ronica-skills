# Patterns: who owns the data and how consistent it is

Read `../pattern-selection.md` first. The inputs page's data table (one owner per kind of data, who may see it, how long it is kept) decides most of this file.

Contents: one database with owned schemas · shared database between systems · database per service · system of record with versioned copies · CQRS · event sourcing · artefact store with a metadata database · cache or read replica

## One database with owned schemas

- **Shape:** one database; each module owns its tables and is the only writer. Others read through the owner's interface.
- **Fits when:** one deployable; an operation that spans business areas should commit as one transaction.
- **Costs:** one store must meet every module's storage and load needs; a reader that bypassed the owner's interface breaks when the owner changes its schema.
- **Goes wrong when:** "everyone can query everything" creeps in, and no table has one writer any more.
- **Start with:** a schema per module and a rule that only the owner writes.

## Shared database between systems

- **Shape:** two separately built systems read and write the same tables. A few coarse services that keep one database on purpose are Service-based, in `structure.md`: rule 4 in `combinations.md` says what that needs.
- **Fits when:** rarely by choice. It is kept where it already exists and splitting the data is too costly for now; it keeps plain transactions and one database to run.
- **Costs:** the schema becomes the coupling point between the systems; neither system can change it alone, and every change must stay compatible with the other system's current and previous versions; tables that both systems write to.
- **Goes wrong when:** the systems have different teams or release separately. Every schema change must then be agreed with the other side.
- **Start with:** if it already exists, name one writer per table first. That is the cheapest step out.

## Database per service

- **Shape:** each service has a private store. Other services get its data only through its API or its events.
- **Fits when:** services are deployed and scaled independently; teams must change their schema without asking.
- **Costs:** no transaction across services; reports that join across services need a composed query or a separate copy; consistency becomes eventual.
- **Goes wrong when:** a business rule must hold across two services at once, and no saga was designed for it.
- **Start with:** only together with a real service split. It has no value inside one deployable.

## System of record with versioned copies

- **Shape:** each kind of data has one owner that may change it. Other parts hold copies stamped with the owner's version, and never edit them.
- **Fits when:** several parts need the same data, and one part owns it and is the only one that changes it; people must be able to name the exact version they looked at.
- **Costs:** copies lag behind the owner; a change means a new version, not an edit.
- **Goes wrong when:** a consumer edits its copy, or acts on a copy as if it were current.
- **Start with:** a version stamp on what the owner hands out, and one check at the point where a person decides on it.

## CQRS

- **Shape:** writes go to one model shaped for rules; reads come from another shaped for queries, fed from the first.
- **Fits when:** reads and writes differ sharply in shape or volume; a read view must combine data from several owners.
- **Costs:** two models to keep in step; the read side lags; more code for the same data.
- **Goes wrong when:** it is applied to simple create-and-edit screens, or a decision is made on the lagging read side.
- **Start with:** one read-only view or mirror built from the owner's data, for the one screen that needs it.

## Event sourcing

- **Shape:** every change is stored as an appended event; current state is computed by replaying them.
- **Fits when:** the inputs demand a full history that can be replayed or audited; "what did we know at that time" is a real question; the domain is driven by processes rather than by records.
- **Costs:** every reader needs a replay or a derived view; changing an event's shape is hard; simple queries get harder.
- **Goes wrong when:** it is chosen for data that is simply edited in place, with no need for replay or past states. Ordinary logging answers "who changed what, when" without the event interface.
- **Start with:** an append-only audit record beside ordinary state. Move to replay only where state must be rebuilt from history.

## Artefact store with a metadata database

- **Shape:** files and generated outputs are stored whole, addressed by their content hash, and never changed; a separate database holds what each one is.
- **Fits when:** the system stores files, or produces outputs that must be reused or reproduced from declared inputs; a reader must be able to check that a file is the exact one referred to.
- **Costs:** two stores to run; content that nothing refers to any more needs a clean-up rule.
- **Goes wrong when:** a stored file is changed in place, or is referred to by a name whose content can change.
- **Start with:** a hash and a version on every stored file, and the hash shown wherever a person confirms something.

## Cache or read replica

- **Shape:** a faster or separate copy serves reads; the primary store stays the only writer.
- **Fits when:** the primary cannot carry the read load, and the data is read often, changes rarely and may be slightly stale.
- **Costs:** stale reads; invalidation and expiry rules.
- **Goes wrong when:** a read that must see the latest write, such as a check right after a change, is served from the stale copy.
- **Start with:** nothing, until a number in the inputs asks for it.
