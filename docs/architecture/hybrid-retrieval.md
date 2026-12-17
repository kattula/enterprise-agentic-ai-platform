# Hybrid retrieval and cross-encoder reranking

## Request path

`POST /api/v1/query` accepts the Week 4 body and three optional fields,
`retrieval_mode`, `filters` and `retrieval_debug`. A request mode overrides
the server default. The existing tenant dependency accepts the demo header
only in development and testing. Staging and production deny access pending
trusted tenant identity. Never use real private data in the demo.

```mermaid
flowchart TD
  Q[Query and tenant validation] --> M{Mode}
  M -->|dense| D[Qdrant]
  M -->|sparse| B[BM25]
  M -->|hybrid or hybrid_rerank| Both[Filtered dense and sparse candidates]
  Both --> F[Deduplicate by chunk ID and fuse ranks]
  F -->|hybrid| K[Final top k]
  F -->|hybrid_rerank| X[Cross-encoder]
  X -->|scores or explicit fallback| K
  D --> K
  B --> K
  K --> C[Budgeted whole chunks]
  C --> G[Generation and validated citations]
```

For example, after the [Week 4 demo](../../README.md#week-4--vector-rag),
run the following against a local API with the fake provider.

```bash
for mode in dense sparse hybrid hybrid_rerank; do
  curl -fsS http://127.0.0.1:8000/api/v1/query -H 'X-Tenant-ID: week4-demo' \
    --json "{\"question\":\"Alder Works emissions target\",\"retrieval_mode\":\"$mode\",\"retrieval_debug\":true}"
done
```

The last query can download the reranker. Optional filters such as
`{"filters":{"section":"Errors","page_number":2}}` are exact AND conditions
on document_id, section, page_number and strategy. Qdrant filters on tenant,
embedding model and metadata before its limit. BM25 restricts the corpus
before computing document frequencies. Both paths validate tenant ownership.

## Configuration

| Environment setting | Default | Effect |
| --- | --- | --- |
| RETRIEVAL_MODE | dense | Default when the request omits a mode |
| DENSE_TOP_K / SPARSE_TOP_K | 20 / 20 | Source limits for fusion. Sparse-only also observes its cap |
| FUSED_TOP_K / RRF_K | 20 / 60 | Fused candidate limit and rank offset |
| RAG_TOP_K / RAG_MAX_TOP_K | 5 / 20 | Final default and maximum request top_k |
| RAG_MIN_SCORE | 0.5 | Dense cosine threshold only |
| RERANKER_ENABLED | true | Allow scoring in hybrid_rerank. False keeps fused order |
| RERANKER_MAX_CANDIDATES | 20 | Further cap on fused inputs |
| RERANKER_MODEL | BAAI/bge-reranker-base | Single-output cross-encoder |
| RERANKER_DEVICE / RERANKER_BATCH_SIZE | cpu / 8 | Inference placement and batching |
| RERANKER_MAX_LENGTH | 512 | Pair length in tokens, truncated for scoring only |
| RERANKER_FALLBACK | false | Allow RRF order after model errors |

Dense-only preserves Week 4's requested limit. Fewer results may survive
filters, candidate caps and the dense threshold. Context packing can skip
oversized chunks, and the provider may cite only a subset.

## Ranking and diagnostics

Tokenization uses Unicode case folding and retains identifiers such as
HTTP_429, ZX-4100, C++, C# and v1.5. BM25Plus uses delta zero and positive
inverse document frequency even in a single-chunk corpus. Misses score zero
and are excluded. Empty corpora and tokenless queries produce no sparse hits.

For each chunk ID, sum one contribution per source containing that ID.

$$
\operatorname{RRF}(c) = \sum_{s : c \in s} \frac{1}{k + \operatorname{rank}_s(c)}
$$

Ranks start at one after deduplication within each list. Source scores stay
separate. Dense, sparse and fused ties sort by chunk ID among returned
candidates. Qdrant controls membership at a tied cutoff. The reranker
processes pairs of question and chunk text. Equal logits retain RRF order.
One lazy model per app instance serializes loading and inference. Multiple
workers need separate model memory. Cold starts and lock contention affect
latency.

Citation score follows the active ranking stage, respectively cosine,
BM25, RRF or a raw cross-encoder logit. These scales differ and provide
no calibrated probability. The response header X-Reranker-Status reports
disabled, empty, reranked or fallback. Disabled includes modes without
reranking. A model failure normally produces HTTP 503. Explicit fallback
logs a warning and returns fused scores. Tenant or retrieval failures
propagate regardless of this setting.

With retrieval_debug enabled the response adds mode, candidate_counts,
elapsed_ms, reranker_status and hits. Each hit includes chunk_id, final
rank, dense_rank, bm25_rank, rrf_rank, rrf_score and reranker_score, with
null for unavailable values. Counts reflect lists after their limits.
Timing covers retrieval through ranking, including lazy reranker loading.
It excludes client setup, initial embedding model construction and generation.
Debug data contains no excerpt text. Treat identifiers as tenant data.

## Index lifecycle

```mermaid
flowchart LR
  U[Upload] --> S[Completed SQLite chunks]
  S --> I[index_chunks.py per tenant]
  I --> V[Qdrant upsert]
  V --> T[SQLite token cache per batch]
  S --> B[Request-local BM25 corpus]
  T --> B
```

Run `uv run --locked python scripts/index_chunks.py --tenant week4-demo`
after ingestion. Successful vector batches refresh the corresponding
token cache. Existing databases gain the table during repository startup.
The cache holds sensitive derived data alongside the original chunks.
A version or text hash mismatch causes request-time tokenization. Bump
TOKEN_VERSION when tokenization changes and repeat indexing.

- New completed uploads are immediately eligible for sparse retrieval.
  Run indexing to make them searchable by vector. Repeat after concurrent
  uploads or partial failures since completion can fall behind a page cursor.
- Identical content in a tenant is deduplicated. Changed content uploaded as
  a new document gets new IDs. Old completed versions remain eligible.
- There is no update or delete API. Ineligible or removed SQLite rows drop
  out of future BM25 scans. Foreign-key chunk deletion cascades to cached
  tokens. Qdrant upserts leave stale points in place. After retiring data,
  stop serving that dataset and rebuild into a fresh collection from the
  retained SQLite records for every tenant before switching readers.
  Retire the old collection separately according to your retention policy.

BM25 rebuilds statistics on each request and scans the tenant corpus in
pages. Memory and CPU scale with corpus size and concurrent searches.
SQLite and Qdrant have no shared atomic snapshot.

## Reproduce the comparison

```bash
uv sync --locked --dev
uv run --locked python scripts/compare_retrieval.py --help
uv run --locked python scripts/compare_retrieval.py --top-k 2
# Optional downloads
uv run --locked python scripts/compare_retrieval.py --top-k 2 --real-models
RUN_RERANKER_SMOKE=1 uv run --locked pytest tests/unit/test_reranker.py -k real_model
# Optional development server. Creates a unique test collection.
TEST_QDRANT_URL=http://127.0.0.1:6333 uv run --locked pytest tests/integration/test_vectors.py
```

The comparison uses fixed synthetic IDs, a second tenant with a decoy,
temporary SQLite, in-memory Qdrant and a demo cosine threshold of 0.2.
Offline fixtures hash tokens with a small synonym map and rerank by concept
overlap. Use them to verify wiring. The real flag selects BGE and the
configured cross-encoder. Each mode sees the same five queries. Positive
delta_vs_dense means a higher rank than the dense top-k list. New means
absent from that list. Hit@k counts queries whose labeled ID appears in
the first k results divided by the four positive queries. Inspect the
out-of-domain query separately for false matches. Single-run latencies
and synthetic labels cannot establish production performance.
