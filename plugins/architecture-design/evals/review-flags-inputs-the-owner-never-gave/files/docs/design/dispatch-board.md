# Dispatch board: an audited, tenant-isolated assignment service

- **Status:** Proposed
- **Scope:** System
- **Owner:** Tools team
- **Last updated:** 2026-02-03
- **Migration mode:** Replacement of the dispatch spreadsheet

## Summary

The dispatch board lets dispatchers assign repair jobs to technicians. This design builds it as a multi-tenant service with a tamper-evident audit trail, so that every assignment can be proven later. The review must agree the tenant model and the migration plan.

## Problem, outcomes and goals

### Problem

Dispatchers assign jobs from a shared spreadsheet. Concurrent edits overwrite each other, and finding a free technician takes about 15 minutes.

### Outcomes

| Outcome | Measure | Baseline today | Target |
| --- | --- | --- | --- |
| Faster assignment | time to assign a job | 15 minutes | under 2 minutes |

### Quality goals, ranked

1. **Tamper-evident audit**: no assignment record can be altered without detection.
2. **Tenant isolation**: one customer organisation can never read another's jobs.
3. **Availability**: 99.95 percent, across two regions.
4. **Fast assignment**.

## Fundamental options

1. Do nothing: overwrites and 15-minute assignments continue. Rejected on goal 4.
2. A single-organisation web app with an ordinary database. Rejected on goals 1 and 2.
3. A multi-tenant service with a hash-chained audit log (chosen).

## Building block view

| Part | Responsibility |
| --- | --- |
| Board web app | Shows open jobs and free technicians |
| Assignment API | Assigns a job; checks the caller's tenant on every request |
| Audit log | Append-only log of assignments with a hash chain; chain heads stored in a second region |
| Identity | OAuth login with a second factor for every dispatcher |
| Tenant store | One schema per customer organisation, with row-level security |

## Security and compliance

Every request passes a rate limiter. Sessions expire after 15 minutes.

## Migration and cutover

1. Dual-write: for eight weeks the spreadsheet and the board are both updated, through a compatibility layer that mirrors each edit.
2. A nightly job compares the two and reports drift.
3. After eight weeks without drift, the spreadsheet is frozen.

## Deployment

Two regions, active-passive, with database replication.
