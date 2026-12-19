# Week 14 — Running the API on Kubernetes

## Problem and scope

How can an interviewer reproduce API startup, observe routing and inspect
resource governance without a cloud account? Run the existing Weeks 1–13
image on one local kind node and validate optional admission policies separately.
The demo covers HTTP health and ephemeral ingestion storage. It excludes managed
clusters, multi-region deployment, public ingress, durable storage, full RAG
execution and high availability.

```mermaid
flowchart LR
  Build[Docker build] --> Load[kind node image store]
  K[Kustomize] --> D[Deployment]
  K --> S[ClusterIP Service]
  K --> H[CPU HPA]
  H --> D
  M[metrics-server if installed] --> H
  T[Terraform] --> G[ResourceQuota and LimitRange]
  G -. admission .-> P
  Load --> P
  D --> P[FastAPI pod]
  C[Cluster client] --> S --> P
  U[Local kubectl port-forward] --> P
  A[ServiceAccount and ConfigMap] --> P
  P --> E[emptyDir SQLite and raw files]
  P -. optional .-> X[Qdrant / Neo4j / inference]
```

## Ownership and flow

Kustomize owns all six resources below. Render the directory as a unit because
Kustomize injects the namespace, pod labels and matching selectors.

| Object | Responsibility |
| --- | --- |
| Namespace `enterprise-ai` | Scopes names, access grants and quota. Network isolation requires separate policy. |
| ServiceAccount `enterprise-ai-api` | Pod identity with no added RBAC grants or mounted API token. |
| ConfigMap `enterprise-ai-api` | Supplies non-secret environment settings at container creation. Restart pods after changes. |
| Deployment `enterprise-ai-api` | Reconciles one replica via a ReplicaSet, with 30 seconds for shutdown. |
| Service `enterprise-ai-api` | ClusterIP port 8000 selects ready API pods on named port `http` (8000). |
| HorizontalPodAutoscaler `enterprise-ai-api` | Targets Deployment scale, bounded to 1–3 in base and 1–1 locally. |

Terraform owns only the namespace ResourceQuota and LimitRange. They govern
aggregate consumption and individual container defaults and maxima on admission.
The namespace must exist first. See the [policy budget and lifecycle](../../infra/terraform/kubernetes/README.md).
Separate owners prevent competing updates and independent state tracking of the same object.

After image loading and overlay application, the scheduler places the pod,
the kubelet starts the unchanged Docker CMD
`uvicorn enterprise_agentic_ai_platform.api.app:create_app --factory --host 0.0.0.0 --port 8000`,
and FastAPI lifespan initializes and checks the ingestion pipeline.
In-cluster clients can use `http://enterprise-ai-api.enterprise-ai.svc:8000`
with normal cluster DNS search domains. EndpointSlices reflect ready backends.
A Service port-forward selects a backing pod through the API server. It
doesn't exercise in-cluster DNS or the ClusterIP network path.

| Probe | Route | Consequence |
| --- | --- | --- |
| Startup | `/health/live` | Allows roughly 180 seconds for cold imports and lifespan before restart. Gates other probes. |
| Readiness | `/health/ready` | Checks application state and ingestion storage, including a raw-directory write. A sustained 503 removes the pod from normal routing. |
| Liveness | `/health/live` | Repeated failures restart an unresponsive process. Downstream provider outages alone should not cause restart loops. |

## Capacity, state and security

Requests of 250m CPU and 256Mi memory inform scheduling. CPU can burst to
1000m (one core) before throttling. Exceeding 1Gi memory risks OOM termination.
These are demo settings. Measure model loading, concurrent uploads and tail
latency before sizing inference workloads.

With metrics-server serving resource metrics, CPU utilization is relative
to requested CPU. At 70% the target is 175m per API container. The simplified
formula is `ceil(current replicas × observed utilization / 70%)`.
Two pods averaging 90% imply three, subject to bounds, tolerance, missing
metrics and stabilization. Local bounds prevent scaling even with metrics.
Reapplying a declared replica count can reset HPA scale. Remove that field
when handing a stateless deployment over to autoscaling.

**Use the local overlay for this workload.** SQLite metadata, raw documents
and model cache live on pod-local storage. An emptyDir survives container
restarts within the pod and disappears on pod replacement. Separate replicas
would see divergent files and databases. RollingUpdate allows one unavailable
and zero surge, so single-pod updates incur downtime and data loss. Terminating
pods may overlap replacements. This is no single-writer guarantee.

Compose dependencies are outside this cluster. Configure reachable Qdrant
and Neo4j services for vector and graph features. A shared index alone cannot
recover missing local documents. Pod localhost points back to the pod.
The demo uses the fake LLM and disables telemetry export. Real inference
adds provider availability, latency, credentials, cost and rate limits.
A green readiness check says nothing about retrieval or inference quality.

The image runs as UID/GID 10001 with default seccomp, dropped capabilities,
a read-only root and writable data and temporary volumes. ConfigMap values
are visible to readers. No JWT signing secret is supplied, so protected
operations cannot authenticate. Use an external secret manager with scoped
injection and rotation for `APP_JWT_SECRET`, `NEO4J_PASSWORD` and
`LLM_API_KEY` where needed. Keep secrets out of manifests, plans and logs.
ClusterIP alone provides neither encryption nor tenant isolation. The demo
omits TLS, network policies, storage encryption guarantees and disk quotas.

## Local rehearsal

From the repository root use Bash, Docker, kind, kubectl, curl and Python 3
with PyYAML (available in the project virtualenv). Terraform is optional.
Allow disk and time for the image's ML dependencies. Use a fresh cluster name
and a dedicated kubeconfig in the same shell throughout.

