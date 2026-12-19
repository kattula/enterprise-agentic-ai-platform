provider "kubernetes" {
  config_path    = pathexpand(var.kubeconfig_path)
  config_context = var.kube_context
}

resource "kubernetes_resource_quota_v1" "api" {
  metadata {
    name      = "api-budget"
    namespace = var.namespace
  }
  spec {
    hard = {
      pods              = "5"
      "requests.cpu"    = "2"
      "requests.memory" = "2Gi"
      "limits.cpu"      = "5"
      "limits.memory"   = "5Gi"
    }
  }
}

resource "kubernetes_limit_range_v1" "api" {
  metadata {
    name      = "api-containers"
    namespace = var.namespace
  }
  spec {
    limit {
      type = "Container"
      default_request = {
        cpu    = "250m"
        memory = "256Mi"
      }
      default = {
        cpu    = "1"
        memory = "1Gi"
      }
      max = {
        cpu    = "1"
        memory = "1Gi"
      }
    }
  }
}
