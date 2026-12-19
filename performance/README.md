# Local performance suite

Run from the repository root using Bash, uv, Python 3.12+ and the locked dev
group including Locust. The [Week 15 notes](../docs/performance/week15.md)
describe measurements, methodology, capacity and cost.

## Start an isolated API

Use a clean local checkout without production settings or proxy tunnels.
The following commands use one shell, a fresh test tenant key, empty storage,
one Uvicorn worker and the fake provider. Keep shell tracing off.

```bash
uv sync --locked --dev
source .venv/bin/activate
umask 077
export APP_JWT_SECRET="$(python -c 'import secrets; print(secrets.token_hex(32))')"
export APP_JWT_ISSUER=platform-local APP_JWT_AUDIENCE=platform-api
export PERF_HOST=http://127.0.0.1:18765
export INGESTION_DATA_DIR="$(mktemp -d)"
LLM_PROVIDER=fake RERANKER_ENABLED=false RETRIEVAL_MODE=sparse \
  QDRANT_URL=http://127.0.0.1:6333 OTEL_EXPORTER_OTLP_TRACES_ENDPOINT='' \
  uvicorn enterprise_agentic_ai_platform.api.app:create_app --factory \
  --host 127.0.0.1 --port 18765 --no-access-log &
api_pid=$!
export PERF_TEST_TOKEN="$(python - <<'PY'
import os, time, jwt
print(jwt.encode(dict(sub="tester", tenant_id="perf", exp=int(time.time())+1800,
    iss="platform-local", aud="platform-api"), os.environ["APP_JWT_SECRET"],
    algorithm="HS256"))
PY
)"
unset APP_JWT_SECRET
```

Wait for Uvicorn startup, then verify the process and readiness. Stop if either
check fails. Use only the isolated server you just started.

```bash
kill -0 "$api_pid" && curl --noproxy '*' -fsS "$PERF_HOST/health/ready"
```

## Workloads

| Headless command | Users | Spawn/s | Duration |
|---|---:|---:|---:|
| `scripts/performance/run_smoke.sh` | 5 | 1 | 30s |
| `scripts/performance/run_baseline.sh` | 10 | 2 | 60s |
| `scripts/performance/run_ramp.sh` | 25 | 5 | 90s |

Each defaults to `health` (GET /health/live). The ramp spawns to a fixed
plateau. Select `rag` for POST /api/v1/query. The client requires explicit
confirmation that generation and all backends are local. It cannot verify
the server's provider setting. Use synthetic questions and test JWTs only.
The server checks signature, expiry, issuer, audience, subject and tenant.
Credentials go only on query requests.

```bash
scripts/performance/run_smoke.sh
PERF_LOCAL_FAKE=1 PERF_WORKLOAD=rag PERF_DURATION=10s scripts/performance/run_smoke.sh
PERF_LOCAL_FAKE=1 PERF_WORKLOAD=rag \
  PERF_QUERY_JSON='{"question":"What is the test policy?","top_k":2,"retrieval_mode":"sparse"}' \
  scripts/performance/run_baseline.sh
PERF_USERS=5 PERF_RATE=1 PERF_DURATION=30s PERF_OUTPUT=performance/results \
  scripts/performance/run_ramp.sh
```

`PERF_HOST` defaults to http://127.0.0.1:8000 and accepts HTTP loopback
(127.0.0.1 or localhost) with an optional port. Use positive integer counts
and a duration ending in s, m or h. Proxy environment settings and redirects
are disabled. Use the wrappers with stock Locust settings. Query JSON uses
the application's QueryRequest schema. Omitted or null retrieval mode selects
sparse. Dense and hybrid require pre-cached local models and a populated
local Qdrant collection. Keep remote providers and exporters disabled.

## Reports

Each invocation prints its unique directory under `performance/results`.
Keep private data in `performance/private` and custom output outside version
control. Inspect load.html, load_failures.csv, load_exceptions.csv and
load_stats_history.csv. A failure or zero completed requests returns nonzero.
Use the completed load_stats.csv for Markdown. In the same shell run

```bash
read -r -p 'Printed run directory? ' run
python -m performance.report --csv "$run/load_stats.csv" --output "$run/summary.md"
read -r -p 'Peak requests per second? ' peak
read -r -p 'Utilization fraction (0,1]? ' utilization
read -r -p 'USD per replica hour? ' hourly
read -r -p 'LLM USD per request (0 for local fake)? ' llm
python -m performance.report --csv "$run/load_stats.csv" \
  --peak-rps "$peak" --utilization "$utilization" \
  --replica-hourly-usd "$hourly" --llm-cost-per-request-usd "$llm" \
  --output "$run/plan.md"
```

Omit both price flags for capacity alone. Planning requires zero failures.
Stop the test API and clear the credential when finished.

```bash
kill "$api_pid"
unset PERF_TEST_TOKEN
python -m pytest tests/performance
```
