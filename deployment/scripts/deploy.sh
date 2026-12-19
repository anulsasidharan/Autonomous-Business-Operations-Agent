#!/usr/bin/env bash
# terraform init -> plan -> apply for one cloud + environment, then roll the
# services to IMAGE_TAG.
#
#   ./deployment/scripts/deploy.sh <cloud> <env> [<image_tag>] [--auto-approve|--plan-only]
#   ./deployment/scripts/deploy.sh aws dev                      # plan, then ask
#   ./deployment/scripts/deploy.sh aws dev abc1234 --auto-approve   # dev only
#   ./deployment/scripts/deploy.sh azure prod abc1234 --plan-only   # CI: upload tfplan for review
#   ./deployment/scripts/deploy.sh azure prod abc1234 --apply-plan  # CI: apply the reviewed tfplan
#
# TEACHING POINT: plan and apply are separate on purpose. CI uploads the plan
# as an artifact, a human reviews it (required for prod), then apply runs the
# *saved* plan so nothing can change in between.
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
require terraform
IMAGE_TAG="${ARG3:-$IMAGE_TAG}"

AUTO_APPROVE=false; PLAN_ONLY=false; APPLY_PLAN=false
for arg in "${FLAGS[@]+"${FLAGS[@]}"}"; do
  case "$arg" in
    --auto-approve) AUTO_APPROVE=true ;;
    --plan-only) PLAN_ONLY=true ;;
    --apply-plan) APPLY_PLAN=true ;;
    *) die "unknown flag $arg" ;;
  esac
done
if [[ "$AUTO_APPROVE" == true && "$ENVIRONMENT" != "dev" ]]; then
  die "--auto-approve is only allowed for dev. staging/prod require a reviewed plan."
fi
if [[ ! -f "$TF_VARS" ]]; then
  warn "no $TF_VARS - falling back to the committed terraform.tfvars.example (override values with TF_EXTRA_ARGS / TF_VAR_*)"
  TF_VARS="$TF_VARS.example"
fi

log "cloud=$CLOUD env=$ENVIRONMENT image_tag=$IMAGE_TAG"
tf_init

if [[ "$APPLY_PLAN" == true ]]; then
  # The plan was produced (and reviewed/approved) earlier - apply exactly that.
  [[ -f "$TF_DIR/tfplan" ]] || die "no saved plan at $TF_DIR/tfplan (run with --plan-only first)"
  tf apply -input=false "$TF_DIR/tfplan"
else
tf validate
# TF_EXTRA_ARGS lets CI inject account-specific values, e.g. -var project_id=...
# shellcheck disable=SC2086
tf plan -input=false -var-file="$TF_VARS" -var="image_tag=$IMAGE_TAG" ${TF_EXTRA_ARGS:-} -out="$TF_DIR/tfplan"

if [[ "$PLAN_ONLY" == true ]]; then
  log "plan saved to $TF_DIR/tfplan (apply later with: terraform -chdir=$TF_DIR apply tfplan)"; exit 0
fi
if [[ "$AUTO_APPROVE" != true ]]; then
  read -r -p "Apply this plan to $CLOUD/$ENVIRONMENT? [y/N] " answer
  [[ "$answer" =~ ^[Yy]$ ]] || { log "aborted"; exit 0; }
fi
tf apply -input=false "$TF_DIR/tfplan"
fi

# --- roll the running services to the requested image tag --------------------
# Terraform ignores image changes on purpose (lifecycle.ignore_changes) so the
# platform's native rollout/rollback keeps working. Update the image here.
case "$CLOUD" in
  aws)
    require aws
    CLUSTER="$(tf_output ecs_cluster_name)"
    for svc in backend frontend; do
      log "forcing new deployment of ECS service $svc (task definition already references :$IMAGE_TAG)"
      aws ecs update-service --cluster "$CLUSTER" --service "$svc" --force-new-deployment >/dev/null
    done
    log "waiting for services to stabilise"
    aws ecs wait services-stable --cluster "$CLUSTER" --services backend frontend
    ;;
  azure)
    require az
    RG="$(tf_output resource_group_name)"; ACR="$(tf_output acr_login_server)"
    for svc in backend frontend; do
      log "az containerapp update $NAME-$svc -> $ACR/$svc:$IMAGE_TAG"
      az containerapp update -g "$RG" -n "$NAME-$svc" --image "$ACR/$svc:$IMAGE_TAG" >/dev/null
    done
    ;;
  gcp)
    require gcloud
    REGISTRY="$(tf_output artifact_registry)"; REGION="${GCP_REGION:-us-central1}"
    for svc in backend frontend; do
      log "gcloud run deploy $NAME-$svc -> $REGISTRY/$svc:$IMAGE_TAG"
      gcloud run deploy "$NAME-$svc" --region "$REGION" --image "$REGISTRY/$svc:$IMAGE_TAG" --quiet >/dev/null
    done
    ;;
esac

log "deployed. URL: $(tf_output application_url)"
log "next: ./deployment/scripts/smoke_test.sh $CLOUD $ENVIRONMENT"
