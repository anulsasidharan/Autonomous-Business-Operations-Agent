#!/usr/bin/env bash
# Roll a service back to its previous revision / image. Never destructive:
# nothing is deleted, traffic simply moves back to a known-good version.
#
#   ./deployment/scripts/rollback.sh <cloud> <env> [<service>] [<revision>]
#   ./deployment/scripts/rollback.sh aws prod            # backend -> previous task definition
#   ./deployment/scripts/rollback.sh azure prod frontend
#   ./deployment/scripts/rollback.sh gcp prod backend <revision-name>
#
# TEACHING POINT: every platform keeps immutable revisions. Rollback = point
# the service at the previous one. Database migrations are NOT rolled back
# automatically - see docs/ROLLBACK.md (expand/contract pattern).
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
SERVICE="${ARG3:-backend}"; TARGET="${ARG4:-}"
[[ "$SERVICE" == backend || "$SERVICE" == frontend ]] || die "service must be backend or frontend"
tf_init -reconfigure >/dev/null 2>&1 || true

case "$CLOUD" in
  aws)
    require aws; require python
    CLUSTER="$(tf_output ecs_cluster_name)"
    FAMILY="$NAME-$SERVICE"
    CURRENT="$(aws ecs describe-services --cluster "$CLUSTER" --services "$SERVICE" --query 'services[0].taskDefinition' --output text)"
    if [[ -z "$TARGET" ]]; then
      # previous ACTIVE revision of the same family
      TARGET="$(aws ecs list-task-definitions --family-prefix "$FAMILY" --status ACTIVE --sort DESC --query 'taskDefinitionArns' --output json \
        | python -c 'import json,sys; arns=json.load(sys.stdin); cur=sys.argv[1]; i=arns.index(cur) if cur in arns else 0; print(arns[i+1] if i+1 < len(arns) else "")' "$CURRENT")"
    fi
    [[ -n "$TARGET" ]] || die "no previous task definition revision found for $FAMILY"
    log "ECS $SERVICE: $CURRENT -> $TARGET"
    aws ecs update-service --cluster "$CLUSTER" --service "$SERVICE" --task-definition "$TARGET" >/dev/null
    aws ecs wait services-stable --cluster "$CLUSTER" --services "$SERVICE"
    ;;
  azure)
    require az
    RG="$(tf_output resource_group_name)"; APP="$NAME-$SERVICE"
    if [[ -z "$TARGET" ]]; then
      TARGET="$(az containerapp revision list -g "$RG" -n "$APP" --query "sort_by([?properties.active==\`false\`], &properties.createdTime)[-1].name" -o tsv)"
    fi
    [[ -n "$TARGET" ]] || die "no previous revision found for $APP (az containerapp revision list)"
    log "Container App $APP: activating revision $TARGET"
    az containerapp revision activate -g "$RG" -n "$APP" --revision "$TARGET" >/dev/null
    az containerapp ingress traffic set -g "$RG" -n "$APP" --revision-weight "$TARGET=100" >/dev/null
    ;;
  gcp)
    require gcloud
    REGION="${GCP_REGION:-us-central1}"; SVC="$NAME-$SERVICE"
    if [[ -z "$TARGET" ]]; then
      TARGET="$(gcloud run revisions list --service "$SVC" --region "$REGION" --format 'value(name)' --sort-by '~metadata.creationTimestamp' | sed -n '2p')"
    fi
    [[ -n "$TARGET" ]] || die "no previous revision found for $SVC (gcloud run revisions list)"
    log "Cloud Run $SVC: 100% traffic -> $TARGET"
    gcloud run services update-traffic "$SVC" --region "$REGION" --to-revisions "$TARGET=100" --quiet
    ;;
esac

log "rollback complete - run smoke_test.sh to confirm, then record it in the deployment audit log"
