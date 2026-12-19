# 15 – Cloud Deployment: AWS, Azure, GCP

## What are we building?

The exact commands to take this project from a laptop to any of the three clouds — plus an honest status
matrix of what has actually been verified, and the one architectural change you must make first.

## Why?

"It works on my machine" is where most course projects stop. The gap between a working Compose stack and a
running cloud service is where students meet registries, secrets, load balancers, health checks and
managed dependencies. For an agent with a **durable pause**, it is also where they meet the question of
where that pause survives a rolling deploy.

## Which concept does it teach?

One architecture, three implementations — and which parts of this system you should not run yourself once
you are paying for uptime.

---

## 1. Status – what is real

| Status | Meaning | Applies to |
|---|---|---|
| **implemented** | the code/config exists in the repository | all 3 Terraform roots, 21 shared modules, `deployment/scripts/*.sh`, `deployment/kubernetes/*`, the 8 GitHub workflows |
| **validated locally** | proven on this machine, in this session | `pytest -q` → **200 passed in 33.11s** · `npm run test` → 11 passed · `npm run build` → 19 routes · `terraform fmt/validate` → 3× `Success! The configuration is valid.` · `bash -n deployment/scripts/*.sh` → clean · `scripts/smoke_test.py` against a local backend → **18/18 checks passed** · a real backend restart mid-approval, resumed over HTTP |
| **requires cloud credentials** | correct as far as it can be checked without an account | `terraform plan` / `apply`, OIDC federation, ECR/ACR/Artifact Registry pushes, ALB / Container Apps / Cloud Run behaviour, Secrets Manager / Key Vault / Secret Manager wiring, Supabase and Qdrant Cloud connectivity |
| **actually deployed** | running in a cloud right now | **nothing** – no cloud credentials were available |

Do not tell a student this has been deployed. It has been *validated* up to the point where an account is
required. `docker compose up` has not been run in this session either — the Compose file is validated by
`tests/deployment/test_deployment_config.py`, not by a container start.

## 2. Architecture mapping

| Purpose | AWS | Azure | GCP |
|---|---|---|---|
| Container registry | ECR | ACR | Artifact Registry |
| Compute | ECS Fargate | Container Apps | Cloud Run v2 |
| Ingress | ALB (path routing) | Container Apps ingress (+ optional App Gateway) | run.app URLs (+ optional HTTPS LB) |
| Secrets | Secrets Manager | Key Vault | Secret Manager |
| Cache | ElastiCache (optional) | Azure Cache (optional) | Memorystore (optional) |
| Logs / metrics | CloudWatch | Log Analytics + App Insights | Cloud Logging + Monitoring |
| Network | VPC | VNet | VPC |

Two dependencies stay **managed and external in every cloud**:

- **Supabase** – Postgres, Auth, Storage, RLS.
- **Qdrant Cloud** – or, for a cheap dev deploy, `deploy_qdrant_container = true`, or
  `vector_store = "memory"` (the knowledge base is re-indexed at startup from `sample_data/`, so an
  in-memory store is genuinely viable for a demo — it is only 44 chunks).

## 3. Deploy to AWS

```bash
cd project-03-business-operations

# 0. once per cloud: create the remote-state bucket + lock table
../shared-infrastructure/terraform/scripts/bootstrap-state-aws.sh

# 1. configuration
cp deployment/aws/environments/dev/terraform.tfvars.example deployment/aws/environments/dev/terraform.tfvars
cp deployment/aws/environments/dev/backend.hcl.example      deployment/aws/environments/dev/backend.hcl
export TF_VAR_jwt_secret="$(openssl rand -hex 32)"
export TF_VAR_llm_api_key="sk-..."                # or keep llm_provider = "fake"
export TF_VAR_database_url="postgresql+asyncpg://..."   # Supabase; omit for the in-container SQLite

# 2. create the registry first, then build and push
terraform -chdir=deployment/aws init -backend-config=environments/dev/backend.hcl
terraform -chdir=deployment/aws apply -target=module.registry -var-file=environments/dev/terraform.tfvars
./deployment/scripts/build_and_push.sh aws dev "$(git rev-parse --short HEAD)"

# 3. deploy
./deployment/scripts/deploy.sh aws dev "$(git rev-parse --short HEAD)"

# 4. verify
./deployment/scripts/smoke_test.sh aws dev

# 5. destroy when the demo is over
./deployment/scripts/destroy.sh aws dev
```

