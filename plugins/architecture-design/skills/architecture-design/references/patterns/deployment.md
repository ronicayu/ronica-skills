# Patterns: how many copies run, for whom

Read `../pattern-selection.md` first. The inputs that decide here are the acceptable downtime, who operates the system, the number of organisations that use it, and who it must defend against.

Contents: single node · standby copy · several stateless copies · several regions · installed at the customer · one copy per organisation · shared copy, tenant column · shared application, separate data

## Single node

- **Shape:** everything runs on one machine: the application, its database, its workers.
- **Fits when:** load is low to medium; the inputs accept the time a restore from backup takes.
- **Costs:** a failure of the machine is an outage; restore depends on backups that must be tested.
- **Goes wrong when:** backups are never restored in practice, so the first real restore is also the first test.
- **Start with:** this, a nightly backup, and one restore drill.

## Standby copy

- **Shape:** a second copy is kept up to date and takes over when the first fails.
- **Fits when:** the inputs set a recovery time that a restore from backup cannot meet.
- **Costs:** replication to watch; a failover that must be rehearsed; a second set of machines, kept like the first.
- **Goes wrong when:** the standby falls behind the primary, or the steps to fail over or to rebuild it were never rehearsed.
- **Start with:** a tested restore that meets the stated limit. Add the standby when a restore cannot.

## Several stateless copies

- **Shape:** identical copies of the application run behind a balancer; all state is in the database or another store.
- **Fits when:** load one copy cannot carry, or upgrades must happen without an outage.
- **Costs:** nothing kept in a process's memory or on its disk may be relied on by a later request; sessions need a shared home.
- **Start with:** keep state out of the process from the beginning. That costs little, and it leaves this option open.

## Several regions

- **Shape:** copies run in more than one geographic region.
- **Fits when:** a contract or law requires data to stay in a region, or the inputs demand survival of a whole region's outage.
- **Costs:** the highest of the recovery shapes: data replication across distance, rules for writes made in two places, and operations to run it.
- **Start with:** nothing, unless the inputs name the law, the contract or the figure.

## Installed at the customer

- **Shape:** each customer runs their own copy on their own machines.
- **Fits when:** the data may not leave the customer's site; the customer runs the software itself; the site is disconnected or forbids provider access.
- **Costs:** many versions in the field; upgrades and support at a distance; little visibility into the running copies.
- **Goes wrong when:** a fault cannot be diagnosed without access to the customer's logs, configuration and environment.
- **Start with:** one package, one upgrade path, and a way to collect a diagnostic bundle.

## One copy per organisation

- **Shape:** each organisation gets its own running copy and its own database.
- **Fits when:** few organisations; customers demand strong separation; organisations need their own configuration or their own pace of updates.
- **Costs:** cost and effort grow with each organisation; upgrades run many times.
- **Goes wrong when:** the number of organisations grows and creating and upgrading copies is not automated.
- **Start with:** automation that creates and upgrades a copy, before the second organisation arrives.

## Shared copy, tenant column

- **Shape:** all organisations share one application and one database; every row carries its organisation, and every query is filtered by it, in the application or by the database.
- **Fits when:** many organisations, many of them small or little used; one version serves all of them.
- **Costs:** a missing filter leaks data across organisations; every table and every query must carry the organisation; tests must prove the separation.
- **Start with:** if other organisations are possible but not likely, an organisation identifier on the top-level records only. That keeps the door open without the enforcement work.

## Shared application, separate data

- **Shape:** organisations share the application, and each has its own database.
- **Fits when:** more organisations than separate copies can serve, but separation of data must be strong and simple to show; restoring one organisation's data must not touch the others.
- **Costs:** a database to provision, connect to and manage for each organisation.
- **Goes wrong when:** the number of databases reaches the thousands and fleet-wide operations, done by hand or one database at a time, become slow or time out.
- **Start with:** routing by organisation at the data-access layer, so that the choice between this and a tenant column stays open.
