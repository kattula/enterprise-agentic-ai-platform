#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

fail() { echo "ERROR: $*" >&2; exit 1; }
[[ $# == 0 || ( $# == 1 && $1 == --smoke ) ]] || fail "Usage: $0 [--smoke]"
for tool in kubectl python3; do
  command -v "$tool" >/dev/null || fail "Install $tool"
done
python3 -c 'import yaml' || fail "Install PyYAML or activate the project virtualenv"
work=$(mktemp -d)
pid=
cleanup() {
  if [[ -n $pid ]]; then
    kill "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
  fi
  rm -rf "$work"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

kubectl kustomize infra/kubernetes/base > "$work/base"
kubectl kustomize infra/kubernetes/overlays/local > "$work/local"
python3 -E - "$work" <<'PY'
import sys
from pathlib import Path
import yaml

name = "enterprise-ai-api"
for variant, maximum in [("base", 3), ("local", 1)]:
    docs = list(yaml.safe_load_all((Path(sys.argv[1]) / variant).read_text()))
    objects = {item["kind"]: item for item in docs}
    assert len(objects) == len(docs) == 6
    assert objects["Namespace"]["metadata"]["name"] == "enterprise-ai"
    for kind in ("ServiceAccount", "ConfigMap", "Deployment", "Service",
                 "HorizontalPodAutoscaler"):
        meta = objects[kind]["metadata"]
        assert meta["name"] == name and meta["namespace"] == "enterprise-ai", kind
    deployment = objects["Deployment"]["spec"]
    template = deployment["template"]
    service = objects["Service"]["spec"]
    selector = deployment["selector"]["matchLabels"]
    assert selector == service["selector"] == template["metadata"]["labels"]
    assert selector["app.kubernetes.io/name"] == name
    assert service["type"] == "ClusterIP"
    pod = template["spec"]
    assert pod["serviceAccountName"] == name
    api = pod["containers"][0]
    assert api["envFrom"][0]["configMapRef"]["name"] == name
    assert api["image"] == "enterprise-agentic-ai-platform:week14"
    port = service["ports"][0]
    assert port["port"] == api["ports"][0]["containerPort"] == 8000
    assert port["targetPort"] == api["ports"][0]["name"] == "http"
    for probe, route in [("startup", "live"), ("liveness", "live"), ("readiness", "ready")]:
        assert api[probe + "Probe"]["httpGet"] == {"port": "http", "path": "/health/" + route}
    hpa = objects["HorizontalPodAutoscaler"]["spec"]
    assert hpa["scaleTargetRef"]["name"] == name
    assert hpa["minReplicas"] == deployment["replicas"] == 1
    assert hpa["maxReplicas"] == maximum
    assert hpa["metrics"][0]["resource"]["target"]["averageUtilization"] == 70
    print(variant, "manifest checks passed")
PY

if command -v terraform >/dev/null; then
  (
    cd infra/terraform/kubernetes
    terraform fmt -check -diff
    terraform init -backend=false -input=false
    terraform validate
  )
else
  echo "Terraform missing, skipping governance checks" >&2
fi
[[ ${1:-} == --smoke ]] || exit 0
command -v curl >/dev/null || fail "Install curl for --smoke"
kubectl get namespace enterprise-ai || fail "Check cluster access and apply the local overlay first"
k=(kubectl -n enterprise-ai)
api=enterprise-ai-api
"${k[@]}" rollout status "deployment/$api" --timeout=240s
"${k[@]}" get service "$api"
"${k[@]}" wait endpointslice -l "kubernetes.io/service-name=$api" \
  --for='jsonpath={.endpoints[0].conditions.ready}=true' --timeout=30s
"${k[@]}" port-forward "service/$api" :8000 --address 127.0.0.1 >"$work/log" 2>&1 &
pid=$!
for attempt in {1..50}; do
  port=$(sed -n 's/^Forwarding from 127\.0\.0\.1:\([0-9]*\) .*/\1/p' "$work/log")
  [[ -n $port ]] && break
  kill -0 "$pid" 2>/dev/null || break
  sleep 0.2
done
[[ -n $port ]] || { cat "$work/log" >&2; fail "Port-forward failed"; }
for route in live ready; do
  curl -fsS --max-time 10 "http://127.0.0.1:$port/health/$route"
  echo
done
