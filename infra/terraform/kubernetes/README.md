# Optional namespace governance

Kustomize creates the namespace and all API objects. This root module owns only
`api-budget` (ResourceQuota) and `api-containers` (LimitRange). Use a dedicated
namespace because these policies affect every workload admitted there.

From the repository root, check the module without a cluster or credentials.
Initialization needs the provider registry or a configured mirror. Keep
`.terraform.lock.hcl` for version selection and checksum verification.

```sh
cd infra/terraform/kubernetes
terraform fmt -check -diff
terraform init -backend=false -input=false
terraform validate
```

For optional live planning, first deploy the local overlay as described in the
[Week 14 guide](../../../docs/architecture/week14-infrastructure.md).
Both plan and apply require an active cluster, an existing namespace and a
kubeconfig with suitable permissions. The provider reads a single file.
Set `kubeconfig_path` explicitly for an isolated cluster. Omitting
`kube_context` selects the file's current context.

```sh
# From this module, for the guide's exported KUBECONFIG
kubectl --context kind-week14 get namespace enterprise-ai
terraform plan -var="kubeconfig_path=$KUBECONFIG" -var=kube_context=kind-week14
```

Alternatively copy `terraform.tfvars.example` to `terraform.tfvars`, edit the
path and context, then run `terraform plan`. Expected for a fresh namespace
are two additions. Review the target and diff before any manual apply.
CI and the verifier never plan or apply. The demo needs neither policy.

Each container defaults to requests of 250m and 256Mi and limits of one CPU
and 1Gi. Those limits are also the per-container maxima. Namespace totals
allow five pods, two CPUs and 2Gi requested, five CPUs and 5Gi limited.
Three API replicas would request 750m and 768Mi, leaving replacement room.
Terminating pods can still consume quota. Admission policies do not resize
existing pods. Inspect them with `kubectl -n enterprise-ai describe quota,limitrange`.

Protect local state, backups, plans and variable files. Keep them outside
version control. For teams use encrypted remote state with locking and
restricted access. If governance has been applied, retire it through its
own Terraform lifecycle before deleting the namespace.
