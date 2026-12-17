# GraphRAG Architecture

## Problem Statement

A document can describe where RAG runs without mentioning the customer deploying it.
A similarity search for that customer may miss the hosting relationship. A graph
can connect those statements while retaining the chunks supporting each step.

## Objectives

Return ranked source chunks, readable relationship paths, bounded context and a
trace from a tenant-scoped query. Support offline testing without an LLM.

## Non-Goals

Week 8 leaves extraction, indexing, reranking, answer generation and the HTTP
query route unchanged. It neither infers new facts nor checks their truth.

## Architecture

```mermaid
flowchart LR
    Q[Query and tenant] --> L[EntityLinker]
    L <--> N[(Week 7 Neo4j)]
    L --> G[GraphRetriever]
    G <--> N
    Q --> V[Retriever]
    V <--> D[(Qdrant)]
    G --> F[Chunk RRF]
    V --> F
    F --> C[Context builder]
    C --> R[GraphRAGResult]
    F --> T[Trace]
    T --> R
```

Construct `GraphRAGService(EntityLinker(repo), retriever, GraphRetriever(repo))`
with one Week 7 repository and a Week 4–5 retriever. The caller owns their lifetimes.

## Query Flow

```mermaid
sequenceDiagram
    participant C as Caller
    participant S as GraphRAGService
    participant N as Graph repository
    participant V as Retriever
    C->>S: query(query, tenant_id, top_k, max_hops)
    S->>N: List tenant entities
    S->>S: Match names and aliases
    S->>V: Retrieve ranked hits
    opt Linked entities
        S->>N: Retrieve directed paths with edges
    end
    S->>S: Fuse by chunk ID, build context and trace
    S-->>C: GraphRAGResult
```

## Entity Linking

The linker case-folds text, collapses whitespace and matches escaped names at
word boundaries. It prefers canonical names (confidence 1.0) over string or
list values in `properties["aliases"]` (0.9). These are fixed weights, not
probabilities. Matches sort by position, longer mention first, then entity ID.
Ambiguous names can link multiple entities.

## Vector Retrieval

The existing `Retriever.retrieve(tenant_id, question, top_k)` supplies ordered
`Hit` objects. The demo uses Qdrant with the configured local embedding model.
An existing hybrid or reranked pipeline can supply the same interface.

## Graph Retrieval

The Week 7 repository exposes ordered nodes and relationships from the same
Cypher traversal used by `find_paths`. The old method still returns node lists.
One linked entity opens an outgoing search. Multiple links restrict both ends
to the linked set, independent of mention order.

## Multi-Hop Traversal

Cypher bounds directed paths to three edges and filters by the requested depth.
Shorter paths rank first, with relationship IDs breaking ties. The retriever
checks path length and edge endpoints before rendering each relationship.

## Vector-Graph Fusion

Vector order comes from the retriever. Graph order follows paths, then edges in
traversal order, then sorted source IDs within each edge. The first occurrence
of a chunk sets its channel rank. All supporting paths remain available.

## Reciprocal Rank Fusion

The Week 5 helper computes `RRF(d) = sum(1 / (k + rank_r(d)))` over channels
containing chunk d. Ranks start at one and k defaults to 60. A chunk ranked
second in vector search and first in graph search scores `1/62 + 1/61`.
Equal scores sort by chunk ID. Repeated paths cannot add votes within a channel.

## Context Construction

The builder considers up to ten ranked chunks, labels each block as vector,
graph or both, and includes source IDs, paths and available chunk text. It
prints each path once. The final block may be clipped at 12,000 total characters,
including separators. Use the structured result for complete provenance.

## Provenance

Each path preserves the Week 7 relationship type, endpoints, properties and
`source_chunk_ids`. A path can depend on several chunks. Inspect individual
edges before attributing a statement to a particular chunk. To get overlap,
ingest the same chunk IDs into both stores with `KnowledgeGraphService.ingest_chunk`
and the existing vector indexer.

## Tenant Isolation

Pass a trusted tenant ID into the service. The catalog, nodes, edges and vector
hits are scoped to that tenant. The service rejects mismatched records before
fusion. Chunk IDs only have meaning within the request tenant.

## Failure Handling

No links skips traversal. Empty channels contribute no votes. Two empty channels
produce empty context. Invalid bounds, malformed paths and backend errors
propagate to the caller. The demo checks for the seeded path before loading embeddings.

## Performance Controls

The linker reads the first 1,000 tenant entities ordered by ID and keeps ten
links. Names beyond that window are missed. The default per-channel limit is
10 (allowed range 1–100). The hop limit is 1–3, default 3. A path can cite many
chunks, so the complete fused ranking can exceed the channel limit. Context
considers at most the smaller of ten and top_k. Dense graphs may still require
substantial work before Neo4j sorts and limits paths.

## Observability

The trace records the original query, links, counts before context clipping,
paths with `hop_count`, ranked source IDs and elapsed milliseconds. Timing covers
retrieval and context construction. The service returns the trace to the caller.

## Evaluation

Compare ranked chunk IDs against the same relevance judgments used in Week 6.
For document-level judgments, map chunks back to documents and deduplicate in
rank order. Compare recall and reciprocal rank with vector-only retrieval.
Separately verify expected edges, source IDs and the loss of the three-hop path
at depth two. Run the offline and opt-in checks with

```bash
uv run --locked pytest tests/unit/graphrag tests/integration/test_graphrag.py
RUN_NEO4J_TESTS=1 uv run --locked pytest tests/integration/test_graphrag.py -rs
```

## Security

Use the existing authenticated tenant boundary and parameterized Cypher.
Treat source text and entity properties as untrusted data. Restrict access to
traces because queries and paths can disclose customer information.

## Trade-offs

Exact matching is reproducible but misses paraphrases. RRF avoids comparing raw
scores across stores but ignores score margins. A graph-only result supplies
relationship text even when its original passage is absent from vector hits.

## Vector RAG vs GraphRAG

| Question | Vector RAG | GraphRAG |
| --- | --- | --- |
| What ranks a chunk? | Passage similarity | Channel ranks and overlap |
| How are connections shown? | Retrieved text | Typed edges with per-edge sources |
| What happens without a match in the graph? | Graph unused | Vector ranking remains available |

## Example Multi-Hop Query

“How is Acme Bank connected to Enterprise AI Workloads?”

```mermaid
flowchart LR
    A[Acme Bank] -->|DEPLOYS| R[RAG]
    R -->|RUNS_ON| Z[Azure]
    Z -->|HOSTS| E[Enterprise AI Workloads]
```

Follow the README Week 7 setup and start Week 4 Qdrant. With Neo4j credentials
exported and the configured embedding model available, run

```bash
uv run --locked python scripts/init_qdrant.py
uv run --locked python scripts/demo_graphrag.py
```

The seed writes all three edges under `portfolio-demo` with source `demo-1`.
It populates only Neo4j. Empty vector hits are expected for an unindexed tenant.
To include real vector hits, upload related text under that tenant using the Week 4
workflow and run `uv run --locked python scripts/index_chunks.py --tenant portfolio-demo`.
Newly generated IDs differ from the seed ID. The integration test exercises a
shared ID using embedded Qdrant and deterministic embeddings.

## Future Improvements

Index normalized names and aliases for larger catalogs, evaluate ambiguous
mentions, and measure path precision on labeled multi-hop queries.
