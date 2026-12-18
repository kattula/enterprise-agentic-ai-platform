# Week 10 security architecture

A caller could previously choose a tenant by header in development. All environments now use the same bearer dependency in the existing FastAPI factory. The application authorizes at tenant granularity. Members of one tenant share its documents.

```mermaid
flowchart TD
  Client -->|untrusted bearer and request| Auth[FastAPI HTTPBearer and PyJWT]
  Auth -->|verified subject and tenant| Scope[Frozen authenticated context]
  Scope --> Docs[Document routes]
  Docs --> DB[(Tenant files and SQLite)]
  Scope --> Query[Query validation]
  Query --> Dense[Qdrant tenant filter]
  Query --> Sparse[BM25 tenant corpus]
  Sparse --> DB
  Dense --> Fusion[RRF and optional reranking]
  Sparse --> Fusion
  Fusion --> Evidence[Checked tenant hits and prompt budget]
  Evidence --> Model[Fake or configured provider]
  Model --> Gate[Schema, secrets and citation checks]
  Gate --> Client
  Scope -. trusted internal caller .-> Agent[LangGraph runtime scope]
  Agent --> Fusion
  Scope -. trusted internal caller .-> Graph[GraphRAG]
  Graph --> Dense
  Graph --> Neo[(Neo4j scoped paths)]
```

## Request and storage boundaries

1. The dependency accepts one Authorization header. PyJWT pins HS256 and verifies the signature, expiration, issuer and audience. It requires a nonblank string subject and a storage-safe tenant ID. Only verified claims populate the immutable user and tenant context. No token issuance endpoint exists.
2. Upload, list, detail, chunk and query handlers pass the context tenant to existing interfaces. Extra multipart ownership fields and tenant headers have no effect. Strict query and filter models reject unknown fields. SQLite scopes deduplication, records, chunks and token cache by tenant. Raw paths include the tenant. Foreign IDs return the same 404 as missing IDs.
3. Qdrant requires an exact tenant payload match inside query_points alongside model and optional filters. Returned payloads are checked again. BM25 builds its corpus from completed SQLite chunks for one tenant before scoring. Hybrid validates both branches before RRF. Reranking checks input scope and returned candidate membership. The pipeline validates final hits before debug information is built.
4. GraphRAGService.query_authenticated passes the context tenant into entity linking, vector retrieval and path retrieval. Parameterized Cypher scopes endpoints, every relationship and all intermediate nodes. GraphRetriever rejects mixed paths. Graph evidence is internal context, with no direct answer endpoint.
5. AgentService.run_authenticated supplies LangGraph runtime context separately from state. The tool rejects missing scope, conflicting state and foreign hits. Extractive answers use only checked evidence. No agent or graph HTTP routes exist. The offline run and query APIs accept trusted job configuration only. Never bind these arguments directly to HTTP or model inputs.

## Guardrails and errors

Questions are trimmed and checked against APP_MAX_QUERY_LENGTH and the existing 4096-character ceiling. Basic override phrases and role markers are rejected. Internal graph and agent calls retain the 4096 ceiling. The API returns generic 422 errors for invalid inputs. Missing or invalid credentials return 401 with a Bearer challenge. Unconfigured signing returns 503 for presented tokens. Health and readiness report process and storage status independently.

The RAG service checks scope before building a bounded prompt. It validates strict generation fields, checks credential and traceback patterns and resolves each citation against chunks actually included in this prompt. Document IDs and metadata come from the retrieval records. No evidence or an explicit empty abstention returns insufficient evidence. Bad output fails with 502, unavailable retrieval with 503 and upstream timeout with 504. HTTP debug tracebacks are disabled. Raw document downloads through the chunk API remain faithful to authorized uploads.

## Local verification

From the repository root with Python 3.12 and uv, run the offline checks.

```bash
uv sync --locked --dev
uv run --locked python scripts/security_demo.py
uv run --locked pytest tests/security
bash scripts/check.sh
```

The demo creates a random key and temporary storage, signs five-minute tokens and exercises the real API in process. Expect two successful policy lookups, foreign reads returning 404, bad authentication returning 401 and blank input returning 422.

For the older HTTP examples, run the following locally in a private shell. Use defaults for issuer and audience. Start the API with the same exported environment. If using two shells, supply the key through a private ignored .env file and mint the token where the key is exported. Refresh after five minutes.

```bash
export APP_JWT_SECRET="$(openssl rand -hex 32)"
export TOKEN="$(uv run --locked python -c '
import jwt, os, time
claims = dict(sub="local", tenant_id="week4-demo", iss="platform-local",
              aud="platform-api", exp=int(time.time()) + 300)
print(jwt.encode(claims, os.environ["APP_JWT_SECRET"], algorithm="HS256"))')"
export SMOKE_TOKEN="$TOKEN"
uv run --locked uvicorn enterprise_agentic_ai_platform.api.app:create_app --factory --host 127.0.0.1
```

Use synthetic data. Treat local signing access as authority over every tenant. See the [threat model](../security-threat-model.md) before deployment.