```bash
source .venv/bin/activate
kubectl kustomize infra/kubernetes/base
kubectl kustomize infra/kubernetes/overlays/local
scripts/verify-infra.sh

docker build --build-arg UV_VERSION="$(cat .uv-version)" -t enterprise-agentic-ai-platform:week14 .
export KUBECONFIG="$(mktemp -d)/config"
kind create cluster --name week14 --kubeconfig "$KUBECONFIG"
kubectl config current-context
kind load docker-image enterprise-agentic-ai-platform:week14 --name week14
kubectl apply -k infra/kubernetes/overlays/local
scripts/verify-infra.sh --smoke
kubectl -n enterprise-ai get pods,svc,endpointslices,hpa
```

Expected context is `kind-week14`. The script checks the existing deployment,
opens a temporary loopback port and cleans it up. For interactive inspection
run `kubectl -n enterprise-ai port-forward svc/enterprise-ai-api 18000:8000`
and in another terminal run the following, then stop forwarding with Ctrl+C.

```bash
curl -fsS http://127.0.0.1:18000/health/live
curl -fsS http://127.0.0.1:18000/health/ready
```

With IfNotPresent the node reuses its local image. After rebuilding, load
the tag again and run `kubectl -n enterprise-ai rollout restart deployment/enterprise-ai-api`.
Use immutable digests for releases.

Optional governance checks from the repository root follow. Only the last
command needs the live cluster and namespace. CI runs rendering, invariant
checks, formatting, initialization and validation only.

```bash
terraform -chdir=infra/terraform/kubernetes fmt -check -diff
terraform -chdir=infra/terraform/kubernetes init -backend=false -input=false
terraform -chdir=infra/terraform/kubernetes validate
terraform -chdir=infra/terraform/kubernetes plan -var="kubeconfig_path=$KUBECONFIG" -var=kube_context=kind-week14
```

Delete the disposable cluster with `kind delete cluster --name week14`
when finished. This discards all demo data.

## Observed local verification

On kind with Kubernetes v1.37.0, the local overlay rolled out one ready
pod with zero restarts at inspection. The smoke test returned both JSON
statuses. GETs from that pod through the Service DNS name also returned
HTTP 200 for both routes. CPU metrics were unknown. Docker reported an
image size of about 9.3 GB including the existing ML stack. Budget extra
space for build layers and the kind node copy. Terraform 1.17.3 with
Kubernetes provider 2.38.0 planned two additions and no changes or deletions.
No Terraform resources were applied.

## Failure diagnosis

```bash
kubectl -n enterprise-ai describe pods
kubectl -n enterprise-ai logs deployment/enterprise-ai-api --tail=100
kubectl -n enterprise-ai get events --sort-by=.metadata.creationTimestamp
kubectl -n enterprise-ai describe hpa enterprise-ai-api
kubectl -n enterprise-ai get endpointslices -l kubernetes.io/service-name=enterprise-ai-api
```

| Symptom | First check |
| --- | --- |
| ImagePullBackOff | Verify context, exact tag and kind load on every node. |
| Pending or FailedCreate | Inspect scheduler capacity and admission quota events. |
| CrashLoopBackOff | Inspect previous container logs with `kubectl -n enterprise-ai logs deployment/enterprise-ai-api --previous`, startup time and OOMKilled status. |
| No ready endpoint | Check selectors, port names, readiness status and writable space under /app/data. |
| Unknown HPA metrics | Confirm metrics-server availability with `kubectl top pods -n enterprise-ai`. A stock kind cluster may lack it. |
| Authentication unavailable | Supply a signing secret through a controlled secret integration before exercising protected routes. |
| Terraform initialization fails | Check registry access, mirror configuration and provider checksums. Validation does not need a live API server. |

## Production migration options

Before scaling on EKS, AKS or GKE, move metadata to a transactional shared
database and files to object storage. Design idempotent ingestion, coordinated
workers, shared vector and graph services, backups and recovery tests.
Separate model serving from lightweight HTTP workers. Profile memory, queue
depth and latency, then choose autoscaling signals and disruption budgets.
Use a private registry, workload identity, secret rotation, TLS, restricted
network paths and monitored rollouts. No managed infrastructure is provisioned here.

## Acceptance criteria

- Both renders contain six objects with matching selectors, port and probes.
- Base HPA spans 1–3 and local stays at one. Terraform formatting and validation succeed after initialization.
- One pod becomes ready, the ClusterIP Service has a ready endpoint and both GETs return HTTP 200. Expected JSON statuses are `alive` and `ready`.
- CI performs no deployment. Credentials, local state and saved plans stay outside Git.

## Ten interview questions

1. **Why one replica?** SQLite and raw files are independent per pod, so routing across replicas could return inconsistent results.
2. **What happens on pod replacement?** Kubernetes recreates the process and the pod gets fresh ephemeral storage.
3. **Why three probes?** Startup protects cold initialization, readiness controls traffic and liveness detects a stuck process.
4. **Can a ready API fail a query?** Yes. Auth, retrieval and inference dependencies can fail independently of ingestion readiness.
5. **How does a Service find pods?** Label selectors drive EndpointSlice membership and readiness gates normal routing.
6. **What does 70% mean?** Average CPU use relative to requests, equivalent here to 175m per pod.
7. **Why might scaling fail?** Missing metrics, insufficient node capacity or quota can prevent the intended replica count.
8. **Why both resource policies?** LimitRange governs individual containers while ResourceQuota bounds namespace totals.
9. **Why separate ownership?** Each resource has one declarative owner, avoiding conflicting updates and accidental deletion during reconciliation.
10. **What would you change first for availability?** Externalize state and verify recovery and concurrent writes before adding replicas.
