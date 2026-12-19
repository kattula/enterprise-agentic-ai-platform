# Week 15 · Local performance engineering

Follow the [setup and exact commands](../../performance/README.md) to reproduce
the runs and generate reports. No platform routes or deployments change.

## Architecture and scope

A single headless Locust process runs closed-loop HttpUsers. Each issues one
named request then waits uniformly between 0.5 and 1.5 seconds. Requests use
a 10-second socket timeout. HTTP 200 and valid response JSON are required.
Failures use fixed labels or status codes without document or token content.

- GET /health/live checks status alive and measures the HTTP and middleware path.
  GET /health/ready checks storage separately during setup.
- POST /api/v1/query accepts a question, optional top_k, filters, retrieval_mode
  and retrieval_debug. The client validates answer and citations. The bearer
  JWT determines the tenant. Sparse BM25 uses the ingestion repository.
  Dense search uses embeddings and Qdrant. Hybrid combines ranked candidates
  and can add reranking. No standalone retrieval endpoint exists.
- The query handler chooses its own generation provider. This experiment does
  not exercise the inference gateway, LLMOps quality gates or Kubernetes.
  Use local metrics and traces to investigate bottlenecks alongside Locust.

Locust writes CSV snapshots and HTML. The offline Python report reads the
aggregate row directly and cross-checks counts against individual endpoints.
Success equals total minus failed. Failure percentage is 100 × failed / total.
RPS is Locust's average completed requests per second including failures.
Latency measures client HTTP elapsed milliseconds including response transfer.
Average and maximum use raw timings. p50, p95 and p99 approximate the times
at or below which 50%, 95% and 99% of requests completed. Locust buckets
timings, so percentile values are rounded. Never average endpoint percentiles.

## Local measurements

Linux x86_64, Intel Core i7-12700H, Python 3.12.16, Locust 2.48.0,
one Uvicorn process and generator sharing the host over IPv4 loopback.
Fresh temporary SQLite storage, fake provider, reranking disabled.
Both runs used five users spawning at one per second, including startup.

| Run | Requests | Failed | RPS | Mean ms | p50 ms | p95 ms | p99 ms | Max ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Health smoke 30s | 141 | 0 | 4.76 | 2.28 | 2 | 3 | 7 | 13.25 |
| Sparse query check 10s | 37 | 0 | 4.20 | 4.86 | 4 | 7 | 17 | 17.81 |

The empty tenant exercises the insufficient-evidence path. No populated
retrieval or model generation performance can be inferred. An initial
sandbox attempt failed at transport and is excluded from the successful
loopback runs. Baseline (10 users, 2/s, 60s), ramp (25, 5/s, 90s),
full RAG smoke, hybrid retrieval and saturation are **not yet measured**.

For capacity studies fix the revision, CPU limits, worker count, telemetry,
corpus, tenant mix, query distribution, model versions and cache state.
Seed synthetic test documents, verify citations, warm up separately, then
repeat each profile. Compare steady intervals in history with whole-run
summaries. Check errors, CPU, memory, queues and dependency saturation.
Closed-loop users slow down when the server stalls. Think time limits offered
load. Virtual users represent concurrent clients, never registered users or DAU.
Small samples make tail estimates unstable. Local results cannot guarantee
production SLOs across network hops, real data, contention or failures.

## Illustrative planning

Select sustainable per-instance RPS only after repeated stable runs meet
explicit latency and error budgets. The CLI substitutes observed average RPS
as a hypothetical sustainable rate. This is an illustrative sensitivity
calculation without cloud validation. For peak P, sustainable S and target
utilization U in (0, 1], use

- Effective RPS per replica E = S × U. Reserved fraction = 1 − U.
- Required replicas N = ceil(P / E). Effective capacity at n replicas = n × E.
- Effective headroom after rounding = N × E − P RPS.

Scaling assumes identical independent replicas. Verify shared database limits,
provider quotas, autoscaler delay and replica loss before sizing infrastructure.

All prices are supplied in USD by the operator. Let H be the replica-hour
price and L the blended LLM cost per incoming request, including requests
that skip generation. Local fake generation can use zero.

- Hourly compute = N × H. Monthly compute = hourly compute × 730.
- The CLI assumes continuous peak demand Q = P × 3600 × 730 requests.
  For a different monthly volume pass Q directly to performance.cost.estimate.
- Monthly LLM = Q × L. Monthly total = monthly compute + monthly LLM.
- Cost per 1,000 requests = 1000 × monthly total / Q.

Vector database, storage, network, monitoring and other services are excluded.
No cloud prices or currency conversions are built in.

## Principal Architect interview prompts

- How would a fast empty result distort a RAG benchmark? Require evidence
  coverage and compare quality gates alongside tail latency.
- How would you distinguish generator saturation from a service bottleneck?
  Inspect both hosts and compare client latency with server spans.
- When would another replica fail to improve throughput? Check shared
  retrieval latency and model quotas before applying the linear formula.
- How does pricing change under bursty demand? Separate peak provisioning
  from monthly volume and vary token usage and generation frequency.
