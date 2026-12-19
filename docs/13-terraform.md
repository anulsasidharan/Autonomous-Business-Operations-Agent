# 13 – Terraform: Reusable Modules, Three Clouds, Three Environments

## What are we building?

Three Terraform roots for this project — `deployment/aws`, `deployment/azure`, `deployment/gcp` — each
composing seven shared modules from `shared-infrastructure/terraform/<cloud>/modules/`, with per-environment
variable files for dev, staging and prod.

## Why?

The same application (two stateless containers plus a cache and a vector store) has to run in whichever
cloud the employer uses. Writing it three times teaches nothing; writing **one architecture and three
implementations of it** teaches everything — and it makes the cost/complexity trade-offs visible as
variables instead of as opinions.

## Which concept does it teach?

Every core Terraform concept in one place: `provider`, `resource`, `variable`, `output`, `local`, `module`,
remote state and environment separation via var-files — plus the discipline of keeping secrets out of
`tfvars` entirely.

---

## 1. Module map (7 modules per cloud, 21 in total)

| Module | AWS | Azure | GCP |
|---|---|---|---|
| `networking` | VPC, 2 AZs, public + private subnets, optional NAT | VNet, delegated subnet | VPC, subnet, optional serverless connector |
| `container-registry` | ECR + lifecycle policy | ACR | Artifact Registry + cleanup |
| `secrets` | Secrets Manager | Key Vault + managed identity | Secret Manager |
| `compute` | ECS Fargate cluster, task definitions, services | Container Apps environment + apps | Cloud Run v2 services |
| `load-balancer` | ALB + path routing + optional ACM/Route 53 | optional Application Gateway | optional global HTTPS LB + serverless NEGs |
| `monitoring` | CloudWatch alarms + dashboard + SNS | Log Analytics + App Insights + alerts | Cloud Monitoring + uptime checks |
| `redis` | ElastiCache (optional) | Azure Cache (optional) | Memorystore (optional) |

Each module has `main.tf`, `variables.tf`, `outputs.tf`, `versions.tf` with pinned providers
(`aws ~> 5.0`, `azurerm ~> 4.0`, `google ~> 6.0`, `terraform >= 1.6`).

## 2. The root is only composition

`deployment/aws/main.tf` reads top to bottom: networking → registry → secrets → load balancer → compute →
redis → monitoring. The interesting Terraform is in the `locals`:

```hcl
locals {
  name = "${var.project_name}-${var.environment}"

  backend_image = var.backend_image != "" ? var.backend_image : "${module.registry.repository_urls["backend"]}:${var.image_tag}"

  # Service discovery namespace is "<name>.local" (see compute module).
  qdrant_url = var.deploy_qdrant_container ? "http://qdrant.${local.name}.local:6333" : var.qdrant_url

  # Without NAT, tasks must run in public subnets with public IPs to pull images.
  task_subnet_ids = var.enable_nat_gateway ? module.networking.private_subnet_ids : module.networking.public_subnet_ids

  backend_env = merge({
    ENVIRONMENT   = var.environment
    DEMO_MODE     = tostring(var.demo_mode)
    LLM_PROVIDER  = var.llm_provider
    VECTOR_STORE  = var.vector_store
    QDRANT_URL    = local.qdrant_url
    REDIS_URL     = module.redis.redis_url
    CORS_ORIGINS  = module.load_balancer.url
    PORT          = "8000"
    CRM_MODE      = "mock"
    CALENDAR_MODE = "mock"
    EMAIL_MODE    = "mock"
  }, var.extra_backend_env)
}
```

Three of those lines are the whole cost dial: a NAT gateway or not, a Qdrant container or Qdrant Cloud, a
private subnet or a public one.

Two are specific to **this** project:

- **`PORT = "8000"` / `"3000"`.** The images honour `$PORT` (`12-docker.md` §1), so the root chooses the
  port and the health check path (`/health/live` for the backend, `/api/health` for the frontend) and they
  agree by construction.
- **`CRM_MODE = EMAIL_MODE = CALENDAR_MODE = "mock"`, pinned in the root.** A cloud deployment of a
  *demo* of an agent that sends email must not be one forgotten environment variable away from emailing
  real people. Overriding them is a deliberate act via `extra_backend_env`.

## 3. Secrets never touch tfvars

```hcl
module "secrets" {
  source = "../../../shared-infrastructure/terraform/aws/modules/secrets"
  name   = local.name
  secrets = {
    JWT_SECRET                = var.jwt_secret
    LLM_API_KEY               = var.llm_api_key
    DATABASE_URL              = var.database_url
    SUPABASE_SERVICE_ROLE_KEY = var.supabase_service_role_key
    SUPABASE_JWT_SECRET       = var.supabase_jwt_secret
    LANGCHAIN_API_KEY         = var.langchain_api_key
    QDRANT_API_KEY            = var.qdrant_api_key
  }
}
```

Terraform writes them into Secrets Manager / Key Vault / Secret Manager, and `module.compute` passes
`secret_arns` to the task definition as **secret references** — never as plain environment values. The
example tfvars lists them commented out with a warning:

```hcl
# ---- secrets: prefer TF_VAR_<name> environment variables or CI secrets over
#      writing them here. Never commit terraform.tfvars. ----
# jwt_secret = "..."   # JWT_SECRET
# llm_api_key = "..."   # LLM_API_KEY
```

