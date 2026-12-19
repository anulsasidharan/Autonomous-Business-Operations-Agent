# 14 – CI/CD with GitHub Actions

## What are we building?

Eight workflows at the repository root that cover all three projects: four that run on every pull request
and three that deploy, plus one reusable deployment workflow they share.

## Why?

Tests that only run on a laptop are optional. A pipeline makes them mandatory — and for **this** project it
also makes a promise concrete: the approval gate, the tool policy and the failure-recovery matrix are all
enforced by tests that CI runs on every change, with **no secrets at all**.

## Which concept does it teach?

The CI/CD split. **CI** proves a change is safe: lint, test, scan, build, validate. **CD** ships it: build
and push images, plan, gate, apply, verify, and be able to roll back. Also GitHub Environments as approval
gates and OIDC instead of long-lived cloud keys.

---

## 1. The workflows

| File | Trigger | Does |
|---|---|---|
| `test.yml` | PR + push to main/develop | matrix over the three projects: `ruff check` + `ruff format --check` + `pytest -q --maxfail=5 --junitxml=…`, then `npm ci` + lint + vitest + `next build` |
| `security.yml` | PR + schedule | `secrets-scan` (gitleaks), `python-deps` (pip-audit), `node-deps` (npm audit), `filesystem-scan` (Trivy), `terraform-scan` (checkov) |
| `docker-build.yml` | PR + push | buildx build of both images per project (no push on PR) |
| `terraform-validate.yml` | PR touching infrastructure | `fmt -check` + `init -backend=false` + `validate` for all 9 roots |
| `deploy-dev.yml` | manual, or push to `develop` | build → push → plan → apply → smoke, **no** approval |
| `deploy-staging.yml` | manual | same, GitHub Environment `staging` |
| `deploy-production.yml` | manual | same, Environment `prod-apply` with required reviewers, **plus a rollback action** |
| `_deploy.yml` | called by the three above | the shared implementation |

Composite actions in `.github/actions/` avoid copy-paste: `setup-python-project`, `setup-node-project`,
`cloud-login` (OIDC for all three clouds), `terraform-vars` (secrets → `TF_VAR_*`).

## 2. The CI pipeline

```text
pull request
   ├── test.yml               ruff check + ruff format --check → pytest (200 tests, offline)
   │                          npm ci → eslint → vitest (11 tests) → next build (19 routes)
   ├── security.yml           gitleaks → pip-audit → npm audit → trivy → checkov
   ├── docker-build.yml       docker buildx (backend + frontend), no push
   └── terraform-validate.yml fmt -check → init -backend=false → validate × 9 roots
```

The matrix runs the three projects in parallel with identical steps, which is only possible because every
project has the same layout (`requirements.txt`, `pyproject.toml`, `frontend/package.json`).

Tests run with the offline environment set in the job:

```yaml
env:
  DEMO_MODE: "true"
  LLM_PROVIDER: fake
  EMBEDDING_PROVIDER: fake
  VECTOR_STORE: memory
  USE_FAKE_REDIS: "true"
```

so CI needs **no secrets at all**. Worth stating to students: a test suite that requires an API key is a
test suite that will be skipped.

Two of this project's suites are the ones that make CI meaningful:
`tests/workflow/test_failure_modes.py` (11 tests, five injected outages) and
`tests/workflow/test_durable_resume.py` (a simulated backend restart). Both run in under 16 seconds with
no infrastructure — that is what makes it reasonable to demand them on every pull request.

The pytest report is uploaded as an artifact (`pytest-${{ matrix.project }}`), so a red build is readable
without re-running anything.

## 3. The CD pipeline

```text
workflow_dispatch (project, cloud, image_tag)
   ↓
cloud-login (OIDC)          aws-actions/configure-aws-credentials | azure/login | google-github-actions/auth
   ↓
bootstrap registry          terraform apply -target=module.registry   (first run only)
   ↓
build & push                deployment/scripts/build_and_push.sh <cloud> <env> <tag>
   ↓
terraform plan              uploaded as an artifact BEFORE the gate, so reviewers see it
   ↓
GitHub Environment gate     dev: none · staging: reviewers · production: `prod-apply` required reviewers
   ↓
terraform apply
   ↓
smoke test                  deployment/scripts/smoke_test.sh <cloud> <env>
   ↓
monitoring validation
```

