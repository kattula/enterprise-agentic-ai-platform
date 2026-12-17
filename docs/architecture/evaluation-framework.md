# Retrieval evaluation architecture

## Problem and requirements

A plausible generated answer can mask a retrieval miss, a slow reranker or a
tenant leak. Week 6 measures retrieval before generation. Each strategy must
receive the same questions, scope and cutoff budget. Runs must survive isolated
failures, preserve ranking evidence and fail on scope violations. CI needs a
repeatable offline control. Live evaluation must reuse the application's
retrievers without writing to application data or invoking a paid LLM.

## Components and flow

```mermaid
flowchart TD
  YAML[Configuration and CLI] --> D[Dataset validation and hashes]
  JSONL[Documents and golden queries] --> D
  D --> S[Seed with ingestion and index_completed]
  S --> DB[(Demo SQLite and embedded Qdrant)]
  D --> R[Sequential runner]
  R --> F[Fixture token overlap]
  R --> A[Pipeline adapter]
  A --> P[Week 5 RetrievalPipeline]
  P --> DB
  F --> G[Scope checks and document ranks]
  A --> G
  G --> M[Quality and latency]
  M --> H[Macro aggregation]
  H --> B[Regression gates]
  Snapshot[Baseline JSON] --> B
  B --> O[JSON, CSV and Markdown]
```

1. The CLI validates YAML with Pydantic and loads the two JSONL files. The
   [dataset guide](../../datasets/evaluation/README.md) defines labels and
   ownership. Stable corpus IDs survive re-ingestion. Both file hashes and
   version names travel with each report.
2. Seed stages a new SQLite repository, original files, embedded Qdrant index
   and UUID-to-corpus map in a temporary directory. A completed directory is
   renamed into a hash-specific location. Repeated seeds reuse it. A changed
   corpus or retrieval configuration gets a separate directory. Keep the demo
   root private and use one local process per store.
3. The runner injects a synchronous retriever and sends only tenant, text,
   mode and maximum K. Warm-ups cycle from the first query for each mode.
   The measured pass runs in file order. The adapter maps chunks to document
   IDs, keeping the first occurrence before slicing at each K. The pipeline
   requests max(K) chunks. Repeated chunks can leave fewer unique documents.
   This reflects a fixed retrieval budget. v1 has document labels only.
4. Scoring joins ranks to labels after retrieval. Aggregation groups each
   mode by overall dataset, category, difficulty and tenant. Reports retain
   per-query ranks for diagnosis. Each CSV row represents one cutoff.

## Strategy comparison and trade-offs

| CLI | Week 5 mode | Live retrieval |
| --- | --- | --- |
| dense | dense | BGE query embedding and cosine search |
| bm25 | sparse | BM25Plus on tenant chunks |
| hybrid | hybrid | Reciprocal Rank Fusion of dense and sparse candidates |
| hybrid_rerank | hybrid_rerank | RRF candidates scored by a cross-encoder |

Live uses Settings for model IDs, candidate limits, score floor and chunking.
The explicit rerank mode forces reranking and disables fallback so a model
error cannot look like a successful hybrid result. Compare matched queries
at the same K, inspect misses and hard slices, then examine P95 and failures.
Small slices are descriptive. Repeated runs with controlled hardware and
rotated order are advisable before making latency decisions.

Fixture ranks by descending count of distinct shared case-folded tokens,
breaking ties by corpus ID and dropping zero matches. All aliases intentionally
use this same control. It tests plumbing and labels without inferring model
quality. Embedded storage isolates writes and avoids a server dependency.
It omits network cost and server payload index behavior. Reseeding can change
internal UUID tie ordering. The synthetic corpus is too small to extrapolate
scale or establish statistical significance.

## Quality definitions

For one query, let R be the positive ID set, D the first K unique retrieved
IDs, h the size of their intersection, gᵢ the grade at one-based rank i,
and r the first positive rank within K. Unjudged IDs have grade zero.

