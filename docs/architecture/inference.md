# Week 13 — Model inference architecture

Chat clients need stable model choices when endpoints change or become
unavailable. The service must bound waiting time, protect tenant context and
distinguish recoverable failures from invalid or unauthorized requests.

## Components and contracts

```mermaid
flowchart LR
  C[Client] --> A[FastAPI and JWT authentication]
  A --> G[Guardrails and inference gateway]
  G --> R[ModelRouter.resolve]
  Y[Routing YAML and environment] --> R
  R --> P[Provider registry]
  P --> V[VLLMProvider]
  P --> B[OpenAI-compatible backup]
  V --> H[Shared HTTP adapter]
  B --> H
  G --> O[Week 11 telemetry]
```

The async InferenceProvider protocol takes an immutable InferenceRequest, the
server-selected model and a trusted TenantScope. Each attempt returns a
Completion with text and optional usage or raises a classified error. The
gateway adds the selected provider, configured model ID, profile, elapsed
milliseconds, attempt and retry counts and fallback flag. Usage describes
only the successful completion. Missing counts remain null.

ModelRouter.resolve returns ordered candidates for fast, balanced or quality.
The first entry is primary. Later entries are fallbacks in list order.
The loader rejects duplicate YAML keys, unknown references, missing routes,
repeated candidates, invalid endpoints and missing model mappings. The API
caches a validated gateway on first use. Restart after configuration changes.

## Request sequence and failure policy

```mermaid
sequenceDiagram
  participant C as Caller
  participant A as API
  participant G as Gateway
  participant P as vLLM
  participant B as Backup
  C->>A: Bearer token, profile and messages
  A->>A: Authenticate and validate input
  A->>G: Request and trusted context
  G->>G: Resolve profile and start deadline
  G->>P: Attempt 1
  P-->>G: Timeout
  G->>G: Wait 100 ms
  G->>P: Attempt 2
  P-->>G: Timeout
  G->>B: Attempt 3 with same context
  B-->>G: Completion
  G->>G: Check output
  G-->>A: 3 attempts, 1 retry, fallback used
  A-->>C: HTTP 200 and metadata
```

The shipped policy allows two attempts per provider. Each has five seconds.
One 22-second monotonic deadline covers all attempts and sleeps. Exponential
backoff starts at 100 ms and caps at two seconds. A provider switch counts
as an attempt. Only repeats on the same provider increment retry_count.

HTTP 429, 502, 503, 504 and ordinary network failures are transient.
Timeouts have a separate classification. Only classes listed in fallback_on
may switch providers after retries. Authentication, certificate errors,
unsupported requests, malformed successful responses and blocked output stop
processing. The API returns sanitized errors for invalid input (422), missing
or invalid credentials (401), unavailable configuration (503), upstream
failure including candidate exhaustion (502) and overall deadline expiry (504).

## Configuration and optional live use

Run from the repository root. Export the Week 13 variables in
[.env.example](../../.env.example) into the API process. The inference loader
reads process environment variables directly. For example, if one model is
served at each endpoint, all three aliases can point to it.

```bash
export VLLM_BASE_URL=http://127.0.0.1:8001/v1
export VLLM_FAST_MODEL=local VLLM_BALANCED_MODEL=local VLLM_QUALITY_MODEL=local
export BACKUP_BASE_URL=http://127.0.0.1:8002/v1
export BACKUP_FAST_MODEL=standby BACKUP_BALANCED_MODEL=standby BACKUP_QUALITY_MODEL=standby
uv run python -m enterprise_agentic_ai_platform.inference config-check
```

Replace local and standby with actual served names. Use private secret
injection for VLLM_API_KEY and BACKUP_API_KEY when required. Empty keys omit
Authorization. Use HTTPS outside local development. Both providers in
[routing.yaml](../../configs/inference/routing.yaml) need configuration.
Without endpoint or model variables, config-check validates the template
against synthetic values. Neither mode probes connectivity or model availability.

VLLMProvider inherits the shared adapter. It appends /chat/completions to
the supplied base URL, sends a non-streaming POST with a 512-token output
limit and parses the first message and optional usage. It accepts one choice
and at most 256 KiB of uncompressed response data. No model is downloaded.

Only with real approved endpoints configured, start the existing API with
[Week 10 authentication](security-guardrails.md#local-verification) and a
valid token in TOKEN. This call can incur charges.

```bash
curl -X POST http://127.0.0.1:8000/api/v1/inference/generate \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"profile":"fast","messages":[{"role":"user","content":"Define latency."}]}'
```

## Security and observability

Only user and assistant roles are public. Up to 32 trimmed messages share
APP_MAX_QUERY_LENGTH including newline separators. Week 10 checks input
and output. Extra fields including tenant IDs and URLs are rejected.
JWT identity stays in the service across retries. Neither JWTs nor tenant
IDs are forwarded. All configured destinations must be approved for all
tenants using this deployment. Use separate deployments for different trust
boundaries. Treat provider IDs and model names as public metadata.

Week 11 correlates inference_finished events with request and trace IDs.
Events include profile, model alias, provider, elapsed time, attempt count,
fallback and error class. The inference.generate span omits exception text.
Existing HTTP metrics cover route duration and status. Keep transport debug
logging disabled. Prompts, outputs and credentials do not belong in telemetry.

## Offline verification

```bash
uv run python -m enterprise_agentic_ai_platform.inference demo --test-mode
uv run python -m enterprise_agentic_ai_platform.inference demo --test-mode --simulate primary-timeout
uv run python -m enterprise_agentic_ai_platform.inference demo --test-mode --simulate primary-503
uv run python -m enterprise_agentic_ai_platform.inference demo --test-mode --simulate all-fail
uv run pytest -q tests/unit/test_inference.py tests/integration/test_inference.py
```

MockTransport simulates HTTP, including immediate timeout exceptions.
The last demo exits 1 after four attempts. Tests also exercise cancellation
with a sleeping provider and deadline expiry during backoff.

## Tradeoffs and limitations

A remote server may finish before the connection fails. Retrying can duplicate
inference and billing. Cancellation cannot undo remote execution. Only complete
non-streaming results are supported. Per-attempt clients isolate cookies and
avoid shared lifecycle state at the cost of connection reuse. The service
does not schedule GPUs, measure output quality or guarantee equivalent answers
from different models. Week 12 binds synchronous grounded RAG candidates.
Its YAML utilities are shared, while promotion decisions remain separate.
A synthetic PASS provides no evidence of deployment eligibility.
