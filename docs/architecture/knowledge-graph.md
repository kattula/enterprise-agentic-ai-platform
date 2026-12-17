# Knowledge Graph Architecture

## 1. Problem statement

Which platform runs the system Acme Bank deploys? The answer can span chunks.
A graph makes each link explicit and keeps references to the text behind it.

## 2. Goals

Extract repeatable facts locally, persist them per tenant and support one-hop
exploration and bounded directed paths. Replaying a chunk should be safe.

## 3. Non-goals

Week 7 excludes GraphRAG, answer generation, external inference and changes
to the ingestion pipeline or FastAPI endpoints.

## 4. Architecture

```mermaid
flowchart LR
    D[Document] --> C[Chunk]
    C --> E[KnowledgeGraphExtractor]
    E --> G[GraphDocument]
    G --> S[KnowledgeGraphService]
    S --> P[GraphRepository protocol]
    N[Neo4jGraphRepository] -. implements .-> P
    N --> DB[(Neo4j Community)]
```

The caller injects both dependencies. The service can orchestrate extraction
from a Chunk or text, or persist a prepared graph. Counts describe unique
facts submitted in a successful write, including previously stored facts.

## 5. Domain model

An Entity has a canonical name and type. A Relationship has a semantic type
and ordered endpoint IDs. Both carry tenant, JSON properties and chunk IDs.
GraphDocument rejects duplicate identities, mixed tenants and dangling edges.
Empty documents are valid.

## 6. Entity extraction

A configurable name-to-type mapping supplies canonical spelling. Escaped
patterns prefer longer matches and ignore case. This gives predictable tests
and a repeatable offline demo. A future LLMKnowledgeGraphExtractor can implement
the same extract method and produce validated GraphDocuments without changing
the service or storage adapters.

## 7. Relationship extraction

Rules inspect the words between consecutive mentions within a sentence.
“Deploys RAG on Azure” creates two edges. “For vector search” identifies
a concept without inventing an edge.

```mermaid
graph LR
    A[Acme Bank] -->|USES| Q[Qdrant]
    Q -->|RUNS_ON| D[Docker]
    A -->|DEPLOYS| R[RAG]
    R -->|RUNS_ON| Z[Azure]
    Z -->|HOSTS| W[Enterprise AI Workloads]
```

## 8. Repository abstraction

GraphRepository defines schema setup, individual and atomic graph writes,
lookup, neighbors, paths and cleanup. Protocol-based injection lets service
tests use a fake. Only Neo4jGraphRepository manages driver sessions,
transaction retries, parameter binding and conversion of records to models.

## 9. Neo4j data model

Community 5.26 stores Entity nodes and directed RELATED_TO edges.
The semantic type is a property, so no external label or verb becomes query
syntax. Composite uniqueness constraints on (tenant_id, id) index both
identities. Nested properties are serialized to properties_json to keep
application metadata separate from reserved fields.

## 10. Tenant isolation

The caller must supply an authorized tenant. The service checks extractor
output against that tenant. Writes match both endpoints within the tenant.
Reads constrain nodes and edges, including intermediate hops. This is
application-level isolation. Direct database access bypasses these checks.

## 11. Provenance

ingest_chunk passes the existing chunk UUID as a string. Follow that ID
through tenant-scoped ingestion records to the source document. Raw text
callers supply a stable chunk key. Each write unions evidence IDs on both
nodes and edges, preserving previous sources.

## 12. Idempotency

SHA-256 hashes a JSON tuple of tenant, type and case-folded name with
collapsed whitespace. Edge identity uses tenant, source ID, type and target
ID. Chunk IDs never affect identity. MERGE updates display names and metadata
with the latest values. A failed edge write rolls back the graph transaction.

## 13. Cypher examples

Run the README demo, then open [Neo4j Browser](http://localhost:7474).
Set the Browser parameter once for these queries.

```cypher
:param tenant => 'portfolio-demo'
```

```cypher
MATCH (n:Entity {tenant_id:$tenant})
RETURN n.name, n.type, n.source_chunk_ids ORDER BY n.name
```

```cypher
MATCH (a:Entity {tenant_id:$tenant})-[r:RELATED_TO {tenant_id:$tenant}]->
      (b:Entity {tenant_id:$tenant})
RETURN a.name, r.type, b.name, r.source_chunk_ids
```

## 14. Graph traversal

Neighbors are distinct in either direction. Paths follow outgoing edges
and return ordered entities, shortest first. The static expansion ceiling
is three hops. A smaller requested depth filters results before the limit.

```cypher
MATCH p=(:Entity {tenant_id:$tenant, name:'Acme Bank'})
        -[:RELATED_TO*1..3 {tenant_id:$tenant}]->(:Entity {tenant_id:$tenant})
WHERE all(n IN nodes(p) WHERE n:Entity AND n.tenant_id=$tenant)
RETURN p LIMIT 10
```

## 15. Testing strategy

Run `uv run --locked pytest tests/unit/knowledge_graph` offline.
After starting the demo, run
`RUN_NEO4J_TESTS=1 uv run --locked pytest -rs tests/integration/test_knowledge_graph.py`.
Use a local test database. The test initializes constraints and cleans up its
unique tenant. Without opt-in, credentials or connectivity it skips.

## 16. Limitations

Rules miss paraphrases and ambiguous names. There is no entity resolution,
source retraction or automatic cleanup after document deletion. Evidence
arrays can grow and high-degree graphs can expand quickly even with a result
limit. The local Compose password initializes only a fresh data volume.

## 17. Week 8 GraphRAG integration

Week 8 can combine vector retrieval with graph traversal, expand matched
entities within the same tenant and use chunk references to fetch supporting
text for answers. Week 7 ends at persistence and traversal.
