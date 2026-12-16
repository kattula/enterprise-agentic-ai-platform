# ADR-004 — Configurable chunking strategy

**Status:** Accepted for Week 3 reference architecture

## Context

Enterprise reports, policies and documentation have different structural and semantic boundaries. A single chunking method cannot be assumed optimal for all retrieval tasks.

## Decision

Support fixed, recursive, sentence-aware and section-aware strategies behind a common factory. Recursive is the initial default. Use character-based sizing (1,000 maximum, 150 overlap, 100 preferred minimum) and persist strategy/configuration and chunker version. Retain normalized block offsets and available page/section metadata.

## Alternatives

- Fixed-size only: simple and fast but may break natural boundaries.
- Embedding-based semantic chunking: potentially useful but introduces model dependency, cost and evaluation complexity.

## Consequences

- Deterministic and reproducible experiments, model-independent ingestion, and support for varying source structure.
- Additional testing and configuration complexity; boundary heuristics and long-section fallback need validation.
- Changing strategy for a completed document requires versioned reprocessing, not accidental duplicate ingestion.

## Verification

Check size bounds, progress, coverage, deterministic output and exact source slices. Use Week 4–6 retrieval evaluation before claiming accuracy gains.
