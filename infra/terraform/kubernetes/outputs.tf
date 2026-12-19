output "resource_quota_id" {
  value = kubernetes_resource_quota_v1.api.id
}

output "limit_range_id" {
  value = kubernetes_limit_range_v1.api.id
}
