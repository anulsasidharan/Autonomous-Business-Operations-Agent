# -----------------------------------------------------------------------------
# Autonomous Business Operations Agent (Project 3) - GCP deployment root.
#
# ONE APPLICATION ARCHITECTURE -> GCP IMPLEMENTATION
#   Internet -> (optional Cloud Load Balancing) -> Cloud Run (frontend, backend)
#   Artifact Registry | Secret Manager | Cloud Logging/Monitoring | VPC | Memorystore (optional)
#   Supabase and Qdrant Cloud stay external. GKE is documented as an extension.
# -----------------------------------------------------------------------------

provider "google" {
  project = var.project_id
  region  = var.region
}

data "google_project" "current" {
  project_id = var.project_id
}

locals {
  name = "${var.project_name}-${var.environment}"

  labels = {
    project     = var.project_name
    environment = var.environment
    managed_by  = "terraform"
  }

  backend_image  = var.backend_image != "" ? var.backend_image : "${module.registry.registry_url}/backend:${var.image_tag}"
  frontend_image = var.frontend_image != "" ? var.frontend_image : "${module.registry.registry_url}/frontend:${var.image_tag}"

  # Cloud Run deterministic URL: https://<service>-<project-number>.<region>.run.app
  backend_url  = "https://${local.name}-backend-${data.google_project.current.number}.${var.region}.run.app"
  frontend_url = "https://${local.name}-frontend-${data.google_project.current.number}.${var.region}.run.app"

  public_api_url = var.enable_load_balancer ? module.load_balancer.url : local.backend_url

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
  }
}

# Enable the APIs this deployment needs (idempotent).
resource "google_project_service" "apis" {
  for_each = toset([
    "run.googleapis.com",
    "artifactregistry.googleapis.com",
    "secretmanager.googleapis.com",
    "compute.googleapis.com",
    "vpcaccess.googleapis.com",
    "redis.googleapis.com",
    "monitoring.googleapis.com",
    "logging.googleapis.com",
  ])

  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

module "networking" {
  source = "../../../shared-infrastructure/terraform/gcp/modules/networking"

  name                 = local.name
  region               = var.region
  enable_vpc_connector = var.enable_redis # Memorystore is private-IP only

  depends_on = [google_project_service.apis]
}

module "registry" {
  source = "../../../shared-infrastructure/terraform/gcp/modules/container-registry"

  name       = local.name
  project_id = var.project_id
  region     = var.region
  labels     = local.labels

  depends_on = [google_project_service.apis]
}

module "secrets" {
  source = "../../../shared-infrastructure/terraform/gcp/modules/secrets"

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
  labels = local.labels

  depends_on = [google_project_service.apis]
}

module "redis" {
  source = "../../../shared-infrastructure/terraform/gcp/modules/redis"

  name         = local.name
  region       = var.region
  enable_redis = var.enable_redis
  network_id   = module.networking.network_id
  labels       = local.labels
}

module "compute" {
  source = "../../../shared-infrastructure/terraform/gcp/modules/compute"

  name             = local.name
  project_id       = var.project_id
  region           = var.region
  vpc_connector_id = module.networking.vpc_connector_id
  labels           = local.labels

  services = {
    backend = {
      image             = local.backend_image
      port              = 8000
      cpu               = var.backend_cpu
      memory            = var.backend_memory
      min_instances     = var.min_instances
      max_instances     = var.max_instances
      environment       = local.backend_env
      secrets           = module.secrets.secret_ids
      health_check_path = "/health/live"
    }
    frontend = {
      image             = local.frontend_image
      port              = 3000
      cpu               = var.frontend_cpu
      memory            = var.frontend_memory
      min_instances     = var.min_instances
      max_instances     = var.max_instances
      environment       = local.frontend_env
      secrets           = {}
      health_check_path = "/api/health"
    }
  }

  depends_on = [google_project_service.apis]
}

module "load_balancer" {
  source = "../../../shared-infrastructure/terraform/gcp/modules/load-balancer"

  name        = local.name
  region      = var.region
  enable      = var.enable_load_balancer
  domain_name = var.domain_name

  services = {
    frontend = { cloud_run_service_name = module.compute.service_names["frontend"] }
    backend  = { cloud_run_service_name = module.compute.service_names["backend"] }
  }
}

module "monitoring" {
  source = "../../../shared-infrastructure/terraform/gcp/modules/monitoring"

  name          = local.name
  project_id    = var.project_id
  service_names = module.compute.service_names
  service_uris  = module.compute.service_uris
  alert_email   = var.alert_email

  depends_on = [google_project_service.apis]
}