CI supplies them as `TF_VAR_*` through the `.github/actions/terraform-vars` composite action, which skips
empty ones.

## 4. Environments

```text
deployment/aws/
├── main.tf  variables.tf  outputs.tf  versions.tf
└── environments/
    ├── dev/      terraform.tfvars.example   backend.hcl.example
    ├── staging/  terraform.tfvars.example   backend.hcl.example
    └── prod/     terraform.tfvars.example   backend.hcl.example
```

One root, several var-files — not one directory per environment, and not workspaces. Dev is deliberately
cheap:

```hcl
enable_nat_gateway      = false     # a NAT gateway is billed per hour AND per GB
use_fargate_spot        = true
deploy_qdrant_container = true      # instead of paying for Qdrant Cloud
backend_cpu             = 512
backend_memory          = 1024
desired_count           = 1
demo_mode               = true
llm_provider            = "fake"
vector_store            = "memory"
enable_redis            = false     # in-process fakeredis is fine for a demo
langchain_tracing       = false
image_tag               = "latest"  # CI passes the git SHA
```

Prod turns those on: NAT, two or more replicas, managed Redis, alerts to `alert_email`, a real
`llm_provider` and a Supabase `database_url`.

## 5. Remote state

Never hard-coded. Each environment has a `backend.hcl.example`:

```hcl
bucket         = "YOUR-ORG-terraform-state"
key            = "project-03-business-operations/aws/dev/terraform.tfstate"
region         = "us-east-1"
dynamodb_table = "terraform-state-locks"
encrypt        = true
```

```bash
terraform init -backend-config=environments/dev/backend.hcl
```

Azure uses an Azure Storage container, GCP uses a GCS bucket; create them once with
`shared-infrastructure/terraform/scripts/bootstrap-state-{aws,azure,gcp}.sh`. Details in
`docs/REMOTE_STATE.md` at the repository root.

## 6. What Terraform does **not** solve here

The paused approval. `data/checkpoints.db` lives inside the container in every one of these roots, and no
Terraform variable makes it durable across a task replacement. That is a deliberate teaching gap:
`13-terraform.md` gives you the infrastructure, and `15-cloud-deployment.md` §7 tells you the one change
(`langgraph-checkpoint-postgres` + `DATABASE_URL`) you must make before this system is production-honest.

## Files to open

- `deployment/aws/main.tf`, `variables.tf`, `outputs.tf`, `versions.tf`
- `deployment/aws/environments/dev/terraform.tfvars.example` and `backend.hcl.example`
- `shared-infrastructure/terraform/aws/modules/compute/main.tf` – the ECS task definitions
- `shared-infrastructure/terraform/README.md` – the concept walkthrough
- `deployment/azure/main.tf`, `deployment/gcp/main.tf` – the same architecture, twice more

## Command to run

No cloud credentials are needed to validate:

```bash
make terraform-validate         # fmt -check + init -backend=false + validate for all three roots
```

or one root at a time:

```bash
terraform -chdir=deployment/aws init -backend=false
terraform -chdir=deployment/aws validate
terraform -chdir=deployment/aws fmt -check -recursive
```

## What students should observe

```text
== deployment/aws
Success! The configuration is valid.
== deployment/azure
Success! The configuration is valid.
== deployment/gcp
Success! The configuration is valid.
```

`terraform validate` checks syntax, types and module wiring **without touching a cloud account**. It is
the fastest feedback loop in infrastructure work and it belongs in CI
(`.github/workflows/terraform-validate.yml`).

Also read `deployment/aws/outputs.tf` — nine outputs, and the two that matter operationally are
`application_url` and `backend_health_url`, because `deployment/scripts/smoke_test.sh` resolves them from
state rather than being told a URL.

## Modification students can try

Add an `approval_timeout_hours` variable that flows into `backend_env` as `APPROVAL_TIMEOUT_HOURS`, and
plumb it through all three roots. Three files per cloud, no module changes — that is the shape of a
well-factored root.

Then set `deploy_qdrant_container = false` and `qdrant_url = "https://xyz.cloud.qdrant.io:6333"` in a copy
of the dev tfvars, re-validate, and read the difference in `local.qdrant_url`. Flip
`enable_nat_gateway = true` and count the resources that start billing per hour.

## Common errors

- `terraform init` without `-backend=false` while you have no state bucket yet — it will try to create and
  lock remote state.
- Committing `terraform.tfvars` (git-ignored for a reason) or churning `.terraform.lock.hcl`.
- Changing `project_name` after an apply: most resources are named from `local.name`, so Terraform plans a
  full replacement.
- Putting a secret in `extra_backend_env`. That map becomes plain environment values in the task
  definition; secrets go through `module.secrets`.
- Expecting `validate` to catch cloud-side errors (quota, IAM, name collisions). Only `plan` and `apply`
  see those.

## Production extension

Split state per layer (network vs application), post `terraform plan` as a PR comment, enforce policy with
OPA/Sentinel or `checkov` (already in `security.yml`), use separate accounts/subscriptions/projects per
environment rather than only separate state keys — and add a managed Postgres (or Supabase) so both the
business database and the LangGraph checkpoints live outside the containers.
