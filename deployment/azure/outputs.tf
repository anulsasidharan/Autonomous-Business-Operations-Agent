output "application_url" {
  description = "Open this in the browser (frontend Container App, or the App Gateway when enabled)."
  value       = var.enable_app_gateway ? module.load_balancer.url : module.compute.app_urls["frontend"]
}

output "backend_url" {
  description = "Backend Container App URL."
  value       = module.compute.app_urls["backend"]
}

output "backend_health_url" {
  description = "Backend readiness endpoint."
  value       = "${module.compute.app_urls["backend"]}/health/ready"
}

output "resource_group_name" {
  description = "Resource group holding everything (delete it to remove all resources)."
  value       = azurerm_resource_group.this.name
}

output "acr_login_server" {
  description = "Push images here (see deployment/scripts/build_and_push.sh)."
  value       = module.registry.login_server
}

output "container_app_names" {
  description = "Container App names (used by rollback.sh)."
  value       = module.compute.app_names
}

output "key_vault_uri" {
  description = "Key Vault holding the secrets."
  value       = module.secrets.key_vault_uri
}

output "redis_enabled" {
  description = "Whether a managed Redis was created."
  value       = module.redis.enabled
}
