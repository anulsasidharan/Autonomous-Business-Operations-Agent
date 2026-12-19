#!/usr/bin/env bash
# Shared helpers for Autonomous Business Operations Agent (Project 3) deployment scripts.
# Sourced by build_and_push.sh / deploy.sh / smoke_test.sh / rollback.sh / destroy.sh
set -euo pipefail

PROJECT_NAME="${PROJECT_NAME:-bizops}"
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DEPLOY_DIR="$PROJECT_DIR/deployment"

# Positional arguments (shared by every script):  <cloud> <env> [<arg3>] [<arg4>]
#   deploy.sh / build_and_push.sh :  <cloud> <env> [<image_tag>]
#   rollback.sh                   :  <cloud> <env> [<service>] [<revision>]
#   smoke_test.sh / destroy.sh    :  <cloud> <env>
# Flags (--auto-approve, --plan-only) are collected separately. Environment
# variables CLOUD / ENVIRONMENT / IMAGE_TAG are fallbacks for the positionals.
POSITIONAL=(); FLAGS=()
for _a in "$@"; do
  case "$_a" in
    --*) FLAGS+=("$_a") ;;
    *)   POSITIONAL+=("$_a") ;;
  esac
done
CLOUD="${POSITIONAL[0]:-${CLOUD:-aws}}"              # aws | azure | gcp
ENVIRONMENT="${POSITIONAL[1]:-${ENVIRONMENT:-dev}}"  # dev | staging | prod
ARG3="${POSITIONAL[2]:-}"
ARG4="${POSITIONAL[3]:-}"
IMAGE_TAG="${IMAGE_TAG:-$(git -C "$PROJECT_DIR" rev-parse --short HEAD 2>/dev/null || echo local)}"
NAME="$PROJECT_NAME-$ENVIRONMENT"

log()  { printf '\033[1;34m[%s]\033[0m %s\n' "$(date +%H:%M:%S)" "$*"; }
warn() { printf '\033[1;33m[warn]\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31m[error]\033[0m %s\n' "$*" >&2; exit 1; }

require() { command -v "$1" >/dev/null 2>&1 || die "missing required tool: $1"; }

case "$CLOUD" in
  aws|azure|gcp) ;;
  *) die "CLOUD must be aws, azure or gcp (got '$CLOUD')" ;;
esac
case "$ENVIRONMENT" in
  dev|staging|prod) ;;
  *) die "ENVIRONMENT must be dev, staging or prod (got '$ENVIRONMENT')" ;;
esac

TF_DIR="$DEPLOY_DIR/$CLOUD"
TF_VARS="$TF_DIR/environments/$ENVIRONMENT/terraform.tfvars"
TF_BACKEND="$TF_DIR/environments/$ENVIRONMENT/backend.hcl"

tf() { terraform -chdir="$TF_DIR" "$@"; }

tf_init() {
  if [[ -f "$TF_BACKEND" ]]; then
    tf init -input=false -backend-config="$TF_BACKEND" "$@"
  else
    warn "no $TF_BACKEND found - using LOCAL state (fine for a solo demo, not for teams)"
    tf init -input=false "$@"
  fi
}

tf_output() { tf output -raw "$1" 2>/dev/null || true; }
tf_output_json() { tf output -json "$1" 2>/dev/null || echo '{}'; }
