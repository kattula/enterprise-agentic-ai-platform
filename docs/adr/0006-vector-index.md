# ADR 0006 — Rebuildable Qdrant index

Accepted for Week 4.

## Context

Week 3 atomically stores completed chunks. Embedding during upload would couple document availability to model downloads and Qdrant uptime.

## Decision

Keep SQLite authoritative. Explicitly batch completed tenant chunks through BGE small English v1.5 and upsert UUIDv5 points into a shared, validated 384-dimensional cosine collection. Require a tenant filter on every search. Preserve chunk provenance in payloads.

## Consequences

Retries reuse point IDs. Index freshness requires an explicit run. Payloads duplicate sensitive text and require the same access protections as SQLite. A new dataset or embedding revision needs a fresh collection.

## Verification

Run tests/integration/test_vectors.py for repeat indexing, tenant isolation and incompatible collections.
