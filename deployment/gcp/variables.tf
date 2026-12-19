# -----------------------------------------------------------------------------
# Autonomous Business Operations Agent (Project 3) - GCP root variables.
#
# TEACHING POINT: variables are the *inputs* of a Terraform root. The same root
# is applied to dev / staging / prod by passing a different var-file:
#   terraform apply -var-file=environments/dev/terraform.tfvars
# Secrets are `sensitive = true` so plans never print them.
# -----------------------------------------------------------------------------

variable "project_name" {
  description = "Short project name used as a resource prefix."
  type        = string
  default     = "bizops"
}

variable "environment" {
  description = "dev, staging or prod."
  type        = string

  validation {
    condition     = contains(["dev", "staging", "prod"], var.environment)
    error_message = "environment must be dev, staging or prod."
  }
}

variable "project_id" {
  description = "GCP project ID."
  type        = string
}

variable "region" {
  description = "GCP region."
  type        = string
  default     = "us-central1"
}

variable "enable_load_balancer" {
  description = "Create a global HTTPS load balancer with path routing (costs per hour). Off = use *.run.app URLs."
  type        = bool
  default     = false
}

variable "domain_name" {
  description = "Custom domain for the load balancer certificate (only with enable_load_balancer)."
  type        = string
  default     = ""
}

variable "backend_cpu" {
  description = "Cloud Run CPU for the backend (e.g. \"1\")."
  type        = string
  default     = "1"
}

variable "backend_memory" {
  description = "Cloud Run memory for the backend (e.g. 1Gi)."
  type        = string
  default     = "1Gi"
}

variable "frontend_cpu" {
  description = "Cloud Run CPU for the frontend."
  type        = string
  default     = "1"
}

variable "frontend_memory" {
  description = "Cloud Run memory for the frontend."
  type        = string
  default     = "512Mi"
}

variable "min_instances" {
  description = "Minimum instances per service (0 = scale to zero)."
  type        = number
  default     = 0
}

variable "max_instances" {
  description = "Maximum instances per service."
  type        = number
  default     = 3
}

# ---- images -------------------------------------------------------------------
variable "image_tag" {
  description = "Image tag to deploy (CI uses the git SHA)."
  type        = string
  default     = "latest"
}

variable "backend_image" {
  description = "Full backend image reference. Empty = <registry>/backend:<image_tag>."
  type        = string
  default     = ""
}

variable "frontend_image" {
  description = "Full frontend image reference. Empty = <registry>/frontend:<image_tag>."
  type        = string
  default     = ""
}

variable "desired_count" {
  description = "Replicas per service (AWS desired_count)."
  type        = number
  default     = 1
}

# ---- application settings (non-secret) ------------------------------------------
variable "demo_mode" {
  description = "DEMO_MODE: seed sample data and mock external actions."
  type        = bool
  default     = true
}

variable "llm_provider" {
  description = "openai | anthropic | gemini | openrouter | groq | openai_compatible | euri | fake."
  type        = string
  default     = "fake"
}

variable "llm_model" {
  description = "Model name for the provider (empty = provider default)."
  type        = string
  default     = ""
}

variable "llm_base_url" {
  description = "Base URL for OpenAI-compatible gateways."
  type        = string
  default     = ""
}

variable "embedding_provider" {
  description = "Embedding provider (same options as llm_provider)."
  type        = string
  default     = "fake"
}

variable "vector_store" {
  description = "qdrant | memory."
  type        = string
  default     = "memory"
}

variable "qdrant_url" {
  description = "Qdrant endpoint (Qdrant Cloud URL). Ignored on AWS when deploy_qdrant_container = true."
  type        = string
  default     = ""
}

variable "enable_redis" {
  description = "Create a managed Redis. false = backend uses its in-process fake Redis (dev only)."
  type        = bool
  default     = false
}

variable "supabase_url" {
  description = "Supabase project URL (public)."
  type        = string
  default     = ""
}

variable "supabase_anon_key" {
  description = "Supabase anon key (public, safe for the browser)."
  type        = string
  default     = ""
}

variable "langchain_tracing" {
  description = "Enable LangSmith tracing."
  type        = bool
  default     = false
}

variable "alert_email" {
  description = "Email for monitoring alerts (empty = none)."
  type        = string
  default     = ""
}

variable "extra_backend_env" {
  description = "Additional plain environment variables for the backend."
  type        = map(string)
  default     = {}
}

# ---- secrets (sensitive: never printed in plans) -------------------------------

variable "jwt_secret" {
  description = "Secret used to sign/verify application JWTs (use a long random string). (env JWT_SECRET)"
  type        = string
  sensitive   = true
  default     = ""
}

variable "llm_api_key" {
  description = "API key for the configured LLM provider (empty = fake offline provider in DEMO_MODE). (env LLM_API_KEY)"
  type        = string
  sensitive   = true
  default     = ""
}

variable "database_url" {
  description = "SQLAlchemy URL. Supabase: postgresql+asyncpg://postgres:PASSWORD@db.xxx.supabase.co:5432/postgres. Default = ephemeral SQLite inside the container (demo only). (env DATABASE_URL)"
  type        = string
  sensitive   = true
  default     = "sqlite+aiosqlite:///./data/app.db"
}

variable "supabase_service_role_key" {
  description = "Supabase service-role key (backend only, never in the frontend). (env SUPABASE_SERVICE_ROLE_KEY)"
  type        = string
  sensitive   = true
  default     = ""
}

variable "supabase_jwt_secret" {
  description = "Supabase JWT secret used to verify Supabase-issued tokens. (env SUPABASE_JWT_SECRET)"
  type        = string
  sensitive   = true
  default     = ""
}

variable "langchain_api_key" {
  description = "LangSmith API key (empty = tracing disabled). (env LANGCHAIN_API_KEY)"
  type        = string
  sensitive   = true
  default     = ""
}

variable "qdrant_api_key" {
  description = "Qdrant Cloud API key (empty for the in-cluster demo container). (env QDRANT_API_KEY)"
  type        = string
  sensitive   = true
  default     = ""
}
