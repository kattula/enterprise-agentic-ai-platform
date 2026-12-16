# Document ingestion architecture — Week 3

**Status:** reference architecture for the single-host Week 3 implementation. Verify implementation and quality gates on the release commit.

## 1. Problem statement

Enterprise ESG, financial and healthcare reports arrive in different formats. Retrieval systems need a standardized, traceable representation before generating embeddings. The ingestion boundary converts original bytes into tenant-owned, provenance-aware chunks, independent of embedding and LLM providers.

## 2. Functional requirements

- Accept PDF, plain text, Markdown and HTML; validate size, supported type and parseability.
- Extract and normalize text blocks while retaining available page and section metadata.
- Generate fixed, recursive, sentence-aware or section-aware chunks with source offsets.
- Hash original uploaded bytes; deduplicate completed documents only within a tenant and matching processing identity.
- Persist raw bytes, metadata, lifecycle state and chunks; expose upload, listing, metadata and chunk retrieval APIs with pagination.
- Record stable failure states, reject conflicts and support controlled recovery of eligible failures.

## 3. Non-functional requirements

| Dimension | Design / acceptance target |
|---|---|
| Reliability | Unique reservation; atomic chunk insertion and completion; rollback tests |
| Security | Tenant-scoped queries, generated storage paths, input limits; development-only tenant header |
| Maintainability | Parser, chunker and storage interfaces; static analysis; automated tests |
| Observability | Request correlation, safe logs, low-cardinality counters and latency histograms |
| Portability | Python 3.12, uv, Docker non-root runtime and persistent volume |
| Performance | Measure local latency, duplicate overhead and throughput; no production SLA claim |

## 4. Architecture

```mermaid
flowchart TD
    C[Client or batch caller] --> A[FastAPI documents router]
    A --> P[IngestionPipeline]
    P --> S[IngestionService]
    S --> V[Validation and SHA-256]
    S --> R[Parser registry]
    R --> N[Text normalization]
    N --> K[Chunker factory]
    K --> S
    S --> F[Local file storage]
    S --> D[(SQLite repository)]
    A --> O[Logs and metrics]
    D -. completed chunks .-> W[Week 4 vector indexing]
```

```mermaid
sequenceDiagram
    participant C as Client
    participant S as Ingestion service
    participant D as SQLite
    participant F as Raw storage
    participant P as Parser and chunker
    C->>S: Tenant and uploaded bytes
    S->>S: Validate and hash bytes
    S->>D: Reserve with tenant and hash uniqueness
    alt Completed matching duplicate
        D-->>S: Existing document
        S-->>C: HTTP 200, duplicate true
    else New document
        S->>D: Claim processing attempt
        S->>F: Temporary write then atomic rename
        S->>P: Extract, normalize, chunk
        P-->>S: Source-aligned chunks
        S->>D: Insert chunks and mark completed in one transaction
        D-->>S: Committed document
        S-->>C: HTTP 201
    else Active or incompatible document
        S-->>C: HTTP 409
    end
```

The pipeline is framework-independent. The API translates application outcomes into HTTP responses. Existing `/health/live`, `/health/ready`, `/api/v1/info` and `/metrics` expose operational behavior as implemented by the app. Check `/openapi.json` for the actual documents route prefix (`/api/v1/documents` or `/v1/documents` depending on the checkout).

## 5. Canonical data model

| Entity | Logical fields / invariants |
|---|---|
| Document | document_id, tenant_id, filename, content_type, content_hash, size_bytes, source_uri, status, parser_version, chunker_version, chunking_config, metadata_json, error_code, attempt_count, created_at, updated_at |
| TextBlock | Text, optional page and section, block identity/order; normalized source block passed to the chunker |
| Chunk | chunk_id, document_id, tenant_id, chunk_index, text, page_number, section, block_index, start_char, end_char, strategy, chunker_version, metadata_json |

Offsets are Python character indices into a normalized source block, start-inclusive and end-exclusive; they are not byte offsets into a PDF. A chunk must match the corresponding source slice. Document IDs identify persisted records; the content hash identifies exact bytes within a tenant. Page counts describe physical PDF pages when captured, including blank pages; unpaginated formats have no intrinsic page count.

## 6. Parser strategy

A parser protocol and registry select the parser for a supported format. A normalization/adapter layer maps extracted blocks to the chunking contract. PDF parsing handles extractable text; text formats use the existing decoding and structural extraction policies. Unsupported content and known parsing failures should not be retried blindly. OCR, rich table extraction and layout understanding are deferred. See [ADR-003](../adr/0003-parser-abstraction.md).

