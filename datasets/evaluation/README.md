# Synthetic retrieval dataset v1

These hand-written examples describe fictional organizations. They contain no
customer records. Each nonblank UTF-8 line is one JSON object.

- `documents.jsonl` has 16 short passages, eight each for `green` and `blue`.
  Each has a globally unique, stable `document_id`, a `tenant_id` and `text`.
- `golden_v1.jsonl` has 26 unique `query_id` values. Required fields also
  include `text`, `tenant_id`, `category`, `difficulty` (easy, medium or hard)
  and `relevant_document_ids`. Optional fields are `reference_answer`,
  `metadata` and `judgments`, a list of objects with `document_id` and
  integer `grade`. Zero means irrelevant, 1 relevant, 2 supporting and 3
  primary. Unspecified positives default to 1, all other documents to zero.
  Positive grades must agree with the ID list. Every label must be local.

We wrote the passages first, then asked direct questions and paraphrased
them, including acronyms and near misses such as SEC-24 versus SEC-42.
Repeated questions probe different reserve requirements and key rotation
intervals by tenant. Of 24 answerable questions, four require two documents.
In those cases the first topic has primary weight and the second supporting
weight. The last two questions deliberately have no local evidence. Returning
a local distractor fails abstention. Returning a foreign document fails security.

The IDs and grades are human-authored expectations. Measured rankings appear
only in generated reports. This small set has no independent adjudication,
long-document stress cases or representative traffic distribution. It cannot
establish a production service objective.

Keep v1 immutable for comparisons. Add new IDs without recycling old ones,
review labels against the source tenant, save a new versioned file and update
the paths and versions in `configs/evaluation.yaml`. Validate, reseed after
corpus changes, review per-query differences and create a fresh baseline.
Byte-level SHA-256 also detects edits that leave the version unchanged.
