# Week 11 — Observability and OpenTelemetry

The goal is to locate slow or failing requests and follow real AI operations
without capturing document text or prompts. The existing FastAPI factory installs
instrumentation once per app. Authentication, tenant scope, validation and
ingestion stay in the existing handlers.

## Components

```mermaid
flowchart LR
    Client -->|traceparent and optional request ID| FastAPI
    FastAPI --> Middleware[Request context and timing]
    Middleware --> Routes[Existing protected routes and health]
    Routes --> AI[Ingestion, retrieval and generation]
    FastAPI --> SDK[OpenTelemetry SDK]
    AI --> SDK
    Jobs[Offline agent and GraphRAG jobs] --> SDK
    SDK --> Batch[Batch processor and filtered OTLP exporter]
    Batch -->|HTTP protobuf| Jaeger
    Middleware --> Logs[JSON on stderr]
    Middleware --> Registry[Prometheus registry]
    Scraper -->|GET /metrics| Registry
```

```mermaid
sequenceDiagram
    participant C as Client
    participant F as FastAPI server span
    participant M as Request middleware
    participant Q as Query handler
    participant R as Retrieval pipeline
    participant G as OpenAI provider
    C->>F: POST /api/v1/query with traceparent
    F->>M: Activate server span
    M->>Q: Bind request ID
    Q->>Q: Authenticate and validate tenant and query
    Q->>R: rag.retrieve
    opt Dense retrieval
        R->>R: rag.embed
    end
    opt Cross-encoder selected
        R->>R: rag.rerank
    end
    R-->>Q: Ranked hits
    opt Sufficient evidence and OpenAI configured
        Q->>G: rag.generate
        G-->>Q: Result
    end
    Q-->>M: Response
    M-->>C: Status and correlation headers
    M->>M: Log completion, reset context and observe latency
    F->>F: End span and queue optional export
```

## Local verification

