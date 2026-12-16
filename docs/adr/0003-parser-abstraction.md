# ADR-003 — Parser abstraction

**Status:** Accepted for Week 3 reference architecture

## Context

Enterprise documents arrive as PDF, TXT, Markdown and HTML. Each format has different extraction behavior. Ingestion and chunking should not depend on any one parser library.

## Decision

Use protocol-based parser adapters and a format registry. Extract text blocks with available page/section metadata, normalize them through an adapter, and hand them to the shared chunking contract. Keep parsing outside the HTTP layer.

## Alternatives

- Direct framework loaders: faster initial prototyping but couples ingestion to framework contracts.
- Conditional parsing logic in the orchestrator: simple initially but grows with each format and makes isolated testing harder.

## Consequences

- Extensible formats, isolated parser tests, framework independence and a stable normalized representation.
- Additional adapter and registry maintenance; extraction semantics and failures must be tested per format.
- OCR and advanced layout extraction remain future work.

## Verification

Run parser and API tests for all four supported formats and confirm that source-block provenance survives chunking.