| Metric | Definition |
| --- | --- |
| Recall@K | h / size(R) |
| Precision@K | h / K, even with fewer returned documents |
| RR@K | 1 / r, or zero if there is no hit |
| MRR@K | arithmetic mean of RR@K |
| Hit rate@K | mean of the indicator h > 0 |
| DCG@K | Σᵢ₌₁…K (2^gᵢ − 1) / log₂(i + 1) |
| nDCG@K | DCG divided by DCG of the best K grades in descending order, or zero when ideal gain is zero |

For R = {A, B, C} and chunks from X, A, A, B, unique ranks are X, A, B.
Recall@3 is 2/3. If three queries first hit at ranks 1, 2 and 6, MRR@5
is (1 + 1/2 + 0)/3 = 0.5.

Each answerable query has equal weight in each group. A failed retrieval
contributes zero at every cutoff. Empty positive sets have no quality
denominator and contribute only to reliability and no-answer counts.
A correct abstention requires a successful empty result. A group without
answerable queries has empty metrics. The report counts answerable,
unanswerable and correctly abstained queries separately.

## Security and reliability

The pipeline checks tenant scope and the adapter verifies each hit against
the seed mapping. The runner independently verifies corpus ownership, even
when the adapter reports the expected tenant. Unknown IDs and upstream scope
errors fail closed. The entire affected ranking is discarded and counted as
a failure. Upstream exceptions that hide individual hits count as one incident.
Warm-up violations also fail the run. Same-tenant irrelevant hits remain
visible as quality or abstention misses. Exception types, stable IDs and
selected retrieval settings are reportable. Query text, document text,
reference answers, arbitrary metadata, exception messages and application
secrets stay out of reports. Use non-sensitive IDs and environment labels.

Retrieval duration is the difference between two perf_counter readings
around the adapter call multiplied by 1,000. Samples include measured
failures and exclude warm-ups, scoring, reporting and generation. For n sorted
samples and percentile p, set x = (n − 1)p/100. Interpolate between floor(x)
and ceil(x) using the fractional part of x. A singleton returns its value.
Report mean, min, max, P50, P95 and P99 in ms. Sequential throughput is
1,000 / mean milliseconds, with zero for zero elapsed time. This measures
serial retrieval capacity without concurrent requests or RAG generation.
Error rate is failures divided by measured attempts.

## Baselines, testing and CI

Snapshot a reviewed passing report. Snapshots retain UTC timestamp, Git HEAD,
settings, environment and aggregates without individual query rows. HEAD
does not capture uncommitted changes. Comparison requires matching engine,
modes, K set, hashes, versions, dataset and corpus sizes, warm-up count,
environment and retrieval identifiers. Set the environment label to
identify hardware and runtime changes, including model revisions under
unchanged names. Start a new baseline when these change.

For each overall mode, enforce enabled Recall@5, MRR@10 and nDCG@10 floors
and the error ceiling. Absolute drop is baseline minus current for each
bounded quality metric at every K. Raw DCG has no fixed upper bound and is
reported separately. Optional live gates compare P95 with a fixed limit and
baseline P95 × (1 + allowed increase). Fixture runs ignore timing gates.
A null threshold disables that check. Tenant isolation is unconditional.
Exit codes are 0 for success, 1 for failed gates and 2 for invalid inputs or
setup errors. Set the YAML baseline path for automatic comparison on run.

Unit tests use hand calculations, simulated clock readings, exceptions and
foreign hits. Integration tests run the fixture CLI and exercise isolated
indexing with constant embeddings. CI retains both repository coverage
checks and explicitly validates the dataset and executes fixture gates.
No model downloads or service credentials are required.

## Future work

Generation evaluation can join retrieved evidence and reference answers
to measure citation correctness, groundedness and refusal quality. Agent
evaluation could record permitted tool calls, task completion, costs and
policy violations against scenario-specific expectations. Keep those
denominators and end-to-end timings separate from retrieval.