From the repository root, start a disposable Jaeger instance using the
[Jaeger getting started guide](https://www.jaegertracing.io/docs/latest/getting-started/)
with only the UI and HTTP collector bound to loopback.

```bash
docker run --rm --name week11-jaeger -d \
  -p 127.0.0.1:16686:16686 -p 127.0.0.1:4318:4318 \
  cr.jaegertracing.io/jaegertracing/jaeger:2.23.0
uv sync --locked --dev
export OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=http://127.0.0.1:4318/v1/traces
scripts/run-local.sh
```

The equivalent factory command is

```bash
uv run --locked uvicorn enterprise_agentic_ai_platform.api.app:create_app \
  --factory --host 127.0.0.1 --port 8000 --no-access-log
```

In a second terminal run

```bash
curl -i http://127.0.0.1:8000/health/live \
  -H 'X-Request-ID: req-demo' \
  -H 'traceparent: 00-11111111111111111111111111111111-2222222222222222-01'
curl -fsS http://127.0.0.1:8000/health/ready
curl -fsS http://127.0.0.1:8000/metrics | grep -E '^http_requests_total|^http_request_duration_seconds'
APP_BASE_URL=http://127.0.0.1:8000 scripts/smoke_observability.sh
uv run pytest -q tests/integration/test_observability.py
```

Match the response headers to stderr. After a batch interval, search for
`enterprise-agentic-ai-platform` or the returned trace ID in the
[Jaeger UI](http://127.0.0.1:16686). Use a fresh trace ID for each independent
experiment. Exercise the existing authenticated document or query workflow
to see child spans. Health checks exercise only the HTTP layer.
Stop the disposable collector with `docker stop week11-jaeger`.

## Configuration and correlation

Settings read environment variables and the existing .env file. Exported values
take precedence. Restart after configuration changes.

| Setting | Default and meaning |
| --- | --- |
| OBSERVABILITY_ENABLED | true enables SDK tracing. False leaves request IDs and logging available. |
| OTEL_SERVICE_NAME | enterprise-agentic-ai-platform |
| OTEL_EXPORTER_OTLP_TRACES_ENDPOINT | Empty by default disables network export. The example file selects HTTP/protobuf at http://127.0.0.1:4318/v1/traces. |
| METRICS_ENABLED | true enables HTTP observations and the existing metrics endpoint |
| LOG_FORMAT | json by default, text for development |
| APP_LOG_LEVEL | INFO by default |

A request ID identifies a single HTTP exchange. The middleware accepts 1–64
ASCII letters, digits, dots, underscores or hyphens and generates a req-prefixed
UUID otherwise. The same ID appears in request state, error responses and
`X-Request-ID`. Strip untrusted client IDs at the gateway and supply opaque IDs.
Never use these values for identity or authorization.

A W3C trace ID groups related spans across services. FastAPI instrumentation
extracts incoming traceparent using OpenTelemetry's default propagation.
Each operation has its own span ID. Only valid contexts yield `X-Trace-ID`.
Without a span the log IDs are null. Outbound HTTP clients are outside this slice.

```json
{"timestamp":"2026-12-18T10:00:00+00:00","level":"INFO","service":"enterprise-agentic-ai-platform","logger":"enterprise_agentic_ai_platform.observability.integration","message":"request_completed","request_id":"req-demo","trace_id":"11111111111111111111111111111111","span_id":"0123456789abcdef"}
```

The application formatter accepts fixed events and removes free-form arguments.
Exceptions retain type and function/line frames. Review new events before adding
them to the allowlist. Keep credentials, headers, queries, medical or personal
data, tenant content, raw files, prompts and completions out of telemetry.
The OTLP exporter allowlists operational attributes and omits automatic events
and status descriptions that can contain URLs or error text. Apply equivalent
controls to third-party loggers, proxies and any additional exporters.

## Measurements

| Series | Labels | Meaning |
| --- | --- | --- |
| http_requests_total | method, route, status_code | Counter including 404s and unhandled 500s |
| http_request_duration_seconds | method, route | Histogram of ASGI elapsed time through completion, including streaming and background work |

Use the histogram's _bucket, _sum and _count series. Templates bound route
cardinality. Unmatched paths share `unmatched` and unknown verbs share `OTHER`.
Scraping /metrics is excluded from HTTP measurements. Existing ingestion and
process collectors remain available. IDs and query strings never become labels.

Custom spans include ingestion.parse, ingestion.chunk, rag.embed, rag.retrieve,
rag.rerank, rag.generate, graph.retrieve, agent.route, agent.tool.execute and
guardrails.validate. Timings come from span timestamps. Attributes include
component, operation, applicable result_count and error.type. Failures set error
status before propagating to existing handlers. Stages run only when selected.
For a trusted offline job with an existing AgentService and authorized scope use

```python
from enterprise_agentic_ai_platform.core.config import get_settings
from enterprise_agentic_ai_platform.observability.tracing import trace_job

with trace_job(get_settings()):
    result = service.run(query, tenant_id=tenant_id)
```

## Troubleshooting and production limits

- If port 8000 is occupied, run `PORT=8011 scripts/run-local.sh` and
  `APP_BASE_URL=http://127.0.0.1:8011 scripts/smoke_observability.sh`.
- If a trace is missing, check the service name, sampling flag, full HTTP path,
  container network address and collector logs. A trace ID can exist without
  export. The bounded background queue can drop spans during outages.
- For disabled tracing, set `OBSERVABILITY_ENABLED=false` in both terminals.
  The smoke script requires metrics. A disabled endpoint returns 404.
- The registry is per process. Run one development worker. Before scaling,
  design per-worker scraping or Prometheus multiprocess collection.
- /metrics is unauthenticated. Deny public access at the reverse proxy,
  allow only internal scraper addresses or use authenticated ingress, and
  prevent direct public access to the app port. Disable metrics if unused.
- Configure one logging service per process. Providers are reused per service
  and endpoint until process exit. Use TLS, controlled sampling, retention
  limits and restricted collector access in production. Local Jaeger is ephemeral.

## Interview explanation

Start with the route histogram to find latency changes and use status counters
to check error rates. Follow a request ID from a support report to its trace ID
in the application log. The server span and its children show how much time
retrieval, reranking and generation took. Bounded labels keep metrics affordable,
and background export keeps collector availability out of the request path.
