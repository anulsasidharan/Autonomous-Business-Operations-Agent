#!/usr/bin/env bash
# Post-deployment smoke test: health endpoints + one basic AI workflow.
#
#   ./deployment/scripts/smoke_test.sh <cloud> <env>
#   ./deployment/scripts/smoke_test.sh aws dev
#   BASE_URL=https://my-backend.example.com FRONTEND_URL=https://my-app.example.com ./deployment/scripts/smoke_test.sh aws dev
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
require curl

if [[ -z "${BASE_URL:-}" ]]; then
  tf_init -reconfigure >/dev/null 2>&1 || true
  APP_URL="$(tf_output application_url)"
  case "$CLOUD" in
    aws) BASE_URL="$APP_URL" ;;                     # ALB routes /api and /health to the backend
    *)   BASE_URL="$(tf_output backend_url)" ;;     # separate backend hostname
  esac
  FRONTEND_URL="${FRONTEND_URL:-$APP_URL}"
fi
FRONTEND_URL="${FRONTEND_URL:-$BASE_URL}"
[[ -n "$BASE_URL" ]] || die "BASE_URL not set and no terraform outputs found"

check() {  # check <name> <url> [expected-substring]
  local name="$1" url="$2" expect="${3:-}"
  local body code
  body="$(curl -sS --max-time 20 -w '\n%{http_code}' "$url" || true)"
  code="${body##*$'\n'}"; body="${body%$'\n'*}"
  if [[ "$code" == "200" && ( -z "$expect" || "$body" == *"$expect"* ) ]]; then
    log "PASS $name ($url)"
  else
    die "FAIL $name ($url) -> HTTP $code: ${body:0:200}"
  fi
}

log "smoke testing backend=$BASE_URL frontend=$FRONTEND_URL"
check "backend liveness"  "$BASE_URL/health/live"
check "backend readiness" "$BASE_URL/health/ready" '"status"'
check "frontend health"   "$FRONTEND_URL/api/health" '"ok"'

# The Python smoke test logs in (demo mode), creates a request and runs one
# workflow end-to-end. It lives next to the application so it stays in sync.
if command -v python >/dev/null 2>&1 && [[ -f "$PROJECT_DIR/scripts/smoke_test.py" ]]; then
  log "running application smoke test (scripts/smoke_test.py)"
  BASE_URL="$BASE_URL" python "$PROJECT_DIR/scripts/smoke_test.py"
else
  warn "python or scripts/smoke_test.py not found - skipped workflow smoke test"
fi
log "smoke test passed"
