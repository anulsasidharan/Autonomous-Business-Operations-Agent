# -----------------------------------------------------------------------------
# Autonomous Business Operations Agent (Project 3) - Azure deployment root.
#
# ONE APPLICATION ARCHITECTURE -> AZURE IMPLEMENTATION
#   Internet -> (optional Application Gateway) -> Container Apps (frontend, backend)
#   ACR (images) | Key Vault | Log Analytics + App Insights | VNet | Azure Cache (optional)
#   Supabase and Qdrant Cloud stay external.
#
# TEACHING POINT: compare this file with ../aws/main.tf. Same module names,
# same `services` map, different cloud resources underneath.
# -----------------------------------------------------------------------------

provider "azurerm" {
  features {
    resource_group {
      prevent_deletion_if_contains_resources = false
    }
    key_vault {
      purge_soft_delete_on_destroy = true
    }
  }
}

# Globally unique names (ACR, Key Vault) need a stable random suffix.
resource "random_string" "suffix" {
  length  = 5
  special = false
  upper   = false
}

locals {
  name   = "${var.project_name}-${var.environment}"
  suffix = random_string.suffix.result

  tags = {
    project     = var.project_name
    environment = var.environment
    managed_by  = "terraform"
  }

  backend_image  = var.backend_image != "" ? var.backend_image : "${module.registry.login_server}/backend:${var.image_tag}"
  frontend_image = var.frontend_image != "" ? var.frontend_image : "${module.registry.login_server}/frontend:${var.image_tag}"

  # Container Apps FQDN pattern: <app-name>.<environment default domain>
  backend_url  = "https://${local.name}-backend.${module.compute.environment_default_domain}"
  frontend_url = "https://${local.name}-frontend.${module.compute.environment_default_domain}"

  # With the Application Gateway enabled the browser talks to one origin.
  public_api_url = var.enable_app_gateway ? module.load_balancer.url : local.backend_url

  backend_env = merge({
    ENVIRONMENT          = var.environment
    DEMO_MODE            = tostring(var.demo_mode)
    LLM_PROVIDER         = var.llm_provider
    LLM_MODEL            = var.llm_model
    LLM_BASE_URL         = var.llm_base_url
    EMBEDDING_PROVIDER   = var.embedding_provider
    VECTOR_STORE         = var.vector_store
    QDRANT_URL           = var.qdrant_url
    REDIS_URL            = module.redis.redis_url
    CORS_ORIGINS         = local.frontend_url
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
    NEXT_PUBLIC_API_URL   = local.public_api_url
    NEXT_PUBLIC_DEMO_MODE = tostring(var.demo_mode)
    PORT                  = "3000"
  }
}

resource "azurerm_resource_group" "this" {
  name     = "${local.name}-rg"
  location = var.location
  tags     = local.tags
}

module "networking" {
  source = "../../../shared-infrastructure/terraform/azure/modules/networking"

  name                = local.name
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  tags                = local.tags
}

module "registry" {
  source = "../../../shared-infrastructure/terraform/azure/modules/container-registry"

  name                = local.name
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  unique_suffix       = local.suffix
  tags                = local.tags
}

module "secrets" {
  source = "../../../shared-infrastructure/terraform/azure/modules/secrets"

  name                = local.name
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  unique_suffix       = local.suffix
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

module "monitoring" {
  source = "../../../shared-infrastructure/terraform/azure/modules/monitoring"

  name                = local.name
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  container_app_ids   = module.compute.app_ids
  alert_email         = var.alert_email
  tags                = local.tags
}

module "compute" {
  source = "../../../shared-infrastructure/terraform/azure/modules/compute"

  name                            = local.name
  location                        = var.location
  resource_group_name             = azurerm_resource_group.this.name
  log_analytics_workspace_id      = module.monitoring.log_analytics_workspace_id
  infrastructure_subnet_id        = var.enable_vnet_integration ? module.networking.container_apps_subnet_id : ""
  container_registry_id           = module.registry.id
  container_registry_login_server = module.registry.login_server
  key_vault_id                    = module.secrets.key_vault_id
  tags                            = local.tags

  services = {
    backend = {
      image             = local.backend_image
      port              = 8000
      cpu               = var.backend_cpu
      memory            = var.backend_memory
      min_replicas      = var.min_replicas
      max_replicas      = var.max_replicas
      external          = true
      environment       = local.backend_env
      secrets           = module.secrets.secret_ids
      health_check_path = "/health/live"
    }
    frontend = {
      image             = local.frontend_image
      port              = 3000
      cpu               = var.frontend_cpu
      memory            = var.frontend_memory
      min_replicas      = var.min_replicas
      max_replicas      = var.max_replicas
      external          = true
      environment       = local.frontend_env
      secrets           = {}
      health_check_path = "/api/health"
    }
  }
}

module "load_balancer" {
  source = "../../../shared-infrastructure/terraform/azure/modules/load-balancer"

  name                = local.name
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  enable              = var.enable_app_gateway
  subnet_id           = module.networking.app_gateway_subnet_id
  tags                = local.tags

  services = {
    frontend = { fqdn = module.compute.app_fqdns["frontend"], health_check_path = "/api/health" }
    backend  = { fqdn = module.compute.app_fqdns["backend"], health_check_path = "/health/live" }
  }
}

module "redis" {
  source = "../../../shared-infrastructure/terraform/azure/modules/redis"

  name                = local.name
  location            = var.location
  resource_group_name = azurerm_resource_group.this.name
  enable_redis        = var.enable_redis
  unique_suffix       = local.suffix
  tags                = local.tags
}
