#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
api=http://127.0.0.1:${DEMO_PORT:-8000}/api/v1
tenant=week4-demo
for file in examples/week4/*.txt; do
    curl -fsS -H "Authorization: Bearer ${TOKEN:?Set TOKEN for week4-demo}" -F "file=@$file;type=text/plain" "$api/documents"
    echo
done
uv run --locked python scripts/index_chunks.py --tenant "$tenant"
for question in "What is the emissions reduction target at Alder Works?" "How many approvals does Harbor Bank require for large wire transfers?"; do
    curl -fsS -H "Authorization: Bearer ${TOKEN:?Set TOKEN for week4-demo}" --json "{\"question\":\"$question\",\"top_k\":1}" "$api/query"
    echo
done
