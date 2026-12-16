# ADR-005 — Local filesystem and SQLite for ingestion

**Status:** Accepted for Week 3 reference architecture

## Context

Week 3 requires durable original documents, tenant-scoped metadata, chunk persistence, concurrency protection and reproducible local testing without cloud dependencies.

## Decision

Use local raw-file storage and SQLite behind storage interfaces. Reserve documents with `(tenant_id, content_hash)` uniqueness, use processing claims with attempt fencing, and commit chunks plus completed status in one transaction. Write raw files using temporary files and atomic rename. Mount the data directory on a persistent Docker volume.

## Alternatives

- In-memory storage: easy demonstrations but no restart persistence.
- PostgreSQL and object storage immediately: stronger scale and operational features but unnecessary complexity for this single-host milestone.

## Consequences

- Low operational overhead, transactional integrity and independent local integration tests.
- SQLite serializes writes; filesystem and database operations are not jointly atomic. Local disk requires backup and recovery planning.
- Distributed deployment needs object storage, a shared database, worker coordination, reconciliation and authenticated tenant access.

## Verification

Run duplicate and concurrent reservation tests, cross-tenant checks, transaction rollback test and Docker volume persistence demonstration.
