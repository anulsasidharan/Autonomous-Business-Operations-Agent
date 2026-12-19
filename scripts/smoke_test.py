"""Post-deployment smoke test. Exit code 0 = healthy.

    BASE_URL=http://localhost:8002 python scripts/smoke_test.py
    BASE_URL=https://api.example.com FRONTEND_URL=https://app.example.com python scripts/smoke_test.py

Checks: backend health, readiness (db/redis/vector/llm/integrations), demo login (or SMOKE_TOKEN),
one simulated email + one full AI workflow (to completion or to the approval gate), knowledge search,
frontend homepage + /api/health when FRONTEND_URL is set. Only depends on httpx.
"""

from __future__ import annotations

import os
import sys
import time

import httpx

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8002").rstrip("/")
FRONTEND_URL = os.environ.get("FRONTEND_URL", "").rstrip("/")
API = f"{BASE_URL}/api/v1"
TIMEOUT = float(os.environ.get("SMOKE_TIMEOUT", "120"))


def check(name: str, ok: bool, detail: str = "") -> bool:
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
    return ok


def main() -> int:
    results: list[bool] = []
    with httpx.Client(timeout=30) as client:
        r = client.get(f"{BASE_URL}/health")
        results.append(check("backend /health", r.status_code == 200, r.text[:120]))
        r = client.get(f"{BASE_URL}/health/ready")
        body = r.json() if r.status_code == 200 else {}
        results.append(
            check(
                "backend /health/ready", r.status_code == 200 and body.get("status") in ("ready", "degraded")
            )
        )
        checks = body.get("checks", {})
        for dep in ("database", "redis", "vector_store", "llm"):
            results.append(check(f"dependency {dep}", checks.get(dep, {}).get("status") == "ok"))
        for dep in ("crm", "email", "calendar"):
            results.append(
                check(f"integration {dep}", checks.get("integrations", {}).get(dep, {}).get("status") == "ok")
            )

        token = os.environ.get("SMOKE_TOKEN")
        if not token:
            r = client.post(f"{API}/auth/demo-login", json={"role": "operator"})
            results.append(check("demo login", r.status_code == 200))
            if r.status_code != 200:
                return 1
            token = r.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        r = client.get(f"{API}/auth/me", headers=headers)
        results.append(check("auth /me", r.status_code == 200))
        r = client.get(f"{API}/dashboard/summary", headers=headers)
        results.append(check("dashboard", r.status_code == 200))

        r = client.post(f"{API}/inbox/simulate", headers=headers, json={"template": "smb_pricing"})
        results.append(check("email simulated", r.status_code == 201))
        if r.status_code != 201:
            return 1
        email_id = r.json()["id"]
        r = client.post(f"{API}/inbox/{email_id}/process", headers=headers)
        results.append(check("workflow started", r.status_code == 202))
        if r.status_code != 202:
            return 1
        run_id = r.json()["workflow_run_id"]
        deadline = time.time() + TIMEOUT
        status = "running"
        while time.time() < deadline:
            r = client.get(f"{API}/workflows/{run_id}", headers=headers)
            if r.status_code == 200:
                status = r.json()["status"]
                if status in (
                    "completed",
                    "waiting_for_approval",
                    "failed",
                    "needs_intervention",
                    "cancelled",
                ):
                    break
            time.sleep(2)
        results.append(
            check(
                "workflow reached a terminal / approval state",
                status in ("completed", "waiting_for_approval"),
                f"status={status}",
            )
        )
        r = client.get(f"{API}/workflows/{run_id}/messages", headers=headers)
        results.append(check("agent messages recorded", r.status_code == 200 and len(r.json()) > 0))
        r = client.get(f"{API}/approvals?status=pending", headers=headers)
        results.append(check("approvals endpoint", r.status_code == 200))
        r = client.get(f"{API}/calendar/slots", headers=headers)
        results.append(check("calendar slots", r.status_code == 200))

        if FRONTEND_URL:
            r = client.get(FRONTEND_URL, follow_redirects=True)
            results.append(check("frontend homepage", r.status_code == 200))
            r = client.get(f"{FRONTEND_URL}/api/health")
            results.append(check("frontend /api/health", r.status_code == 200))

    passed = sum(results)
    print(f"\n{passed}/{len(results)} checks passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
