# Week 9 — Agentic orchestration

`AgentService` compiles one LangGraph workflow per service instance. Each
invocation starts with fresh state. The graph has no checkpointer, conversation
history, retries or model calls. See [ADR 0009](../adr/0009-agentic-orchestration.md).

```mermaid
flowchart LR
    START --> router
    router -->|direct| respond
    router -->|search| search
    search --> respond
    respond --> END
```

## State and execution

Only the two required fields in `AgentInput` enter the graph. The remaining
`AgentState` fields become available as nodes return updates.

| Field | Meaning |
| --- | --- |
| query | Nonblank string, at most 4,096 characters before trimming |
| tenant_id | Trusted identifier checked by the ingestion validator |
| route | `direct` or `search` |
| evidence | Ordered excerpts paired with the existing RAG Citation model |
| answer | Final message or cited excerpts |
| tool_calls | Zero for direct, one for attempted search including failure |
| error | `None` on success or empty results, `retrieval_failed` on failure |

1. **router** validates both inputs and initializes the result fields. Invalid
   requests raise `ValueError` before retrieval. Case-folded whole greetings and
   help phrases tolerate trailing punctuation. “Hello, explain GraphRAG” still
   goes to search. The conditional edge reads the selected route.
2. **search** calls `Retriever.retrieve(tenant_id, question, top_k)` once with
   a limit of three. A tenant mismatch or oversized batch rejects the whole
   result. Blank excerpts and hits missing usable identifiers are skipped.
3. **respond** returns help, an explicit empty result, a generic failure, or
   verbatim excerpts with document and chunk identifiers. The service returns
   the references separately with page, section and score. For example,
   `[doc-a-1 / chunk-1]` identifies the chunk within its document.

## Internal integration

Use an authorized tenant from the application and an existing Week 4 client,
embedding provider and settings. The caller owns the client lifetime.

```python
from enterprise_agentic_ai_platform.agentic import AgentService
from enterprise_agentic_ai_platform.retrieval.vector import QdrantRetriever

service = AgentService(QdrantRetriever(client, embeddings, settings))
result = service.run(question, tenant_id=authorized_tenant_id)
```

Qdrant filters by tenant and embedding model and checks returned payloads.
The tool checks tenant ownership again before exposing text. The injected
retriever is trusted infrastructure. Query text cannot select a different
tenant or register tools. The graph has no loops and the service sets a
five-step recursion limit. Configure backend timeouts separately.

## Security and limits

No HTTP route is registered. A future protected endpoint must authenticate
the principal, authorize tenant membership server-side and derive the tenant
from that context. Accept only the question from the request body. Enforce
rate limits and render returned text as untrusted data. Keep queries, sources,
exceptions and graph state out of logs and external traces.

The phrase list is English and deliberately small. Retrieval relevance depends
on the configured model and score threshold. Excerpts may be incomplete or
irrelevant. There is no synthesis, independent fact checking or LLM fallback.

## Offline verification

```bash
uv run --locked python examples/week09_agent_demo.py
uv run --locked pytest tests/unit/agentic tests/integration/test_agentic.py
bash scripts/check.sh
```

The demo streams a single execution per synthetic question. Unit tests check
edges, state, counts, failure handling and isolation with injected responses.
Integration tests ingest two tenants and exercise in-memory Qdrant with
identical test vectors so tenant filtering determines which records appear.