`deploy-production.yml` takes an `action` input of `deploy | rollback`. The rollback job uses the **same**
`prod-apply` approval gate, calls `deployment/scripts/rollback.sh <cloud> prod <service> <revision>`, runs
the post-rollback smoke test and records the result. Its header is worth reading aloud: *"The rollback job
never destroys anything: it moves traffic back to the previous revision."*

There is a pleasing symmetry to point out here. This project spends thirteen stages teaching that a
consequential action needs a human approval and a way back; the pipeline that deploys it is built the same
way — a plan a human reads, a gate a human passes, and a rollback that is a traffic shift rather than a
delete.

## 4. Secrets and OIDC

No cloud access keys are stored. Each cloud is authenticated with a federated identity:

| Cloud | Action | Repository secret / variable |
|---|---|---|
| AWS | `aws-actions/configure-aws-credentials` | `AWS_ROLE_TO_ASSUME`, `AWS_REGION` |
| Azure | `azure/login` (federated) | `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` |
| GCP | `google-github-actions/auth` (WIF) | `GCP_WORKLOAD_IDENTITY_PROVIDER`, `GCP_SERVICE_ACCOUNT` |

Application secrets (`TF_VAR_jwt_secret`, `TF_VAR_llm_api_key`, `TF_VAR_database_url`,
`TF_VAR_supabase_service_role_key`, `TF_VAR_supabase_jwt_secret`, `TF_VAR_langchain_api_key`,
`TF_VAR_qdrant_api_key`) come from GitHub Secrets via the `terraform-vars` composite action, which skips
empty ones. The full list is in `docs/CICD.md` at the repository root.

## Files to open

- `.github/workflows/test.yml` – the matrix and the offline environment
- `.github/workflows/_deploy.yml` – the reusable deploy job
- `.github/workflows/deploy-production.yml` – the approval gate and the rollback action
- `.github/actions/cloud-login/action.yml`, `.github/actions/terraform-vars/action.yml`
- `docs/CICD.md` and `docs/ROLLBACK.md` (repository root)

## Command to run

Locally, run exactly what CI runs:

```bash
make lint                                        # ruff + npm run lint
make test                                        # pytest, 200 tests
cd frontend && npm run test -- --run && npm run build
make terraform-validate
docker build -f backend/Dockerfile -t meridian-backend:ci .
```

Validate the workflow YAML the way CI does:

```bash
docker run --rm -v "$PWD/../.github:/repo/.github" -w /repo rhysd/actionlint:latest -color
```

## What students should observe

Every one of those commands passes locally before it ever runs on GitHub. That is the point of keeping CI
steps identical to the `make` targets: the pipeline holds no secret knowledge.

```text
200 passed in 33.11s

 Test Files  4 passed (4)
      Tests  11 passed (11)

== deployment/aws
Success! The configuration is valid.
== deployment/azure
Success! The configuration is valid.
== deployment/gcp
Success! The configuration is valid.
```

## Modification students can try

Add a job to `test.yml` that runs `python -m tests.evaluation.evaluate` and fails the build if any of the
nine metrics drops below its threshold. You now have quality regression detection in CI — the AI
equivalent of a failing unit test. Then add a second job that runs only
`tests/workflow/test_failure_modes.py` and label it "resilience"; a red badge with that name is worth more
in a review than a green one called "tests".

## Common errors

- Expecting `deploy-dev.yml` to work before the state bucket exists; run the bootstrap script once per cloud.
- Forgetting to create the GitHub Environments (`dev`, `staging`, `prod`, and the `<env>-apply` gates); the
  workflow will not pause where you expect.
- Adding a secret to the repository but not to `terraform-vars`, so Terraform never sees it.
- `paths:` filters excluding your change, so nothing runs and the PR looks green.
- Forgetting `ruff format --check` locally — `make format` fixes it; CI only reports it.
- Deploying a `latest` tag. `deploy-production.yml` requires the image tag that was validated in staging
  for a reason: the whole point of the gate is that the reviewer knows which artefact they approved.

## Production extension

Add a plan-comment bot on PRs that touch `deployment/`, require `test` and `security` as branch-protection
checks, sign images with cosign and verify the signature at deploy time, and record every deployment
(commit, image digest, approver, plan summary) in a change log the deployment agent can read — the same
audit discipline `approval_requests` gives the business workflow.
