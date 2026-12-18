#!/usr/bin/env bash
set -euo pipefail
base=${APP_BASE_URL:-http://127.0.0.1:8000}
base=${base%/}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
check() {
    local label=$1
    shift
    if "$@"; then echo "PASS $label"; else echo "FAIL $label" >&2; exit 1; fi
}
check "GET /health/live" curl -fsS --max-time 10 -D "$tmp/headers" -o "$tmp/health" "$base/health/live"
check "live" grep -Eq '"status"[[:space:]]*:[[:space:]]*"alive"' "$tmp/health"
check X-Request-ID grep -Eiq '^x-request-id: [[:alnum:]_.-]+' "$tmp/headers"
case "${OBSERVABILITY_ENABLED:-true}" in
    false|False|FALSE|0|off|no) ;;
    *) check X-Trace-ID grep -Eiq '^x-trace-id: [0-9a-f]{32}[[:space:]]*$' "$tmp/headers" ;;
esac
check "GET /metrics" curl -fsS --max-time 10 -o "$tmp/metrics" "$base/metrics"
for name in http_requests_total http_request_duration_seconds_count; do
    check "$name" grep -E "^$name[{].*route=\"/health/live\"" "$tmp/metrics"
done
