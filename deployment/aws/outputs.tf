output "application_url" {
  description = "Open this in the browser."
  value       = module.load_balancer.url
}

output "backend_health_url" {
  description = "Backend readiness endpoint (through the ALB)."
  value       = "${module.load_balancer.url}/health/ready"
}

output "ecr_repositories" {
  description = "Push images here (see deployment/scripts/build_and_push.sh)."
  value       = module.registry.repository_urls
}

output "ecs_cluster_name" {
  description = "ECS cluster (used by rollback.sh)."
  value       = module.compute.cluster_name
}

output "ecs_service_names" {
  description = "ECS services."
  value       = module.compute.service_names
}

output "cloudwatch_dashboard" {
  description = "Dashboard name in the CloudWatch console."
  value       = module.monitoring.dashboard_name
}

output "log_groups" {
  description = "CloudWatch log groups per service."
  value       = module.compute.log_group_names
}

output "secret_names" {
  description = "Secrets Manager names to update before first use (aws secretsmanager put-secret-value)."
  value       = module.secrets.secret_names
}

output "redis_enabled" {
  description = "Whether a managed Redis was created."
  value       = module.redis.enabled
}