`deploy.sh` refuses `--auto-approve` outside dev:

```bash
if [[ "$AUTO_APPROVE" == true && "$ENVIRONMENT" != "dev" ]]; then
  die "--auto-approve is only allowed for dev. staging/prod require a reviewed plan."
fi
```

and it separates plan from apply on purpose — `--plan-only` writes `tfplan`, a human reviews it, and
`--apply-plan` applies **exactly that saved plan** so nothing can change in between. The same idea as the
product's own approval gate, applied to infrastructure.

## 4. Deploy to Azure

```bash
az login && az account set --subscription "<id>"
../shared-infrastructure/terraform/scripts/bootstrap-state-azure.sh
cp deployment/azure/environments/dev/terraform.tfvars.example deployment/azure/environments/dev/terraform.tfvars
cp deployment/azure/environments/dev/backend.hcl.example      deployment/azure/environments/dev/backend.hcl
terraform -chdir=deployment/azure init -backend-config=environments/dev/backend.hcl
terraform -chdir=deployment/azure apply -target=module.registry -var-file=environments/dev/terraform.tfvars
./deployment/scripts/build_and_push.sh azure dev "$(git rev-parse --short HEAD)"
./deployment/scripts/deploy.sh         azure dev "$(git rev-parse --short HEAD)"
./deployment/scripts/smoke_test.sh     azure dev
./deployment/scripts/destroy.sh        azure dev
```

## 5. Deploy to GCP

```bash
gcloud auth login && gcloud config set project <project-id>
../shared-infrastructure/terraform/scripts/bootstrap-state-gcp.sh
cp deployment/gcp/environments/dev/terraform.tfvars.example deployment/gcp/environments/dev/terraform.tfvars
cp deployment/gcp/environments/dev/backend.hcl.example      deployment/gcp/environments/dev/backend.hcl
terraform -chdir=deployment/gcp init -backend-config=environments/dev/backend.hcl
terraform -chdir=deployment/gcp apply -target=module.registry -var-file=environments/dev/terraform.tfvars
./deployment/scripts/build_and_push.sh gcp dev "$(git rev-parse --short HEAD)"
./deployment/scripts/deploy.sh         gcp dev "$(git rev-parse --short HEAD)"
./deployment/scripts/smoke_test.sh     gcp dev
./deployment/scripts/destroy.sh        gcp dev
```

## 6. Ports: this project gets it right

Project 2 shipped images listening on 8001/3001 while its Terraform roots configured 8000/3000, and the
result was a load-balancer health check that never passed. **Project 3 does not have that bug**, and it is
worth showing students *why*:

```dockerfile
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8002} ..."]
```

```hcl
backend_env  = { ... PORT = "8000" ... }
frontend_env = { ... PORT = "3000" ... }
services = { backend = { port = 8000, health_check_path = "/health/live" }
             frontend = { port = 3000, health_check_path = "/api/health" } }
```

The image takes the port from the platform; the platform tells the load balancer the same number. **The
health check is the contract between your image and your orchestrator** — and the way to honour it is to
have exactly one place that decides.

## 7. Before your first real apply – where does the pause live?

This is the project-3-specific homework, and it is not optional.

`CHECKPOINT_DB_PATH` defaults to `/app/data/checkpoints.db` **inside the container**. In Compose that is a
named volume and it survives a restart. On ECS Fargate, Container Apps or Cloud Run there is no volume: a
new revision is a new filesystem. Deploy as-is and every workflow sitting at `waiting_for_approval` when
you ship becomes unresumable — the `workflow_runs` row still says `waiting_for_approval`, but
`POST /approvals/{id}/approve` answers `workflow is not waiting for approval`.

The fix is one dependency and one variable:

```bash
pip install langgraph-checkpoint-postgres
```

```python
# agents/checkpointer.py
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
saver = AsyncPostgresSaver.from_conn_string(settings.database_url)  # Supabase
await saver.setup()
```

`agents/checkpointer.py` already names this in its module docstring
(*"PRODUCTION EXTENSION: use `langgraph-checkpoint-postgres` pointed at Supabase"*). Until then, treat any
cloud deployment of this project as **demo-only**, and say so.

The same applies to `DATABASE_URL`: the default SQLite file lives in the container too. Point it at
Supabase and both problems go away together.

## 8. Verification after deployment

