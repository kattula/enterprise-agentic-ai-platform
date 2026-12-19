variable "namespace" {
  description = "Existing namespace owned by Kustomize."
  type        = string
  default     = "enterprise-ai"
}

variable "kubeconfig_path" {
  description = "Path to the operator's local kubeconfig."
  type        = string
  default     = "~/.kube/config"
}

variable "kube_context" {
  description = "Context override. Null uses the current kubeconfig context."
  type        = string
  default     = null
}
