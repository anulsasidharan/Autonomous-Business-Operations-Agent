output "application_url" {
  description = "Open this in the browser (frontend Cloud Run URL, or the load balancer when enabled)."
  value       = var.enable_load_balancer ? module.load_balancer.url : module.compute.service_uris["frontend"]
}

output "backend_url" {
  description = "Backend Cloud Run URL."
  value       = module.compute.service_uris["backend"]
}

output "backend_health_url" {
  description = "Backend readiness endpoint."
  value       = "${module.compute.service_uris["backend"]}/health/ready"
}

output "artifact_registry" {
  description = "Push images here (see deployment/scripts/build_and_push.sh)."
  value       = module.registry.registry_url
}

output "cloud_run_services" {
  description = "Cloud Run service names (used by rollback.sh)."
  value       = module.compute.service_names
}

output "secret_ids" {
  description = "Secret Manager secret IDs to update before first use."
  value       = module.secrets.secret_ids
}

output "redis_enabled" {
  description = "Whether Memorystore was created."
  value       = module.redis.enabled
}
