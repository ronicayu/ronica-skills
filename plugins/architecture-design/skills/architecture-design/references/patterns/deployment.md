# Patterns: how many copies run, for whom

Read `../pattern-selection.md` first. The inputs that decide here are the acceptable downtime, who operates the system, the number of organisations that use it, and who it must defend against.

Contents: single node · standby copy · several stateless copies · several regions · installed at the customer · one copy per organisation · shared copy, tenant column · shared application, separate data

## Single node

- **Shape:** everything runs on one machine: the application, its database, its workers.
- **Fits when:** the inputs accept hours of downtime; one person looks after it; users number in the tens; load is small.
- **Costs:** a hardware fault or an upgrade is an outage; restore depends on backups that must be tested.
- **Goes wrong when:** backups are never restored in practice, so the first real restore is also the first test.
- **Start with:** this, a nightly backup, and one restore drill.

## Standby copy

- **Shape:** a second copy is kept up to date and takes over when the first fails.
- **Fits when:** the inputs put a limit on downtime in minutes, not hours, and name who is paged.
- **Costs:** replication to watch; a failover that must be rehearsed; twice the machines.
- **Goes wrong when:** failover is manual and nobody has done it, or the standby silently fell behind.
- **Start with:** a tested restore that meets the stated limit. Add the standby when a restore cannot.

## Several stateless copies

- **Shape:** identical copies of the application run behind a balancer; all state is in the database or another store.
- **Fits when:** a measured load one copy cannot carry, or upgrades must happen without an outage.
- **Costs:** nothing may be kept in a process's memory or on its disk; sessions and jobs need a shared home.
- **Goes wrong when:** it is added for scale the inputs do not show. The database is usually the real limit.
- **Start with:** keep state out of the process from the beginning. That costs little, and it leaves this option open.

## Several regions

- **Shape:** copies run in more than one geographic region.
- **Fits when:** a contract or law requires data to stay in a region, or the inputs demand survival of a whole region's outage.
- **Costs:** the highest in this file: data replication across distance, conflict rules, and a team that can operate it.
- **Goes wrong when:** it is designed in for an availability figure nobody asked for.
- **Start with:** nothing, unless the inputs name the law, the contract or the figure.

## Installed at the customer

- **Shape:** each customer runs their own copy on their own machines.
- **Fits when:** the data may not leave the customer's site; the customer has people to run software; network access is limited.
- **Costs:** many versions in the field; upgrades and support at a distance; no shared telemetry.
- **Goes wrong when:** customers lack the people to operate it, and every fault becomes a site visit.
- **Start with:** one package, one upgrade path, and a way to collect a diagnostic bundle.

## One copy per organisation

- **Shape:** each organisation gets its own running copy and its own database.
- **Fits when:** few organisations; strong separation is demanded by contract; organisations differ in version or configuration.
- **Costs:** cost and effort grow with each organisation; upgrades run many times.
- **Goes wrong when:** the number of organisations grows past what can be upgraded by hand.
- **Start with:** automation that creates and upgrades a copy, before the second organisation arrives.

## Shared copy, tenant column

- **Shape:** all organisations share one application and one database; every row carries its organisation, and every query is filtered by it, in the application or by the database.
- **Fits when:** many organisations; they use the same version; the inputs name other organisations as likely users and name each other's data as something to defend.
- **Costs:** a missing filter leaks data across organisations; every table, query, cache, job and export must carry the organisation; tests must prove the separation.
- **Goes wrong when:** it is built for organisations that do not exist. The cost is paid on every table from day one, and one organisation gets nothing for it.
- **Start with:** if other organisations are possible but not likely, an organisation identifier on the top-level records only. That keeps the door open without the enforcement work.

## Shared application, separate data

- **Shape:** organisations share the application, and each has its own database or schema.
- **Fits when:** more organisations than separate copies can serve, but separation of data must be simple to show; restoring or deleting one organisation's data must be easy.
- **Costs:** a connection and a schema migration per organisation; reports across organisations get harder.
- **Goes wrong when:** the number of organisations reaches the thousands and migrations take hours.
- **Start with:** routing by organisation at the data-access layer, so that the choice between this and a tenant column stays open.
