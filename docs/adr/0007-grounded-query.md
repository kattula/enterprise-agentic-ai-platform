# ADR 0007 — Bounded evidence and validated references

Accepted for Week 4.

## Context

A generator may invent source references or follow instructions embedded in a document. Local tests also need to run without paid provider access.

## Decision

Separate retrieval, context construction and generation. Send whole excerpts within a configured budget. Request structured answers and resolve cited chunk IDs only against that prompt. Skip generation when no context fits. Default to a deterministic extractive fake and make external generation opt-in.

## Consequences

Skipping long chunks can reduce recall. Citation membership is verifiable while semantic support still needs review. Client-supplied tenant headers are confined to development and testing.

## Verification

Run tests/unit/test_rag.py and tests/integration/test_query.py for budgets, provider responses, error handling and production access denial.
