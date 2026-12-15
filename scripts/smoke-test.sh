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

echo "All smoke tests passed."