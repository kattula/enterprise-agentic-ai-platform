#!/usr/bin/env bash

set -euo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:8000}"

echo "Waiting for application readiness..."

curl --fail --silent --show-error \
    --retry 15 \
    --retry-delay 2 \
    --retry-connrefused \
    --retry-all-errors \
    --max-time 5 \
    "${BASE_URL}/health/ready"

echo

echo "Testing liveness..."

curl --fail --silent --show-error \
    "${BASE_URL}/health/live" \
    | python3 -c \
    'import json, sys; assert json.load(sys.stdin)["status"] == "alive"'

echo "Testing readiness..."

curl --fail --silent --show-error \
    "${BASE_URL}/health/ready" \
    | python3 -c \
    'import json, sys; assert json.load(sys.stdin)["status"] == "ready"'

echo "Testing platform information..."

curl --fail --silent --show-error \
    "${BASE_URL}/api/v1/info" \
    | python3 -c \
    'import json, sys; data = json.load(sys.stdin); assert data["name"] and data["version"]'

# Week 3 ingestion smoke
API_PATH="${BASE_URL}/api/v1/documents"
SAMPLE=$(mktemp --suffix=.txt)
trap 'rm -f "$SAMPLE"' EXIT
printf 'Synthetic ingestion smoke %s\n' "$(date +%s%N)" > "$SAMPLE"
UPLOAD=$(curl -fsS --max-time 30 "$API_PATH" \
    -H "Authorization: Bearer ${SMOKE_TOKEN:?Set SMOKE_TOKEN}" \
    -F "file=@${SAMPLE};type=text/plain")
DOCUMENT_ID=$(printf '%s' "$UPLOAD" | python3 -c \
    'import json,sys; d=json.load(sys.stdin); assert d["status"]=="completed" and d["chunk_count"]>0; print(d["document_id"])')
curl -fsS --max-time 10 "$API_PATH/$DOCUMENT_ID/chunks" \
    -H "Authorization: Bearer ${SMOKE_TOKEN:?Set SMOKE_TOKEN}" | python3 -c \
    'import json,sys; assert json.load(sys.stdin)["items"]'
DUPLICATE=$(curl -fsS --max-time 30 "$API_PATH" \
    -H "Authorization: Bearer ${SMOKE_TOKEN:?Set SMOKE_TOKEN}" \
    -F "file=@${SAMPLE};type=text/plain")
printf '%s' "$DUPLICATE" | python3 -c \
    'import json,sys; d=json.load(sys.stdin); assert d["duplicate"] is True and d["document_id"]==sys.argv[1]' "$DOCUMENT_ID"

echo "All smoke tests passed."