`deployment/scripts/smoke_test.sh` resolves the URL from Terraform outputs (`application_url`,
`backend_url`) or from `BASE_URL`, and checks the health endpoints and the frontend. The richer check is
the Python one, which drives a **real workflow**:

```text
/health                     backend up
/health/ready               database, redis, vector_store, llm, integrations{crm,email,calendar}
demo login + /auth/me       auth configured
/dashboard/summary          read path
POST /inbox/simulate        an email appears
POST /inbox/{id}/process    a workflow starts
poll /workflows/{id}        reaches completed or waiting_for_approval
/workflows/{id}/messages    agent-to-agent messages were recorded
/approvals?status=pending   the approvals queue answers
/calendar/slots             the calendar adapter answers
```

Locally that is **18/18 checks passed**. Run it against a deployment with
`BASE_URL=https://… FRONTEND_URL=https://… python scripts/smoke_test.py` and it becomes 20 checks.

## Files to open

- `deployment/scripts/deploy.sh`, `build_and_push.sh`, `smoke_test.sh`, `rollback.sh`, `destroy.sh`, `common.sh`
- `deployment/aws/main.tf`, `deployment/azure/main.tf`, `deployment/gcp/main.tf`
- `scripts/smoke_test.py`
- `docs/CLOUD_MAPPING.md`, `docs/CLOUD_COST_GUIDE.md`, `docs/DEPLOYMENT_RUNBOOK.md`, `docs/ROLLBACK.md` (repository root)
- `deployment/kubernetes/README.md` – the optional EKS/AKS/GKE path

## Command to run

Without credentials, everything up to `plan`:

```bash
make terraform-validate
bash -n deployment/scripts/*.sh          # syntax-check the scripts
BASE_URL=http://localhost:8002 .venv/Scripts/python.exe scripts/smoke_test.py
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

and, against a locally running backend:

```text
[PASS] backend /health {"status":"ok","service":"Meridian Operations Agent","version":"0.1.0",...}
[PASS] backend /health/ready
[PASS] dependency database
[PASS] dependency redis
[PASS] dependency vector_store
[PASS] dependency llm
[PASS] integration crm
[PASS] integration email
[PASS] integration calendar
[PASS] demo login
[PASS] auth /me
[PASS] dashboard
[PASS] email simulated
[PASS] workflow started
[PASS] workflow reached a terminal / approval state status=waiting_for_approval
[PASS] agent messages recorded
[PASS] approvals endpoint
[PASS] calendar slots

18/18 checks passed
```

Note line 15: the smoke test treats `waiting_for_approval` as a **success**. A deployment of this system is
healthy when a lead reaches the human gate, not when it finishes — because finishing requires a human.
That single design decision in `scripts/smoke_test.py` is the clearest statement of what this product is.

## Modification students can try

Run `terraform plan` against a free-tier account with `vector_store = "memory"`, `enable_redis = false`,
`deploy_qdrant_container = false`, `enable_nat_gateway = false`, and count the resources that cost money
per hour. Then flip `enable_nat_gateway = true` and re-plan to see what one line of configuration adds.

Then do the honest version of the exercise: set `DATABASE_URL` to a Supabase project, swap the checkpointer
to Postgres (§7), deploy twice in a row with a run paused in between, and confirm the approval still works
after the second deploy.

## Common errors

- Deploying before the registry exists — build and push cannot target a repository Terraform has not
  created yet; hence the `-target=module.registry` step.
- **Shipping with the SQLite checkpointer** (§7). Everything looks fine until the first redeploy.
- Forgetting `CORS_ORIGINS` — the frontend loads and every API call fails in the browser. The roots set it
  from the load-balancer URL.
- Setting `DEMO_MODE=false` without providing `LLM_API_KEY`, a real `DATABASE_URL` and real integration
  adapters. `integrations/factory.py` will raise `NotImplementedError` for `CRM_MODE=hubspot`, which is the
  design working, not a bug.
- Leaving a dev environment running. `destroy.sh` exists for a reason; see `docs/CLOUD_COST_GUIDE.md`.

## Production extension

Move Postgres to Supabase or a managed instance in-region and put the LangGraph checkpoints there too, use
Qdrant Cloud with private networking, put a CDN in front of the frontend, autoscale on request latency, and
run staging and production in separate accounts/subscriptions/projects rather than only separate state
keys. Then add the operational piece this product needs and no infrastructure gives you: an alert on
**approvals older than N hours**.
