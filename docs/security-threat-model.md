# Security threat model

## Assets and boundaries

Protect tenant documents, chunks, embeddings, lexical tokens, graph facts, citations, signing keys and provider credentials. An unauthenticated client may send arbitrary HTTP requests. A valid member may know another tenant's IDs, submit misleading instructions or upload hostile content. Model output and retrieved text are untrusted. The local issuer, host, job operators, storage integrity and application code are trusted. A compromised issuer or database administrator can defeat this design.

The [architecture and demonstration](architecture/security-guardrails.md) describe the request flow and verification commands. The API has no user-level ACL within a tenant. Provision tenant names centrally. Before reusing a pre-Week-10 data directory, verify ownership or rebuild from trusted sources. Historical header-selected records have no authenticated provenance.

## Threats and controls

| Threat | Enforcement | Residual risk |
| --- | --- | --- |
| Impersonation or tenant spoofing | Pinned HS256, required claims, strict tenant syntax, no header override | Stolen tokens work until expiration. Every key holder can mint tokens. |
| Document enumeration or duplicate leakage | Tenant and document keys together, tenant deduplication, uniform 404 | Shared resource usage and timing can reveal activity. |
| Cross-tenant search | Qdrant must conditions, isolated BM25 corpus, candidate checks before fusion, reranker membership checks | Index freshness and correctly labelled records depend on trusted writers. |
| Graph escape | Tenant predicates on nodes and relationships plus returned-path checks | Graph provenance IDs require trusted import. Graph context is internal. |
| Confused agent | Separate runtime scope, state comparison and evidence validation | Offline job entrypoints require a trusted caller. |
| Instruction override or forged citation | Strict inputs, phrase screening, strict provider output, prompt-local source allowlist | Text patterns can be evaded or overblock. Structured citation membership cannot prove entailment or authenticate free-form prose. |
| Secret leakage | Masked configuration, generic API errors, generated answer and agent evidence screening | Raw authorized chunks can contain sensitive data. Configured external providers receive questions and selected excerpts before output checks. |
| Resource exhaustion | Existing file, parser, result and prompt bounds | Multipart parsing can begin before authentication. No per-tenant rate limits. |

## Test matrix

Run `uv run --locked pytest tests/security` for the focused suite. Fixtures use ephemeral keys, temporary SQLite, synthetic graph paths and deterministic provider responses.

| Scenarios | Tests | Expected result |
| --- | --- | --- |
| 1–8 | test_authentication | Valid token succeeds. Missing, malformed, unsigned, wrong algorithm, wrong signature, expired, wrong issuer or audience and missing claims fail with 401. Missing secret fails closed. |
| 9–12, 17 | test_two_tenants | Header and form conflicts ignored. Both tenants list and search only their own uploads. Foreign metadata and chunk reads fail. |
| 13–14 | test_vector_filter_and_hybrid, test_missing_agent_scope_and_reranker | Inspect the outgoing Qdrant filter and reject mixed ranking results. Integration test_vectors also runs an in-memory index. |
| 15–16 | test_graph_and_agent, test_missing_agent_scope_and_reranker | Reject a foreign edge and missing or conflicting tool scope. Prompt text cannot select a tenant. |
| 18–20 | test_input, integration/test_query.py | Blank, oversized, override and invalid structured requests return 422. |
| 21–23 | test_output, unit/test_rag.py | Schema violations, unauthorized or omitted sources and credential-like content produce controlled failures. |

Live Neo4j and model tests are opt-in. Local Qdrant exercises filtering without a server payload index. The offline demo requires no cloud services.

## Production priorities

1. Terminate TLS, isolate database ports and operational endpoints, protect metrics, disable public docs and enforce request size and rate limits at ingress.
2. Move signing out of the application trust domain. Use managed identity, asymmetric verification, rotation, short lifetimes and revocation. Add role and document permissions and tenant lifecycle controls.
3. Isolate parsers, scan uploads, encrypt stores and backups, reconcile deletions across indexes and verify graph source ownership against a canonical catalog.
4. Restrict provider egress and retention, classify sensitive inputs, redact logs and traces, and audit tenant access without recording tokens or evidence text.
5. Exercise live database isolation, concurrency, replay and adversarial prompts in staging. Monitor denials and investigate unexpected scope mismatches.
