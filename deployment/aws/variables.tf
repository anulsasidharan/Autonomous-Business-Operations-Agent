# -----------------------------------------------------------------------------
# Autonomous Business Operations Agent (Project 3) - AWS root variables.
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

variable "aws_region" {
  description = "AWS region."
  type        = string
  default     = "us-east-1"
}

variable "enable_nat_gateway" {
  description = "NAT gateway for private subnets (costs per hour). false = tasks run in public subnets with public IPs."
  type        = bool
  default     = false
}

variable "use_fargate_spot" {
  description = "Run tasks on Fargate Spot (cheaper, interruptible)."
  type        = bool
  default     = false
}

variable "domain_name" {
  description = "Custom domain served by the ALB with an ACM certificate (empty = plain HTTP on the ALB hostname)."
  type        = string
  default     = ""
}

variable "hosted_zone_name" {
  description = "Route 53 hosted zone for domain_name (empty = same as domain_name)."
  type        = string
  default     = ""
}

variable "backend_cpu" {
  description = "Fargate CPU units for the backend (256 = 0.25 vCPU)."
  type        = number
  default     = 512
}

variable "backend_memory" {
  description = "Fargate memory (MiB) for the backend."
  type        = number
  default     = 1024
}

variable "frontend_cpu" {
  description = "Fargate CPU units for the frontend."
  type        = number
  default     = 256
}

variable "frontend_memory" {
  description = "Fargate memory (MiB) for the frontend."
  type        = number
  default     = 512
}

variable "deploy_qdrant_container" {
  description = "Run Qdrant as an ephemeral Fargate service (demo only). Otherwise set qdrant_url to Qdrant Cloud."
  type        = bool
  default     = true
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
