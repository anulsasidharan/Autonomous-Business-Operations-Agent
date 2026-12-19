# -----------------------------------------------------------------------------
# Autonomous Business Operations Agent (Project 3) - AWS deployment root.
#
# ONE APPLICATION ARCHITECTURE -> AWS IMPLEMENTATION
#   Internet -> Route 53 (optional) -> ALB -> ECS Fargate (frontend, backend)
#   ECR (images) | Secrets Manager | CloudWatch | VPC | ElastiCache (optional)
#   Supabase (managed Postgres/Auth) and Qdrant Cloud stay external.
#
# TEACHING POINT: this file only *composes* reusable modules from
# shared-infrastructure/terraform/aws/modules. Read it top-to-bottom: network,
# registry, secrets, load balancer, compute, monitoring, redis.
# -----------------------------------------------------------------------------

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = local.tags
  }
}

locals {
  name = "${var.project_name}-${var.environment}"

  tags = {
    project     = var.project_name
    environment = var.environment
    managed_by  = "terraform"
  }

  backend_image  = var.backend_image != "" ? var.backend_image : "${module.registry.repository_urls["backend"]}:${var.image_tag}"
  frontend_image = var.frontend_image != "" ? var.frontend_image : "${module.registry.repository_urls["frontend"]}:${var.image_tag}"

  # Service discovery namespace is "<name>.local" (see compute module).
  qdrant_url = var.deploy_qdrant_container ? "http://qdrant.${local.name}.local:6333" : var.qdrant_url

  # Without NAT, tasks must run in public subnets with public IPs to pull images.
  task_subnet_ids = var.enable_nat_gateway ? module.networking.private_subnet_ids : module.networking.public_subnet_ids

  backend_env = merge({
    ENVIRONMENT          = var.environment
    DEMO_MODE            = tostring(var.demo_mode)
    LLM_PROVIDER         = var.llm_provider
    LLM_MODEL            = var.llm_model
    LLM_BASE_URL         = var.llm_base_url
    EMBEDDING_PROVIDER   = var.embedding_provider
    VECTOR_STORE         = var.vector_store
    QDRANT_URL           = local.qdrant_url
    REDIS_URL            = module.redis.redis_url
    CORS_ORIGINS         = module.load_balancer.url
    SUPABASE_URL         = var.supabase_url
    SUPABASE_ANON_KEY    = var.supabase_anon_key
    LANGCHAIN_TRACING_V2 = tostring(var.langchain_tracing)
    LANGCHAIN_PROJECT    = "bizops-${var.environment}"
    LOG_LEVEL            = "INFO"
    PORT                 = "8000"
    CRM_MODE             = "mock"
    CALENDAR_MODE        = "mock"
    EMAIL_MODE           = "mock"
  }, var.extra_backend_env)

  frontend_env = {
    NEXT_PUBLIC_API_URL   = module.load_balancer.url # same origin: ALB routes /api/* to the backend
    NEXT_PUBLIC_DEMO_MODE = tostring(var.demo_mode)
    PORT                  = "3000"
  }
}

module "networking" {
  source = "../../../shared-infrastructure/terraform/aws/modules/networking"

  name               = local.name
  enable_nat_gateway = var.enable_nat_gateway
  tags               = local.tags
}

module "registry" {
  source = "../../../shared-infrastructure/terraform/aws/modules/container-registry"

  name         = local.name
  repositories = ["frontend", "backend"]
  tags         = local.tags
}

module "secrets" {
  source = "../../../shared-infrastructure/terraform/aws/modules/secrets"

  name = local.name
  secrets = {
    JWT_SECRET                = var.jwt_secret
    LLM_API_KEY               = var.llm_api_key
    DATABASE_URL              = var.database_url
    SUPABASE_SERVICE_ROLE_KEY = var.supabase_service_role_key
    SUPABASE_JWT_SECRET       = var.supabase_jwt_secret
    LANGCHAIN_API_KEY         = var.langchain_api_key
    QDRANT_API_KEY            = var.qdrant_api_key
  }
  tags = local.tags
}

module "load_balancer" {
  source = "../../../shared-infrastructure/terraform/aws/modules/load-balancer"

  name              = local.name
  vpc_id            = module.networking.vpc_id
  public_subnet_ids = module.networking.public_subnet_ids
  domain_name       = var.domain_name
  hosted_zone_name  = var.hosted_zone_name
  tags              = local.tags
}

module "compute" {
  source = "../../../shared-infrastructure/terraform/aws/modules/compute"

  name                    = local.name
  vpc_id                  = module.networking.vpc_id
  subnet_ids              = local.task_subnet_ids
  assign_public_ip        = !var.enable_nat_gateway
  alb_security_group_id   = module.load_balancer.alb_security_group_id
  secret_arns             = values(module.secrets.secret_arns)
  deploy_qdrant_container = var.deploy_qdrant_container
  use_fargate_spot        = var.use_fargate_spot
  tags                    = local.tags

  services = {
    backend = {
      image             = local.backend_image
      port              = 8000
      cpu               = var.backend_cpu
      memory            = var.backend_memory
      desired_count     = var.desired_count
      environment       = local.backend_env
      secrets           = module.secrets.secret_arns
      target_group_arn  = module.load_balancer.target_group_arns["backend"]
      health_check_path = "/health/live"
    }
    frontend = {
      image             = local.frontend_image
      port              = 3000
      cpu               = var.frontend_cpu
      memory            = var.frontend_memory
      desired_count     = var.desired_count
      environment       = local.frontend_env
      secrets           = {}
      target_group_arn  = module.load_balancer.target_group_arns["frontend"]
      health_check_path = "/api/health"
    }
  }
}

module "redis" {
  source = "../../../shared-infrastructure/terraform/aws/modules/redis"

  name                       = local.name
  enable_redis               = var.enable_redis
  vpc_id                     = module.networking.vpc_id
  subnet_ids                 = module.networking.private_subnet_ids
  allowed_security_group_ids = [module.compute.task_security_group_id]
  tags                       = local.tags
}

module "monitoring" {
  source = "../../../shared-infrastructure/terraform/aws/modules/monitoring"

  name                      = local.name
  alb_arn_suffix            = module.load_balancer.alb_arn_suffix
  target_group_arn_suffixes = module.load_balancer.target_group_arn_suffixes
  cluster_name              = module.compute.cluster_name
  service_names             = ["frontend", "backend"]
  backend_log_group         = module.compute.log_group_names["backend"]
  alert_email               = var.alert_email
  tags                      = local.tags
}