## 7. Chunking strategies

| Strategy | Strength | Trade-off |
|---|---|---|
| Fixed | Deterministic sliding-window baseline | Can split sentences and headings |
| Recursive (default) | Prioritizes natural boundaries | Character overlap may split words at starts |
| Sentence-aware | Groups sentences where feasible | Heuristics and long sentences require fallback |
| Section-aware | Respects recognized headings/sections | Depends on structural extraction |

Initial defaults: 1,000 characters, 150 overlap, 100 preferred minimum where supported, up to 5,000 chunks per document. Character-based chunking avoids binding ingestion to a tokenizer. Strategies and limits are versioned through the persisted configuration. Retrieval experiments in Weeks 4–6 will establish effective parameters; no accuracy improvement is assumed. See [ADR-004](../adr/0004-configurable-chunking.md).

## 8. Storage design

Original bytes live under `data/raw/<tenant-id>/<document-id>/source.<extension>`. The metadata and chunk database is `data/ingestion.db`. Paths use validated tenant IDs and generated UUIDs, not arbitrary uploaded filenames. A persistent Docker volume holds runtime data.

SQLite enforces `(tenant_id, content_hash)` uniqueness and composite document/chunk foreign keys. Repository calls use parameterized statements and tenant filters. Connections enable foreign keys. All chunks and completed status commit together. Filesystem operations are separate from SQLite transactions: temporary writes and atomic rename prevent ordinary partial file visibility, but reconciliation is needed for cross-store failures and power-loss guarantees. See [ADR-005](../adr/0005-local-ingestion-storage.md).

## 9. Failure handling and idempotency

`received → processing → completed` or `processing → failed`. A completed duplicate with matching configuration returns the existing ID. Active processing or different configuration returns conflict. An explicit retry or stale-record recovery can claim eligible documents; attempt counters fence old workers from database completion. Database lock retry is bounded; permanent document errors are not automatically retried. Failed raw documents may be retained for controlled investigation. The current recovery model is synchronous and lacks worker heartbeats and automated reconciliation.

## 10. Security model

Tenant-scoped lookup, composite foreign keys and validated paths reduce accidental cross-tenant access. `X-Tenant-ID` is a development demonstration, not authenticated identity; production requires verified identity and authorization. Restrict uploads by size (10 MiB default), PDF pages (200 maximum), allowed types and parsing checks. MIME/extension checks do not prove file safety. Do not log raw text or use tenant/document identifiers as metric labels. Apply request-body limits before multipart parsing, parser sandboxing, malware scanning, encryption, ACLs and retention policies in production. Only synthetic or licensed data belongs in Git.

## 11. Performance and verification

Run `uv run python scripts/benchmark_ingestion.py --repeats 10` to generate [measured local results](../benchmarks/week-03-ingestion.md). The report is created only after successful execution and contains sample counts, P50/P95, first-request and warm timings, chunk production rate, duplicate count invariants and workload details. Until the report exists, latency and throughput are **not measured**. Targets: small PDF <1 s, duplicate <100 ms and 50-page text PDF <5 s, assessed by warm P95; these are provisional targets, not SLAs.

Run `bash scripts/check.sh` for quality and coverage gates, and `uv run pytest tests/integration/test_document_repository.py -k rollback -v` for fault-injected rollback verification. Verify non-root Docker execution and container recreation using the Day 6 persistence procedure. Record actual results rather than declaring an unrun check successful.

## 12. Limitations

Single-host SQLite; synchronous request processing; limited PDF extraction, no OCR; character rather than token chunking; heuristic sentence and section boundaries; no versioned reprocessing; no distributed coordination, automated storage reconciliation or production authentication; no vector embeddings or retrieval-quality evaluation. Offset pagination can shift during concurrent inserts. Local TestClient latency excludes network and Docker overhead.

## 13. Future roadmap

| Milestone | Extension |
|---|---|
| Week 4 | Embeddings, vector indexing and tenant-filtered retrieval |
| Week 5–6 | Hybrid retrieval, reranking, chunking/retrieval evaluation |
| Week 10 | Authentication, authorization, guardrails and security hardening |
| Week 11–12 | Traces, monitoring, evaluation and operational lifecycle |
| Later | OCR, object storage, PostgreSQL, queue-based processing, leases, reconciliation, reprocessing and retention |

## References

- [Parser abstraction ADR](../adr/0003-parser-abstraction.md)
- [Configurable chunking ADR](../adr/0004-configurable-chunking.md)
- [Local storage ADR](../adr/0005-local-ingestion-storage.md)
