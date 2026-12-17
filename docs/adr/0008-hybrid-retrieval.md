# ADR 0008 — Optional lexical retrieval, rank fusion and reranking

Accepted for the local Week 5 application.

## Context

Week 4 clients expect dense retrieval and cosine citations. Exact identifiers
can benefit from lexical matching. Cosine and BM25 have different scales.
We need a way to compare retrieval choices on the same tenant data.

## Decision

Keep dense as the default on the existing query route. Add sparse, hybrid
and hybrid_rerank modes. Use the existing completed-chunk reader, cache
versioned tokens during vector indexing, and compute filtered BM25 statistics
per request. Fuse by stable chunk ID using reciprocal ranks. Optionally
score only the bounded fused list with a lazy cross-encoder. Preserve source
ranks and expose diagnostics on request. Require explicit fallback on model
failure.

## Consequences

This keeps local SQLite and Qdrant deployment and avoids a separate search
service. Costs include tenant scans, model memory, serialized inference and
possible differences between vector and lexical freshness. Operators must
rebuild stale vector collections after removals. See the
[retrieval lifecycle and comparison](../architecture/hybrid-retrieval.md).
