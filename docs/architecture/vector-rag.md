# Week 4 vector RAG

## Write path

The [ingestion pipeline](document-ingestion.md) still owns validation, deduplication, storage and completion. The index command reads ingestion.db from the configured ingestion directory. It joins chunks and completed documents on both tenant and document ID, then pages by chunk ID. A read transaction ends before model inference starts. Concurrent completions can fall behind the cursor. Run the command again after ingestion finishes.

Each batch uses the CPU Sentence Transformers adapter. BGE accepts 512 tokens including special tokens and the search instruction on questions. The adapter checks the tokenizer before encoding. An oversized chunk stops the batch. Inspect the source and use smaller chunks on a fresh ingestion dataset if necessary. Character limits alone cannot guarantee a token count. Earlier successful batches remain searchable.

The indexer writes normalized 384-dimensional vectors with the full ChunkRecord payload and embedding model. UUIDv5 keys include tenant, document, chunk and model. Upserts wait for Qdrant and can be repeated. Collection setup verifies an unnamed cosine vector and checks the tenant index type before requesting a keyword index. A mismatch requires a compatible new collection and reindexing. Use a separate collection per SQLite dataset and embedding revision. No automatic removal or reconciliation runs.

## Read path

FastAPI resolves the tenant and validates the question and top_k. The synchronous route loads BGE on first use and reuses it. The Retriever protocol returns ranked hits. Qdrant filters by tenant and model before returning hits and applies RAG_MIN_SCORE. The service checks ownership again. The default threshold is a starting configuration with no measured relevance guarantee.

The context builder packs whole chunks in rank order and skips oversized ones. It reserves the output allowance, system and user prompt bytes and 32 tokens for chat framing. One token per UTF-8 byte is a conservative estimate for byte-level BPE. Set LLM_CONTEXT_WINDOW and LLM_MAX_OUTPUT_TOKENS to match the selected deployment and allow for its tokenizer and chat template. RAG_MAX_CONTEXT_TOKENS further limits serialized evidence.

The provider receives the question and source text as JSON. The system prompt defines these as untrusted data. The fake provider returns the first excerpt. The OpenAI-compatible provider posts to LLM_BASE_URL/chat/completions and expects a JSON string containing answer and citations (an array of chunk IDs) in the first message. The service resolves only admitted IDs to document ID, chunk ID, page, section and score. This checks provenance only. It cannot establish factual entailment or eliminate prompt injection.

## Failure behavior

| HTTP | Meaning |
| --- | --- |
| 200 | Answer and citations, or Insufficient evidence. with an empty list for no hits, no fitting context or provider abstention |
| 400 / 422 | Invalid tenant syntax, missing header, invalid body, top_k or token limit |
| 403 | Trusted tenant identity required outside development and testing |
| 502 | Provider failure, malformed output or invalid citations |
| 503 | Model or Qdrant unavailable, invalid collection or payload |
| 504 | Upstream transport timeout |

Errors include a request ID. Health and readiness retain their Week 3 scope. They do not probe retrieval or generation. The Qdrant and LLM timeout settings bound transport operations. They do not bound first-time downloads or CPU inference.

## Trust boundaries

Use synthetic data on loopback. Anyone with access can choose another demo tenant. Qdrant stores plaintext excerpts and has no authentication in this Compose setup. Keep both services private. The staging and production routes deny tenant operations until a trusted identity dependency is available. An external LLM receives selected text and questions. Configure only an approved endpoint and supply credentials through the environment.

See [ADR 0006](../adr/0006-vector-index.md) and [ADR 0007](../adr/0007-grounded-query.md).

## Week 5 extensions

Dense retrieval remains the default. See [hybrid retrieval](hybrid-retrieval.md)
for optional modes, BM25 refresh, debug output and score interpretation.
