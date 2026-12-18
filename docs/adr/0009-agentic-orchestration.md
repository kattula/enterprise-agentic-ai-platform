# ADR 0009 — Bounded document orchestration with LangGraph

Accepted for Week 9.

## Context

Greetings need no document access. Document questions need tenant isolation,
traceable sources and predictable execution without model credentials.

## Decision

Compile an acyclic StateGraph in an internal service. Route whole greetings
and help directly to a response. Give the search node one injected retrieval
capability through the existing Retriever protocol. Use Week 4 Qdrant in the
application and reuse RAG citations. Reject mixed-tenant batches and return
a separate error status on failure.

## Consequences

A caller can reuse the graph and substitute an offline retriever. Each request
makes at most one tool call. The application owns authorization and backend
timeouts. Extractive answers preserve evidence but cannot synthesize across
sources. Adding tools will require explicit routing and permission review.
