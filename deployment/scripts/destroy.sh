#!/usr/bin/env bash
# Tear down EVERYTHING for one cloud + environment (stop paying for it).
#
#   ./deployment/scripts/destroy.sh <cloud> <env>
#   ./deployment/scripts/destroy.sh aws dev
#
# Managed Supabase / Qdrant Cloud / Neo4j Aura are external and untouched.
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
require terraform
[[ -f "$TF_VARS" ]] || die "missing $TF_VARS"
[[ "$ENVIRONMENT" == "prod" && "${I_REALLY_WANT_TO_DESTROY_PROD:-}" != "yes" ]] && \
  die "refusing to destroy prod without I_REALLY_WANT_TO_DESTROY_PROD=yes"

tf_init
log "planning destroy for $CLOUD/$ENVIRONMENT"
# shellcheck disable=SC2086
tf plan -destroy -input=false -var-file="$TF_VARS" ${TF_EXTRA_ARGS:-} -out="$TF_DIR/tfplan-destroy"
if [[ "${CONFIRM_DESTROY:-}" != "$ENVIRONMENT" ]]; then
  read -r -p "Destroy ALL resources in $CLOUD/$ENVIRONMENT? Type the environment name to confirm: " answer
  [[ "$answer" == "$ENVIRONMENT" ]] || { log "aborted"; exit 0; }
fi
tf apply -input=false "$TF_DIR/tfplan-destroy"
log "destroyed. Check the console for leftovers (log groups, ECR images, soft-deleted Key Vaults)."
