"""Demo-safe mock integrations backed by the local database / sample data.

Nothing here leaves the process. Every adapter honours the FaultInjector so
failure-recovery demos work exactly like real outages would look to the agents.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.core.database import session_scope
from app.repositories import crm as crm_repo
from app.repositories import ops as ops_repo
from integrations.faults import fault_injector


def _company_dict(c) -> dict[str, Any]:
    return {
        "id": c.id,
        "name": c.name,
        "domain": c.domain,
        "industry": c.industry,
        "size_band": c.size_band,
        "region": c.region,
        "website": c.website,
        "is_existing_customer": c.is_existing_customer,
        "crm_id": c.crm_id,
        "created_at": c.created_at.isoformat(),
    }


def _contact_dict(p) -> dict[str, Any]:
    return {
        "id": p.id,
        "company_id": p.company_id,
        "name": p.name,
        "email": p.email,
        "title": p.title,
        "phone": p.phone,
        "crm_id": p.crm_id,
    }


class MockCRMService:
    """Reads/writes the local companies/contacts/opportunities/activities tables."""

    async def get_company(self, name: str = "", domain: str = "") -> dict[str, Any] | None:
        await fault_injector.maybe_fail("crm_unavailable", ConnectionError, "CRM API unreachable (HTTP 503)")
        async with session_scope() as db:
            company = await crm_repo.find_company_by_domain(db, domain) if domain else None
            if company is None and name:
                company = await crm_repo.find_company_by_name(db, name)
            return _company_dict(company) if company else None

    async def get_contact(self, email: str) -> dict[str, Any] | None:
        await fault_injector.maybe_fail("crm_unavailable", ConnectionError, "CRM API unreachable (HTTP 503)")
        async with session_scope() as db:
            contact = await crm_repo.find_contact_by_email(db, email)
            return _contact_dict(contact) if contact else None

    async def get_history(self, company_id: str) -> dict[str, Any]:
        await fault_injector.maybe_fail("crm_unavailable", ConnectionError, "CRM API unreachable (HTTP 503)")
        async with session_scope() as db:
            company = await crm_repo.get_company(db, company_id)
            contacts = await crm_repo.contacts_for_company(db, company_id)
            opps = await crm_repo.list_opportunities(db, company_id=company_id)
            acts = await crm_repo.activities_for_company(db, company_id, limit=20)
            return {
                "company": _company_dict(company) if company else None,
                "contacts": [_contact_dict(c) for c in contacts],
                "opportunities": [
                    {
                        "id": o.id,
                        "company_id": o.company_id,
                        "name": o.name,
                        "stage": o.stage,
                        "amount": o.amount,
                        "close_date": o.close_date.isoformat() if o.close_date else None,
                        "owner": o.owner,
                        "created_at": o.created_at.isoformat(),
                    }
                    for o in opps
                ],
                "activities": [
                    {
                        "id": a.id,
                        "company_id": a.company_id,
                        "contact_id": a.contact_id,
                        "type": a.type,
                        "summary": a.summary,
                        "occurred_at": a.occurred_at.isoformat(),
                        "actor": a.actor,
                    }
                    for a in acts
                ],
            }

    async def update_record(self, entity: str, crm_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        await fault_injector.maybe_fail("crm_unavailable", ConnectionError, "CRM API unreachable (HTTP 503)")
        async with session_scope() as db:
            if entity == "lead":
                lead = await crm_repo.get_lead(db, crm_id)
                if lead is None:
                    return {"ok": False, "error": "lead not found"}
                for key in ("status", "score", "fit", "estimated_value", "owner"):
                    if key in changes:
                        setattr(lead, key, changes[key])
                await crm_repo.add_activity(
                    db, lead.company_id, "crm_update", f"Lead updated: {json.dumps(changes)[:200]}", "agent"
                )
                return {"ok": True, "entity": entity, "crm_id": crm_id, "applied": changes}
            if entity == "opportunity":
                opp = await crm_repo.get_opportunity(db, crm_id)
                if opp is None:
                    return {"ok": False, "error": "opportunity not found"}
                for key in ("stage", "amount", "name"):
                    if key in changes:
                        setattr(opp, key, changes[key])
                await crm_repo.add_activity(
                    db,
                    opp.company_id,
                    "crm_update",
                    f"Opportunity updated: {json.dumps(changes)[:200]}",
                    "agent",
                )
                return {"ok": True, "entity": entity, "crm_id": crm_id, "applied": changes}
            if entity == "company":
                company = await crm_repo.get_company(db, crm_id)
                if company is None:
                    return {"ok": False, "error": "company not found"}
                for key in ("industry", "size_band", "region", "website"):
                    if key in changes:
                        setattr(company, key, changes[key])
                return {"ok": True, "entity": entity, "crm_id": crm_id, "applied": changes}
            return {"ok": False, "error": f"unknown entity {entity}"}


class MockEmailService:
    def __init__(self) -> None:
        self.outbox: list[dict[str, Any]] = []

    async def list_inbox(self, folder: str = "inbox") -> list[dict[str, Any]]:
        async with session_scope() as db:
            rows = await ops_repo.list_emails(db, folder)
            return [{"id": e.id, "from": e.from_email, "subject": e.subject} for e in rows]

    async def send(self, to: str, subject: str, body: str) -> dict[str, Any]:
        # TEACHING POINT: in demo mode nothing is sent. The "send" is recorded so the UI can show it.
        message = {
            "id": uuid.uuid4().hex,
            "to": to,
            "subject": subject,
            "body": body,
            "status": "queued_demo",
            "sent_at": datetime.now(UTC).isoformat(),
        }
        self.outbox.append(message)
        return message


class MockCalendarService:
    """Business-hours slots minus meetings already in the meetings table."""

    async def available_slots(
        self, start: datetime, end: datetime, duration_minutes: int = 30
    ) -> list[dict[str, str]]:
        await fault_injector.maybe_fail(
            "calendar_failure", ConnectionError, "Calendar provider returned HTTP 500"
        )
        async with session_scope() as db:
            meetings = await ops_repo.list_meetings(db, start, end)
        busy = [(m.start, m.end) for m in meetings]
        slots: list[dict[str, str]] = []
        cursor = start.replace(minute=0, second=0, microsecond=0)
        step = timedelta(minutes=duration_minutes)
        while cursor + step <= end and len(slots) < 40:
            in_hours = settings.business_hours_start <= cursor.hour < settings.business_hours_end
            weekday = cursor.weekday() < 5
            slot_end = cursor + step
            overlaps = any(s < slot_end and e > cursor for s, e in busy)
            if in_hours and weekday and not overlaps and cursor > datetime.now(UTC).replace(tzinfo=None):
                slots.append({"start": cursor.isoformat(), "end": slot_end.isoformat()})
            cursor += step
        return slots

    async def create_meeting(
        self, title: str, start: datetime, end: datetime, attendees: list[str]
    ) -> dict[str, Any]:
        await fault_injector.maybe_fail(
            "calendar_failure", ConnectionError, "Calendar provider returned HTTP 500"
        )
        return {
            "external_id": f"mock-cal-{uuid.uuid4().hex[:8]}",
            "title": title,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "attendees": attendees,
            "provider": "mock",
            "status": "proposed",
        }


class MockResearchService:
    """Returns fixtures from sample_data/research/<domain>.json (or a generic profile)."""

    async def research_company(self, name: str, domain: str = "") -> dict[str, Any]:
        await fault_injector.maybe_hang()
        fixtures = Path(settings.sample_data_dir) / "research"
        candidates = [fixtures / f"{domain.lower()}.json"] if domain else []
        candidates.append(fixtures / f"{name.lower().replace(' ', '-')}.json")
        for path in candidates:
            if path.exists():
                data = json.loads(path.read_text(encoding="utf-8"))
                data["provider"] = "mock"
                return data
        return {
            "company_name": name,
            "summary": f"{name} is a company for which no research fixture exists in demo mode.",
            "industry": "unknown",
            "employee_estimate": 50,
            "tech_signals": [],
            "recent_news": [],
            "fit_notes": ["No public information available in demo mode."],
            "sources": [{"title": "Demo research fixture (none found)", "url": "mock://research"}],
            "provider": "mock",
        }


class MockDocumentStorageService:
    async def store(self, name: str, content: str) -> dict[str, Any]:
        base = Path(settings.sample_data_dir).parent / "data" / "documents"
        base.mkdir(parents=True, exist_ok=True)
        path = base / f"{uuid.uuid4().hex[:8]}-{name}"
        path.write_text(content, encoding="utf-8")
        return {"storage_path": str(path), "bytes": len(content.encode("utf-8"))}


class MockTaskService:
    async def create_task(self, title: str, due_at: datetime, description: str = "") -> dict[str, Any]:
        return {
            "external_id": f"mock-task-{uuid.uuid4().hex[:8]}",
            "title": title,
            "due_at": due_at.isoformat(),
        }
