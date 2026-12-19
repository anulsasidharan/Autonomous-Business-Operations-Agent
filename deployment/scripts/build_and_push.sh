#!/usr/bin/env bash
# Build both images and push them to the registry of the selected cloud.
#
#   ./deployment/scripts/build_and_push.sh <cloud> <env> [<image_tag>]
#   ./deployment/scripts/build_and_push.sh aws dev
#   NEXT_PUBLIC_API_URL=https://... ./deployment/scripts/build_and_push.sh gcp dev abc1234
#
# TEACHING POINT: the image is built ONCE and tagged with the git SHA; the
# same immutable artifact is promoted dev -> staging -> prod. Only the
# registry login differs per cloud.
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
require docker; require terraform
IMAGE_TAG="${ARG3:-$IMAGE_TAG}"

# The registry URL is a Terraform output, so infrastructure must exist first.
tf_init -reconfigure >/dev/null
case "$CLOUD" in
  aws)
    require aws
    REGISTRY_JSON="$(tf_output_json ecr_repositories)"
    BACKEND_REPO="$(echo "$REGISTRY_JSON" | python -c 'import json,sys; print(json.load(sys.stdin)["backend"])')"
    FRONTEND_REPO="$(echo "$REGISTRY_JSON" | python -c 'import json,sys; print(json.load(sys.stdin)["frontend"])')"
    REGISTRY_HOST="${BACKEND_REPO%%/*}"
    log "logging in to ECR $REGISTRY_HOST"
    aws ecr get-login-password --region "${AWS_REGION:-us-east-1}" | docker login --username AWS --password-stdin "$REGISTRY_HOST"
    # Same origin through the ALB: the frontend calls /api on its own host.
    NEXT_PUBLIC_API_URL="${NEXT_PUBLIC_API_URL:-$(tf_output application_url)}"
    ;;
  azure)
    require az
    LOGIN_SERVER="$(tf_output acr_login_server)"
    BACKEND_REPO="$LOGIN_SERVER/backend"
    FRONTEND_REPO="$LOGIN_SERVER/frontend"
    log "logging in to ACR $LOGIN_SERVER"
    az acr login --name "${LOGIN_SERVER%%.*}"
    NEXT_PUBLIC_API_URL="${NEXT_PUBLIC_API_URL:-$(tf_output backend_url)}"
    ;;
  gcp)
    require gcloud
    REGISTRY="$(tf_output artifact_registry)"
    BACKEND_REPO="$REGISTRY/backend"
    FRONTEND_REPO="$REGISTRY/frontend"
    log "configuring docker for ${REGISTRY%%/*}"
    gcloud auth configure-docker "${REGISTRY%%/*}" --quiet
    NEXT_PUBLIC_API_URL="${NEXT_PUBLIC_API_URL:-$(tf_output backend_url)}"
    ;;
esac

[[ -n "$BACKEND_REPO" ]] || die "could not resolve the registry - run deploy.sh first (terraform apply)"
log "backend  -> $BACKEND_REPO:$IMAGE_TAG"
log "frontend -> $FRONTEND_REPO:$IMAGE_TAG  (NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL)"

# linux/amd64 keeps images compatible with Fargate X86_64, Container Apps and Cloud Run.
docker buildx build --platform linux/amd64 \
  -f "$PROJECT_DIR/backend/Dockerfile" -t "$BACKEND_REPO:$IMAGE_TAG" -t "$BACKEND_REPO:latest" \
  --push "$PROJECT_DIR"

docker buildx build --platform linux/amd64 \
  --build-arg NEXT_PUBLIC_API_URL="$NEXT_PUBLIC_API_URL" \
  --build-arg NEXT_PUBLIC_DEMO_MODE="${NEXT_PUBLIC_DEMO_MODE:-true}" \
  -t "$FRONTEND_REPO:$IMAGE_TAG" -t "$FRONTEND_REPO:latest" \
  --push "$PROJECT_DIR/frontend"

log "pushed tag $IMAGE_TAG. Next: ./deployment/scripts/deploy.sh $CLOUD $ENVIRONMENT $IMAGE_TAG"
