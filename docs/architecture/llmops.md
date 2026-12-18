# Week 12 — LLMOps

A retrieval benchmark alone cannot tell a reviewer which prompt and generator
produced an answer. This layer makes the intended candidate explicit, checks
retrieval evidence and prevents a test pass from becoming a release approval.
It runs in the repository, without a serving process or changes to API routing.

## Components

```mermaid
flowchart LR
    YAML[Versioned YAML] --> P[Prompt registry]
    P --> R[Strict renderer]
    P --> M[Model registry]
    M --> B[Existing RAG provider binding]
    M --> G[Quality gate]
    W[Week 6 full report] --> A[Verify queries and aggregate]
    D[Golden queries and corpus] --> A
    A --> G
    F[Synthetic JSON] --> G
    Q[Reviewed policy] --> G
    G --> J[JSON decision]
```

## Prompt lifecycle and model registry

Add a new file under [configs/prompts](../../configs/prompts) for each change.
Keep published files intact. Review the wording, test both versions, change
the model pin and policy together, then evaluate. Roll back by restoring
the earlier pins. Frozen objects and unique ID/version pairs prevent in-memory
edits and duplicate registrations. Git review must enforce append-only history
across revisions. There is no automatic latest version.

Each artifact declares an ID, a numeric major.minor.patch version, description,
required variables and system and user templates. Python string.Template
performs one substitution pass. Use `$name` for a variable and `$$` for a dollar.
The declared names must equal the placeholders. Missing, blank, extra or
duplicate CLI inputs fail. Rendered text is a preview. The serving path still
uses the existing RAG system message and JSON source envelope.

[model_registry.yaml](../../configs/llmops/model_registry.yaml) contains a
nonempty models list. Each entry has a unique id, provider (fake or openai),
model_name, task (rag-answer), prompt with id and version, and generation.
FakeProvider takes an empty parameter mapping. OpenAI requires positive
max_tokens. Optional stage is demo, staging or production. Optional metadata
maps identifiers to descriptive strings. ModelRegistry supports list, get by ID
and unambiguous select by task and stage. ModelEntry.bind checks application
Settings before returning the existing provider. No command calls inference.

## Evidence and decisions

```mermaid
flowchart TD
    I[Read catalogs, policy and report] --> V{Valid and complete?}
    V -- No --> E[FAIL exit 2]
    V -- Yes --> C{Identity and thresholds match?}
    C -- No --> F[FAIL exit 1]
    C -- Yes --> T{Explicit test mode?}
    T -- Yes --> P[PASS exit 0 / ineligible]
    T -- No --> X[FAIL exit 1 / generation evidence unavailable]
```

The two [test fixtures](../../tests/fixtures/llmops) contain invented boundary
and failure cases. They provide no model performance evidence. Compact JSON
input requires source `synthetic`. The normalized report contains these fields.

| Field | Meaning |
| --- | --- |
| source | synthetic, week6-fixture or week6-live |
| run_id | Synthetic test ID or Week 6 commit and UTC timestamp |
| candidate | model_id, prompt with id and version, dataset version and retrieval mode |
| sample_count | All evaluated queries for that mode, including abstention cases |
| metrics | recall_at_5, mrr and p95_latency_ms |

With both `--model-id` and `--mode`, the input is a native Week 6 report.json.
The selected model and its registered prompt describe **intended** release
context. Week 6 records retrieval only. The adapter checks dataset and corpus
versions, hashes and counts against configs/evaluation.yaml, requires a passing
regression, checks ordered query IDs and tenants, recomputes scores from ranked
IDs and golden grades and compares the overall aggregate including latency.
Snapshots without queries fail. Recall@5 and MRR@10 use answerable queries.
P95 covers retrieval time across all queries. It excludes generation.

The [policy](../../configs/llmops/quality_gates.yaml) pins the entire candidate.
All limits are inclusive. The examples require at least 20 samples, recall@5
≥ 0.80, MRR@10 ≥ 0.65 and p95 ≤ 1500 ms. These illustrative portfolio
thresholds have no production SLO validation. Unknown policy keys, duplicate
keys, nonfinite values and missing metrics fail validation. Decisions contain
status, reasons, test_mode, deployment_eligible and the report when valid.
The optional output path must be new. A consumer must fail on missing output,
nonzero exit, test mode or false eligibility.

## Offline commands

Run from the repository root after `uv sync`.

```bash
llmops=(uv run python -m enterprise_agentic_ai_platform.llmops)
"${llmops[@]}" validate
"${llmops[@]}" list-prompts
"${llmops[@]}" list-models
"${llmops[@]}" render --id rag-answer --version 1.0.0 \
  --var 'question=Where is the guide?' --var 'context=In docs/'
policy=configs/llmops/quality_gates.yaml
fixture=tests/fixtures/llmops/evaluation_pass.json
"${llmops[@]}" gate --report "$fixture" --policy "$policy" --test-mode
# Expected exit 1
"${llmops[@]}" gate --report "$fixture" --policy "$policy"
bash scripts/smoke_llmops.sh
```

## Deployment check and enforcement

**Promotion is blocked.** CI validates the catalog and tests offline. The
existing fixture baseline and Docker smoke jobs cannot qualify a deployment.
For a separate protected release job, use a clean checkout of the candidate
SHA, the reviewed golden dataset and locally available embedding weights.
Week 6 live retrieval uses embedded indexes and may need a model download.
Run the following in Bash with the repository's application settings.

```bash
set -euo pipefail
uv sync --locked
evaluation=(uv run --locked python -m enterprise_agentic_ai_platform.evaluation.cli)
config=configs/evaluation.yaml
mkdir -p benchmarks/reports
out=$(mktemp -d benchmarks/reports/candidate.XXXXXXXX)
"${evaluation[@]}" validate --config "$config" --dataset datasets/evaluation/golden_v1.jsonl
"${evaluation[@]}" seed --config "$config"
"${evaluation[@]}" run --config "$config" --engine live --mode hybrid --output "$out"
uv run --locked python -m enterprise_agentic_ai_platform.llmops gate \
  --report "$out/report.json" --model-id local-demo --mode hybrid \
  --policy configs/llmops/quality_gates.yaml --output "$out/gate.json"
```

Even a successful live retrieval run reaches a blocked gate. Before enabling
promotion, evaluate the actual rendered prompt and selected generator, measure
answer quality and end-to-end latency, and verify signed provenance binding the
fresh run to the commit, model revision, prompt digest, dataset, policy and
deployable artifact. Report fields alone cannot prove authenticity or freshness.
Retain restricted audit artifacts and decisions with the workflow run ID.

Require CI quality and Docker checks in branch protection, require review of
prompt, policy and workflow changes, and prevent bypass. Once integrated,
require the deployment-quality job, make deployment depend on its success
and an eligible decision, and restrict the GitHub production environment to
approved branches with independent reviewers and protected secrets. Never
permit test-mode flags or user-supplied reports in that job.

Keep credentials out of YAML. Use public sample data for CLI rendering because
arguments and stdout can be recorded. Keep raw query results and tenant IDs
out of logs and telemetry. Preserve the API's tenant checks, guardrails and
Week 11 logging controls. Rendering alone gives no protection against prompt
injection.
