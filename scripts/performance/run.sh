#!/usr/bin/env bash
set -euo pipefail
umask 077
root="$(cd "$(dirname "$0")/../.." && pwd)"
host="${PERF_HOST-http://127.0.0.1:8000}"
users="${PERF_USERS-$1}"
rate="${PERF_RATE-$2}"
duration="${PERF_DURATION-$3}"
workload="${PERF_WORKLOAD-health}"
out="${PERF_OUTPUT-$root/performance/results}"
if ! [[ "$users" =~ ^[1-9][0-9]*$ && "$rate" =~ ^[1-9][0-9]*$ &&
        "$duration" =~ ^[1-9][0-9]*[smh]$ && "$workload" =~ ^(health|rag)$ &&
        "$host" =~ ^http://(localhost|127\.0\.0\.1)(:[0-9]{1,5})?$ ]]; then
    echo "Invalid local profile settings" >&2
    exit 2
fi
mkdir -p -- "$out"
run="$(mktemp -d -- "$out/$workload-XXXXXXXX")"
echo "Reports in $run"
exec locust -f "$root/performance/locustfile.py" --headless \
    --host "${host/localhost/127.0.0.1}" --users "$users" --spawn-rate "$rate" \
    --run-time "$duration" --tags "$workload" --exit-code-on-error 1 \
    --csv "$run/load" --html "$run/load.html"
