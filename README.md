# Enterprise Agentic AI Platform

[![CI](https://github.com/kattula/enterprise-agentic-ai-platform/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/kattula/enterprise-agentic-ai-platform/actions/workflows/ci.yml)

A production-oriented enterprise AI engineering reference implementation covering the complete lifecycle of Retrieval-Augmented Generation, GraphRAG, Agentic AI, LLM evaluation, LLMOps, GPU inference and cloud-native deployment.

## Project Objective

Build a modular, scalable and observable AI platform that demonstrates how enterprise GenAI systems can be designed, implemented, evaluated, secured and operationalized.

## Week 1 — Foundation

- Modular Python application architecture
- Reproducible dependency management using uv
- Environment-aware configuration
- Structured JSON logging
- Application health checks
- Automated unit testing and coverage
- Static type checking and linting
- GitHub Actions continuous integration
- Architecture Decision Records

## Platform Roadmap

- Advanced context engineering
- Knowledge graphs and GraphRAG
- Multi-agent orchestration
- Generation and agent evaluation
- Enterprise guardrails and security
- Observability and LLMOps
- Model routing and GPU inference
- Local Kubernetes deployment and Terraform resource policies
- Performance testing, capacity planning and cost modelling

## Getting Started

Prerequisites: Git, Python 3.12 and uv.

Clone the repository and synchronize dependencies using `uv sync --locked`.

Run the application using `uv run python -m enterprise_agentic_ai_platform`.

Execute engineering quality checks using `bash scripts/check.sh`.

## Architecture

Architecture documentation and engineering decisions are maintained under `docs/architecture/` and `docs/adr/`.
The [infrastructure guide](docs/architecture/week14-infrastructure.md) covers API deployment.
The [performance guide](docs/performance/week15.md) explains local measurements and sizing assumptions.

## Development Roadmap

The 15-week roadmap concludes with local infrastructure validation and performance engineering.

## Week 2 — API & Container Foundation

The Enterprise Agentic AI Platform now includes a modular FastAPI service foundation for future document intelligence, retrieval-augmented generation, knowledge graph and agentic AI capabilities.

### Implemented Capabilities

- Modular FastAPI application architecture
- Typed, environment-driven configuration
- Versioned REST API contracts
- Application lifecycle management
- Liveness and readiness endpoints
- OpenAPI and Swagger documentation
- Unit and integration testing
- Multi-stage, non-root Docker container
- Docker Compose orchestration
- Automated CI quality gates and container smoke tests

### Architecture

The platform follows a modular monolith architecture, separating HTTP interfaces, core platform capabilities and future AI business modules.

### Quick Start

Local development:

```bash
uv sync --locked
cp -n .env.example .env
make dev
```

Containerized development:

```bash
make up
```

API documentation:

http://localhost:8000/docs

### API Endpoints

| Endpoint | Purpose |
|---|---|
| GET /health/live | Application liveness |
| GET /health/ready | Application readiness |
| GET /api/v1/info | Platform metadata |
| GET /docs | Swagger UI |
| GET /openapi.json | OpenAPI specification |

### Engineering Quality

```bash
make quality
# Export SMOKE_TOKEN using docs/architecture/security-guardrails.md first.
make smoke
```

### Architecture Decisions

Architecture decisions are documented in `docs/adr/`.

### Upcoming Milestone

Week 3 introduces the document ingestion pipeline, document metadata models, parsing and chunking capabilities.

## Week 3 — Enterprise Document Ingestion Pipeline

## Enterprise Document Chunking Engine

The ingestion platform provides a configurable, model-independent document chunking engine designed for enterprise retrieval-augmented generation workflows.

### Supported Strategies

- Fixed-size sliding-window chunking
- Recursive boundary-aware chunking
- Sentence-based chunking
- Section-based chunking

### Key Capabilities

- Strategy and factory design patterns
- Configurable chunk size and overlap
- Deterministic chunk generation
- Character-level source offsets
- Page and section provenance preservation
- Document-level resource limits
- Unit tests and reproducible chunking benchmarks
- Model-agnostic ingestion architecture

### Default Configuration

| Parameter | Value |
|---|---|
| Strategy | Recursive |
| Maximum chunk size | 1,000 characters |
| Overlap | 150 characters |
| Preferred minimum size | 100 characters |
| Maximum chunks per document | 5,000 |

These defaults represent initial engineering parameters. Retrieval effectiveness will be evaluated and optimized through subsequent RAG experiments.

### Benchmark

```bash
uv run python scripts/compare_chunking.py
```

### Unit Tests

```bash
uv run pytest tests/unit/ingestion/test_chunking.py -v
```

The chunking engine establishes the foundation for vector retrieval, hybrid search, reranking, citation generation and retrieval evaluation.

## Enterprise Document Persistence and Ingestion Lifecycle

The platform implements a persistent, tenant-aware document ingestion layer with race-safe deduplication, transactional chunk persistence and controlled failure recovery.

### Storage Architecture

| Component | Responsibility |
|---|---|
| LocalFileStorage | Original uploaded document persistence |
| SQLiteDocumentRepository | Document metadata, lifecycle state and chunks |
| IngestionService | Validation, deduplication and processing orchestration |
| Chunking Engine | Configurable, provenance-aware document chunking |

Storage implementations are replaceable through Python protocols, enabling future migration to Azure Blob Storage, Amazon S3 and PostgreSQL.

### Enterprise Capabilities

- SHA-256 content hashing using original uploaded bytes.
- Tenant-scoped document deduplication.
- Database-enforced uniqueness for concurrent submissions.
- Atomic chunk persistence and document completion.
- Explicit ingestion lifecycle state management.
- Bounded database lock retries.
- Controlled recovery of failed and stale ingestion attempts.
- Attempt fencing to prevent obsolete workers from modifying newer ingestion attempts.
- Parser and chunker version tracking.
- Secure application-generated file paths.
- Persistent page, section and character-offset metadata.

### Ingestion Lifecycle

`received → processing → completed`

Unsuccessful ingestion attempts transition to `failed`. Eligible failures and stale processing records may be recovered through an explicit retry operation.

### Initial Engineering Limits

| Parameter | Default |
|---|---|
| Upload size | 10 MiB |
| Maximum PDF pages | 200, enforced by PDF parser |
| Maximum chunks | 5,000 per document |
| Stale processing threshold | 30 minutes |
| Maximum ingestion attempts | 3 |
| Database transaction attempts | 4 |

### Integration Tests

```bash
uv run pytest tests/integration/test_document_repository.py -v
```

### Current Scope

The initial implementation uses local filesystem storage and SQLite for a single-host deployment. Distributed ingestion workers, object storage, PostgreSQL, heartbeat-based leases, automated storage reconciliation and versioned document reprocessing are future enhancements.

## Enterprise Document Ingestion API

The platform provides a framework-independent document ingestion pipeline exposed through FastAPI REST endpoints. It integrates document validation, content hashing, tenant-scoped deduplication, parsing, normalization, configurable chunking and transactional persistence.

### Supported Document Formats

- PDF
- Plain text
- Markdown
- HTML

### REST API

| Method | Endpoint | Description |
|---|---|---|
| POST | `/api/v1/documents` | Upload and ingest a document |
| GET | `/api/v1/documents` | List tenant-owned documents |
| GET | `/api/v1/documents/{document_id}` | Retrieve document metadata |
| GET | `/api/v1/documents/{document_id}/chunks` | Retrieve persisted chunks |
| GET | `/health/live` | Application liveness |
| GET | `/health/ready` | Application and ingestion storage readiness |
| GET | `/metrics` | Prometheus metrics |

### Example Upload

Set `TOKEN` using the [local verification instructions](docs/architecture/security-guardrails.md#local-verification).

```bash
curl -X POST "http://localhost:8000/api/v1/documents" \
  -H "Authorization: Bearer $TOKEN" \
  -F "file=@tests/fixtures/documents/sample.pdf" \
  -F "chunking_strategy=recursive"
```

New successful ingestions return HTTP 201. Completed duplicate documents with matching processing configurations return HTTP 200.

### Enterprise Capabilities

- Framework-independent ingestion orchestration.
- Configurable ingestion and chunking resource limits.
- Tenant-scoped document and chunk retrieval.
- Paginated API responses.
- Race-safe content deduplication.
- Atomic chunk persistence and lifecycle management.
- Structured HTTP errors and request correlation IDs.
- Operational logging and Prometheus metrics.
- Storage-aware readiness checks.
- Persistent Docker volume support.
- End-to-end API integration tests.

### Run Integration Tests

```bash
uv run pytest tests/integration/test_documents_api.py -v
```

### Security and Deployment Scope

The single-host API requires a verified tenant JWT for document and query operations.

Production deployment requires verified tenant identity, authorization policies, request limits, parser isolation, malware scanning, distributed ingestion processing and enterprise storage services.

The ingestion pipeline provides the foundation for Week 4 vector embeddings and retrieval-augmented generation.

## Enterprise Document Ingestion — v0.3.0

A modular document ingestion subsystem designed as the foundation for enterprise RAG, GraphRAG and agentic AI applications.

### Capabilities

- Multi-format document ingestion: PDF, TXT, Markdown and HTML.
- Protocol-based parser abstraction and extensible parser registry.
- Canonical document and chunk data contracts.
- Configurable fixed-size, recursive, sentence-based and section-based chunking.
- Page-level and section-level source provenance.
- SHA-256 content hashing and tenant-scoped deduplication.
- Document lifecycle management and structured error handling.
- Persistent local file storage and transactional SQLite metadata storage.
- FastAPI document upload, metadata retrieval and chunk retrieval endpoints.
- Automated engineering quality gates and containerized execution.

### Architecture

Document Upload → Validation → Deduplication → Parsing → Normalization → Chunking → Persistence

### Design principles

Modularity, reproducibility, idempotency, source traceability, tenant-aware data ownership and framework-independent ingestion.

### Current limitations

Designed as a local reference implementation. OCR, production authentication, distributed ingestion workers, and cloud object storage are planned for subsequent enhancements.

## Week 3 — Document ingestion architecture

- [Architecture and design decisions](docs/architecture/document-ingestion.md)
- Generate local benchmark results: `uv run python scripts/benchmark_ingestion.py --repeats 10`

## Week 4 — Vector RAG

Use Python 3.12, uv and Docker Compose. Run Qdrant in Docker and the API and indexer on the host so they share SQLite. Use synthetic data only. Follow the [Week 10 token setup](docs/architecture/security-guardrails.md#local-verification) for the week4-demo tenant before starting the API.

Start in the repository root. If you already have a .env, review it against .env.example and set APP_ENVIRONMENT=development and LLM_PROVIDER=fake locally. Keep your existing secrets private.

```bash
test -e .env || cp .env.example .env
uv sync --locked --dev
export UV_VERSION="$(cat .uv-version)"
docker compose up -d qdrant
uv run --locked uvicorn enterprise_agentic_ai_platform.api.app:create_app --factory --host 127.0.0.1
```

In a second terminal from the same directory, run the demo after Qdrant is ready. The first run downloads BAAI/bge-small-en-v1.5 unless cached.

```bash
bash scripts/demo_rag.sh
curl -fsS http://127.0.0.1:8000/api/v1/query \
  -H "Authorization: Bearer $TOKEN" \
  --json '{"question":"What is the Alder Works emissions target?","top_k":1}'
```

The script uploads synthetic ESG and banking documents, indexes completed chunks and asks two questions. Check for the 42 percent target and two independent approvals with matching citations. Repeat with an unused tenant to check the empty citations response. The fake provider quotes the top excerpt. For a compatible chat endpoint set LLM_PROVIDER=openai, LLM_BASE_URL, LLM_MODEL, LLM_CONTEXT_WINDOW and, when required, LLM_API_KEY privately and restart the API. Only send data approved for that endpoint.

Index again after uploads. For a Compose-hosted API, run the index command inside its container to access the named volume.

```bash
uv run --locked python scripts/index_chunks.py --tenant week4-demo
# Alternative for a running Compose API
docker compose exec api python scripts/index_chunks.py --tenant week4-demo
```

Run `bash scripts/check.sh` for both coverage gates. Tests use local Qdrant memory mode by default. To exercise server indexing, run `TEST_QDRANT_URL=http://127.0.0.1:6333 uv run --locked pytest tests/integration/test_vectors.py` on a development instance. It leaves a unique synthetic test collection.

See [vector RAG architecture and failure handling](docs/architecture/vector-rag.md).

## Week 5 — Hybrid retrieval and reranking

The existing `POST /api/v1/query` defaults to `dense`. Override
`RETRIEVAL_MODE` per request with `retrieval_mode`. The answer and citations
keep their Week 4 shape unless you request `retrieval_debug`.

```mermaid
flowchart LR
  D[Qdrant] --> F[RRF]
  S[SQLite and BM25] --> F
  F --> H[Hybrid top 20]
  H --> C[Context and citations]
  H --> R[Optional cross-encoder] --> C
  D --> C
  S --> C
```

- `dense` uses BGE cosine similarity. `sparse` uses BM25Plus with exact
  normalized tokens and skips Qdrant and model loading.
- `hybrid` takes up to 20 candidates per source. Each chunk receives
  `sum(1 / (60 + rank))` over the lists containing it, with ranks starting at 1.
- `hybrid_rerank` jointly scores the question and each fused excerpt with
  BAAI/bge-reranker-base on CPU. The default final limit is five. Scores
  are raw relevance logits. Set `RERANKER_FALLBACK=true` to keep RRF order
  if loading or inference fails.

After the Week 4 demo, run the indexer again to populate the SQLite token
cache, then try a hybrid query. Use a current week4-demo token.

```bash
uv run --locked python scripts/index_chunks.py --tenant week4-demo
curl -fsS http://127.0.0.1:8000/api/v1/query \
  -H "Authorization: Bearer $TOKEN" \
  --json '{"question":"Alder Works emissions target","retrieval_mode":"hybrid","retrieval_debug":true}'
```

For a standalone comparison, use an isolated temporary corpus and in-memory
Qdrant. The first command uses offline fixtures. The second permits model
downloads and can take substantial CPU time and memory.

```bash
uv run --locked python scripts/compare_retrieval.py --top-k 2
uv run --locked python scripts/compare_retrieval.py --top-k 2 --real-models
```

BM25 scans completed tenant chunks per query. Qdrant upserts do not purge
obsolete points. See [architecture, refresh and limits](docs/architecture/hybrid-retrieval.md)
and [ADR 0008](docs/adr/0008-hybrid-retrieval.md).

## Week 6 — Retrieval evaluation (v0.6.0)

Implemented offline regression checks and live comparison for dense, BM25,
RRF hybrid and cross-encoder reranked hybrid retrieval. See the
[evaluation architecture](docs/architecture/evaluation-framework.md) and
[golden dataset](datasets/evaluation/README.md). The runner validates 26
synthetic queries over 16 documents from two tenants, checks retrieved IDs
against corpus ownership and scores unique documents at K = 1, 3, 5 and 10.
The 24 answerable queries contribute to macro quality scores. Two questions
with evidence only in another tenant test abstention separately.

### Reproduce the offline check

Run from the repository root. The fixture uses one deterministic token-overlap
ranking for every mode, independent of labels. Use it to verify the evaluation
workflow. Only live runs compare actual retrieval strategies.

```bash
uv sync
evaluate() { uv run python -m enterprise_agentic_ai_platform.evaluation.cli "$@"; }
evaluate validate --dataset datasets/evaluation/golden_v1.jsonl
evaluate run --config configs/evaluation.yaml --engine fixture --mode all --output benchmarks/reports/fixture
evaluate compare --baseline benchmarks/baselines/fixture_v1.json --report benchmarks/reports/fixture/report.json --config configs/evaluation.yaml
```

### Compare live strategies

Use the same shell function. Seed uses the ingestion and indexing services
with isolated SQLite and embedded Qdrant under `benchmarks/demo/`. It never
connects to the configured Qdrant server. The BGE embedding and reranking
weights must be cached or available to download. Set `HF_HUB_OFFLINE=1` for
cached-only use. No generation provider or paid API is involved.

```bash
evaluate seed --config configs/evaluation.yaml
evaluate run --config configs/evaluation.yaml --engine live --mode all --output benchmarks/reports/live
```

Select `--mode dense`, `bm25` (Week 5 `sparse`), `hybrid`, or `hybrid_rerank`
to isolate one strategy. Use separate output directories to retain runs.
Read `report.md` for comparisons, `queries.csv` for ranks and failures,
`comparison.csv` for group metrics and `report.json` for the full snapshot
input. Git ignores generated reports and local baselines except for
`benchmarks/baselines/fixture_v1.json`. CI compares against this reviewed snapshot
on Linux x86_64 with Python 3.12.16. To propose a replacement after reviewing
a passing fixture run, use the following command and review the diff.

```bash
evaluate baseline --report benchmarks/reports/fixture/report.json --output benchmarks/baselines/fixture_v1.json
```

Compare Recall, Precision (denominator K), MRR, hit rate, DCG and nDCG
alongside retrieval latency percentiles, serial throughput, error rate and
scope violations. Failed answerable queries score zero. Edit
[the configuration](configs/evaluation.yaml) to set gates or a matching
baseline path. Give distinct hardware environments distinct labels.
Live timing gates default off. Any scope violation fails the evaluation.
Only promote reviewed passing runs with compatible data and settings.

See the [Week 6 retrieval evaluation architecture](docs/architecture/evaluation-framework.md).

## Week 7 — Knowledge Graph

Rule-based entity extraction and relationship extraction feed tenant-aware
graph persistence in Neo4j. Cypher traversal links facts back to source chunks.
[Architecture and queries](docs/architecture/knowledge-graph.md) cover the
data model and future Week 8 GraphRAG integration.

For a fresh local demo, use the example password below or set the Neo4j
variables from `.env.example` in your existing `.env`.

```bash
export NEO4J_PASSWORD=portfolio123
docker compose -f docker-compose.kg.yml up -d --wait
uv run --locked python scripts/seed_knowledge_graph.py
```

Open [Neo4j Browser](http://localhost:7474) as `neo4j`. Stop the demo with
`docker compose -f docker-compose.kg.yml down`. The named volume retains data.

## Week 8 — GraphRAG

Deterministic entity linking and bounded graph traversal (up to three hops)
combine Qdrant hits and Neo4j paths using reciprocal rank fusion (RRF).
Multi-hop traces preserve relationship and source chunk provenance.

With the Week 7 seed and Week 4 Qdrant collection ready, run
`uv run --locked python scripts/demo_graphrag.py`.
The [GraphRAG architecture](docs/architecture/graphrag.md) covers setup,
ranking and the graph-only result when the demo tenant has no vector hits.

## Week 9 — Agentic AI orchestration

The internal LangGraph service answers greetings directly and searches tenant
documents once for other questions. It returns cited excerpts, tool-call counts
and a separate retrieval error status. No LLM credentials are required.

Run the offline demo with `uv run --locked python examples/week09_agent_demo.py`.
See [agentic orchestration](docs/architecture/agentic-orchestration.md) for
the workflow, trusted tenant integration and tests.

## Week 10 — Security, tenant isolation and guardrails

Document and query routes require HS256 bearer JWTs in every environment.
Only verified claims select the tenant. Input checks reject basic instruction
overrides. Generated citations must refer to the tenant's supplied evidence.

Run `uv run --locked python scripts/security_demo.py` for a disposable
two-tenant demonstration using SQLite, BM25 and the fake provider.
See the [architecture and setup](docs/architecture/security-guardrails.md)
and [threat model and test matrix](docs/security-threat-model.md).

## Week 11 — Observability and OpenTelemetry

Run `scripts/run-local.sh`, then `scripts/smoke_observability.sh` in another terminal.
The existing API returns correlation IDs, emits structured logs and exposes HTTP
and ingestion metrics at `/metrics`. See the [observability guide](docs/architecture/observability.md)
for Jaeger setup, trace examples and production access controls.

## Week 12 — LLMOps

Version RAG prompts, select model configurations and check Week 6 retrieval
reports against a [candidate policy](configs/llmops/quality_gates.yaml).
Run `bash scripts/smoke_llmops.sh` for an offline demonstration.
Synthetic passes never authorize deployment. Promotion remains blocked until
evaluation covers the selected generator and prompt.
See the [LLMOps guide](docs/architecture/llmops.md).

## Week 13 — Model inference architecture

Route authenticated chat requests by profile to vLLM and an independent
OpenAI-compatible backup. Try a simulated timeout and recovery offline.

```bash
uv run python -m enterprise_agentic_ai_platform.inference demo --test-mode --simulate primary-timeout
```

See [Inference architecture](docs/architecture/inference.md) for routing,
deadlines, security, configuration and optional live use.

## Week 14 — Kubernetes and Terraform Infrastructure

Kustomize configures a namespace, ServiceAccount, non-secret ConfigMap,
non-root API Deployment and ClusterIP Service on port 8000. The pod requests
250m CPU and 256Mi memory, with limits of 1 CPU and 1Gi. Startup and liveness
probe `/health/live`. Readiness checks `/health/ready`.

The base autoscaler targets 70% CPU across 1–3 replicas. The local overlay
keeps one replica with ephemeral storage. Terraform templates manage only
ResourceQuota and LimitRange. Managed clusters, durable storage and high
availability remain production work.

With kubectl and PyYAML installed, validate both manifest sets and, when
Terraform is available, check formatting, initialize providers and validate
the templates. See the [local kind setup](docs/architecture/week14-infrastructure.md)
before running the optional cluster smoke check.

```bash
bash scripts/verify-infra.sh
bash scripts/verify-infra.sh --smoke  # After deploying to the local kind cluster
```

## Week 15 — Performance, Cost and Capacity Planning

Locust runs local smoke, baseline and ramp profiles and writes CSV and HTML
reports. The Markdown summary shows throughput, failures and latency by
endpoint. Optional peak demand, utilization and pricing inputs produce
illustrative replica counts and monthly compute and LLM costs.

| Verified local workload | Requests | Failed | RPS | p50 | p95 | p99 |
|---|---:|---:|---:|---:|---:|---:|
| Health-only baseline · `GET /health/live` | 578 | 0 | 9.66 | 2 ms | 4 ms | 5 ms |
| Simulated sparse query · `POST /api/v1/query` | 37 | 0 | 4.20 | 4 ms | 7 ms | 17 ms |

The authenticated query check used an empty tenant and a fake provider.
Real inference latency and sustainable production capacity remain unmeasured.

Follow the [local API setup](performance/README.md), then run the health
smoke test and enter the directory printed by the script.

```bash
scripts/performance/run_smoke.sh
read -r -p 'Run directory? ' run
python -m performance.report --csv "$run/load_stats.csv" --output "$run/summary.md"
```

## Author

**Kattula Nethajee**

M.Tech — Computer Science and Engineering, IIT Roorkee

AI Architecture | Data Science | Generative AI | Agentic AI | AI Engineering Leadership

10+ years of experience in Data Science and AI engineering.

## License

Apache License 2.0.

