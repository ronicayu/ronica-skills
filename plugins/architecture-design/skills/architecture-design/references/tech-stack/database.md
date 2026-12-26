# Tech stack: the database and other stores

Read `../tech-stack.md` first. Checked: 2026-12-26. A line marked *(judgement)* has no published source.

**The data layer is where agents make most of their mistakes.** In the largest controlled test of backend code found, wrong queries and database errors were [about 48 % of the logic errors](https://arxiv.org/html/2605.06445). Spend the effort on checks here first.

Ask in this order:

1. How are the data related, and what must be saved together or not at all?
2. If the machine is lost, may the last seconds of saved data be lost too? "No" needs a second machine that confirms each save, whatever the database.
3. How many processes write, and from how many machines?
4. How are the data read: by key, by relation, by text, by similarity, in large totals?
5. How much is there now, and what number would show that one store is not enough?

## Start here *(judgement)*

| Need | Default | Change or add when |
| --- | --- | --- |
| Business data, several users | PostgreSQL | Writes exceed one primary after tuning |
| One device or one server, one process that writes | SQLite, with a continuous copy to other storage (Litestream) | A second application server |
| MySQL, SQL Server or Oracle is already there | Keep it | Not for preference |
| Fields that vary inside related data | A `jsonb` column in PostgreSQL | The whole document is always read and written as one |
| Background jobs | A table in PostgreSQL, through a maintained library (River for Go, pg-boss for Node) | A high rate together with long transactions. Flows of many steps that run for days: a workflow engine |
| Cache, sessions, rate limits | None; then Valkey | A measured delay or load |
| Text search | PostgreSQL full text | Ranking to tune, typing errors to forgive, a very large index |
| Search by similarity | pgvector | The index competes with the main load for memory |
| Totals over files or exports | DuckDB | Many users at once, or data that arrives all the time: ClickHouse |
| Files | Object storage, with the key in the database | |

**One PostgreSQL for all of it is the plain choice.** One backup, one transaction, one database to start in a test. Each further store is a second copy of the truth, and must earn its place with a number.

## PostgreSQL

- **Fits when:** the data are related and several users write. The database itself refuses wrong data, and most of the checks below support it.
- **Costs:** a server to run; one primary takes all writes.
- **Goes wrong when:** a schema change waits behind a long query and stops the table. Set a lock timeout. OpenAI [stops any schema change after five seconds](https://openai.com/index/scaling-postgresql/).
- **How far it goes:** the same post describes one primary with nearly 50 read copies for 800 million users, with write-heavy work moved elsewhere.
- **No lost save:** a copy normally runs slightly behind. With `synchronous_commit` and a [synchronous standby](https://www.postgresql.org/docs/current/warm-standby.html#SYNCHRONOUS-REPLICATION), a save waits for the second machine, and stops while that machine is away.

## SQLite

- **Fits when:** one process on one machine writes. No server, and the test database is the real engine.
- **Costs:** [one writer at a time, and all processes on one machine](https://sqlite.org/wal.html).
- **Goes wrong when:** a second application server or a serverless host appears, or no saved change may be lost: Litestream copies [about once a second](https://litestream.io/tips/), so a crash can lose the newest.
- **Hidden behaviour:** a column takes text where a number is declared. Use [`STRICT` tables](https://sqlite.org/stricttables.html).

## MySQL

- **Fits when:** it is already there.
- **Costs:** a schema change is not part of a transaction, so [a migration that fails half-way stays half applied](https://dev.mysql.com/doc/refman/8.4/en/atomic-ddl.html).

## Document store (MongoDB)

- **Fits when:** one document is the unit of every read and write, and the load must be spread over servers.
- **Costs:** by default the database accepts any field: turn on [schema validation](https://www.mongodb.com/docs/manual/core/schema-validation/). The licence is SSPL.
- **Goes wrong when:** relations appear and are joined in code. Infisical [moved to PostgreSQL](https://infisical.com/blog/postgresql-migration-technical).

## Key-value store (Valkey, Redis)

- **Fits when:** several copies share short-lived state, and a measurement asks for it.
- **Costs:** a second place to keep correct.
- **Goes wrong when:** a new write forgets to clear the cache. Agents add writes often: keep the cache behind one module *(judgement)*.
- **Licence:** Valkey is BSD. Redis 8 and later offers AGPLv3 beside two licences that are not open source.

## Search engine

- **Fits when:** ranking, filters with counts or logs are the product.
- **Costs:** a copy to keep in step, which shows a change [about a second later](https://www.elastic.co/docs/manage-data/data-store/near-real-time-search). A test that searches right after a write fails at random.
- **Case against:** Instacart [went from Elasticsearch to PostgreSQL](https://company.instacart.com/tech-innovation/how-instacart-built-a-modern-search-infrastructure-on-postgres).

## Vectors

- **pgvector fits when:** the vectors belong to rows, with the same filters and the same transaction.
- **Limits:** an index takes `vector` up to 2,000 dimensions and `halfvec` up to 4,000 ([README](https://github.com/pgvector/pgvector)). Many embedding models give more than 2,000.
- **Goes wrong when:** a filtered search returns fewer rows than asked, without an error. Version 1.0 turned on the remedy by default for HNSW indexes, not for IVFFlat. Compare with an exact search in CI.
- **A separate store fits when:** the volume is very large, as at [Notion](https://www.notion.com/blog/two-years-of-vector-search-at-notion). No independent comparison gives a size at which to move.

## Analytics (DuckDB, ClickHouse)

- **DuckDB fits when:** one process reads files or exports. No server. One process may write, or [several may read](https://duckdb.org/docs/2.0/connect/concurrency.html); version 2.0 adds a server mode in which several write.
- **ClickHouse fits when:** data arrives all the time and totals run over billions of rows.
- **Goes wrong when:** either is used for ordinary records, with small inserts, updates and unique keys.

## Jobs in the database

- **Fits when:** the job and the data must be saved together.
- **Goes wrong when:** a long transaction stops the clean-up of finished rows. In one [vendor's test](https://planetscale.com/blog/keeping-a-postgres-queue-healthy), 800 jobs a second with long reports beside them were enough. Keep transactions short, run reports on a copy, and raise an alarm on the oldest open transaction.

## Checks

| Row | Tool |
| --- | --- |
| Migration is safe on a large table | Squawk (PostgreSQL); strong_migrations (Rails). Atlas moved `migrate lint` [out of its free plan](https://atlasgo.io/blog/2025/10/28/v038-analyzers-pii-and-migration-hooks); the open-source Community Edition keeps it |
| Migration works | Apply all to an empty real engine, and the new one to a copy with realistic row counts |
| **Queries checked against the schema** | sqlc (Go), SQLx (Rust), jOOQ (Java, Kotlin), Kysely with types generated from the database (TypeScript) |
| Tests on the real engine | Testcontainers. Do not test on SQLite what runs on PostgreSQL |
| Restore works | A scheduled job restores the last backup into an empty engine and runs one business query |

- **No test shows that a migration is safe.** The same statement is instant on an empty table and an outage on a large one. That is why the linter is needed.
- **A checked query can still be wrong:** a valid join on the wrong column passes. Tests with chosen data find it. Put unique and foreign keys in the database.

## ORM or SQL

It changes the kind of mistake more than the number. In the test above, requiring SQLAlchemy cost 4.8 points of passed checks (± 2.6), and requiring Sequelize made no measurable difference; needing a real database at all cost 16 to 20. So:

- prefer SQL that the build checks against the schema (sqlc, SQLx, jOOQ);
- use the ORM when the framework is built around it (Rails, Django);
- no published test compares checked SQL with an ORM for agents. The order above is a judgement.

## Keep agents away from production

In April 2026 an agent found a broad token in a file and [deleted a production database together with its backups](https://www.theregister.com/software/2026/04/27/cursor-opus-agent-snuffs-out-startups-production-database/5224442), which sat in the same volume. The host later restored the data from copies of its own.

- No production secret where an agent works, and a check for secrets in the code (gitleaks) that blocks.
- One backup outside the account and the volume of the database.
- A restore that is tested, not assumed.

## What models may remember wrongly

| Old | Now |
| --- | --- |
| MinIO for your own object storage | Its repository was [archived in April 2026](https://github.com/minio/minio) |
| LiteFS for SQLite on several machines | Archived |
| Prisma as learned | Version 8 (December 2026) has a new client and migration format. Only PostgreSQL is ready; the others are early access |
| Drizzle 1.0 | Still a release candidate; the current release is 0.45 |
| An S3 object holds at most 5 TB | 48.8 TiB |
