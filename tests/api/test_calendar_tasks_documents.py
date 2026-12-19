"""Calendar slots + meetings (approval gated), tasks and documents."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from tests.conftest import LEAD_IDS, TASK_IDS


def _slot(days: int = 4) -> tuple[str, str]:
    start = (datetime.now(UTC) + timedelta(days=days)).replace(hour=10, minute=0, second=0, microsecond=0)
    return start.isoformat(), (start + timedelta(minutes=30)).isoformat()


async def test_calendar_slots(client, operator_headers):
    r = await client.get("/api/v1/calendar/slots?duration_minutes=30", headers=operator_headers)
    assert r.status_code == 200
    slots = r.json()["slots"]
    assert slots
    for slot in slots:
        begin = datetime.fromisoformat(slot["start"])
        end = datetime.fromisoformat(slot["end"])
        assert end > begin
        assert (end - begin) == timedelta(minutes=30)


async def test_calendar_slots_respect_an_explicit_window(client, operator_headers):
    start = (datetime.now(UTC) + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=2)
    r = await client.get(
        "/api/v1/calendar/slots",
        headers=operator_headers,
        params={"from": start.isoformat(), "to": end.isoformat(), "duration_minutes": 60},
    )
    assert r.status_code == 200
    for slot in r.json()["slots"]:
        assert start.replace(tzinfo=None) <= datetime.fromisoformat(slot["start"]) < end.replace(tzinfo=None)


async def test_slot_duration_is_bounded(client, operator_headers):
    r = await client.get("/api/v1/calendar/slots?duration_minutes=5", headers=operator_headers)
    assert r.status_code == 422


async def test_creating_a_meeting_as_an_operator_needs_approval(client, operator_headers):
    start, end = _slot()
    r = await client.post(
        "/api/v1/calendar/meetings",
        headers=operator_headers,
        json={
            "lead_id": LEAD_IDS["orion"],
            "start": start,
            "end": end,
            "title": "Discovery call - Orion Freight",
            "attendees": ["k.watanabe@orionfreight.com"],
        },
    )
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "pending_approval"
    assert body["approval_request_id"]

    approval = await client.get(f"/api/v1/approvals/{body['approval_request_id']}", headers=operator_headers)
    assert approval.json()["action_type"] == "create_meeting"
    assert approval.json()["risk_level"] == "low"


async def test_an_admin_creates_the_meeting_directly(client, admin_headers):
    start, end = _slot(days=5)
    r = await client.post(
        "/api/v1/calendar/meetings",
        headers=admin_headers,
        json={
            "lead_id": LEAD_IDS["orion"],
            "start": start,
            "end": end,
            "title": "Proposal walkthrough",
            "attendees": ["k.watanabe@orionfreight.com"],
        },
    )
    assert r.status_code == 201
    meeting = r.json()
    assert meeting["id"] and meeting["provider"] == "mock"
    assert meeting["status"] == "proposed"
    assert meeting["attendees"] == ["k.watanabe@orionfreight.com"]


async def test_meeting_creation_validates_lead_and_times(client, admin_headers):
    start, end = _slot()
    missing = await client.post(
        "/api/v1/calendar/meetings",
        headers=admin_headers,
        json={"lead_id": "nope", "start": start, "end": end, "title": "x y", "attendees": []},
    )
    assert missing.status_code == 404
    backwards = await client.post(
        "/api/v1/calendar/meetings",
        headers=admin_headers,
        json={"lead_id": LEAD_IDS["orion"], "start": end, "end": start, "title": "x y", "attendees": []},
    )
    assert backwards.status_code == 422


async def test_listing_meetings(client, operator_headers):
    now = datetime.now(UTC)
    r = await client.get(
        "/api/v1/calendar/meetings",
        headers=operator_headers,
        params={"from": now.isoformat(), "to": (now + timedelta(days=30)).isoformat()},
    )
    assert r.status_code == 200
    meetings = r.json()
    assert meetings
    assert {"id", "title", "start", "end", "attendees", "location", "status", "provider"} <= set(meetings[0])


async def test_tasks_list_and_filters(client, operator_headers):
    r = await client.get("/api/v1/tasks?status=open", headers=operator_headers)
    assert r.status_code == 200
    tasks = r.json()
    assert tasks
    assert all(t["status"] == "open" for t in tasks)
    assert {"id", "title", "description", "due_at", "status", "owner", "created_by", "kind"} <= set(tasks[0])

    soon = (datetime.now(UTC) + timedelta(days=3)).isoformat()
    due = await client.get("/api/v1/tasks", headers=operator_headers, params={"due_before": soon})
    assert due.status_code == 200


async def test_patching_a_task(client, operator_headers):
    new_due = (datetime.now(UTC) + timedelta(days=9)).replace(microsecond=0)
    r = await client.patch(
        f"/api/v1/tasks/{TASK_IDS['orion']}",
        headers=operator_headers,
        json={"status": "done", "due_at": new_due.isoformat()},
    )
    assert r.status_code == 200
    assert r.json()["status"] == "done"
    assert r.json()["due_at"].startswith(new_due.replace(tzinfo=None).isoformat()[:16])

    missing = await client.patch("/api/v1/tasks/nope", headers=operator_headers, json={"status": "done"})
    assert missing.status_code == 404
    invalid = await client.patch(
        f"/api/v1/tasks/{TASK_IDS['orion']}", headers=operator_headers, json={"status": "archived"}
    )
    assert invalid.status_code == 422


async def test_documents_are_generated_listed_and_fetched(client, operator_headers):
    r = await client.post(
        "/api/v1/documents/generate",
        headers=operator_headers,
        json={"lead_id": LEAD_IDS["orion"], "kind": "proposal"},
    )
    assert r.status_code == 201
    doc = r.json()
    assert doc["kind"] == "proposal"
    assert doc["created_by"] == "human"
    assert doc["content"].startswith("#")
    assert doc["content_preview"] == doc["content"][:240]
    assert doc["storage_path"]

    listed = await client.get(
        f"/api/v1/documents?lead_id={LEAD_IDS['orion']}&kind=proposal", headers=operator_headers
    )
    assert doc["id"] in [d["id"] for d in listed.json()]
    assert "content" not in listed.json()[0]  # list view stays small

    fetched = await client.get(f"/api/v1/documents/{doc['id']}", headers=operator_headers)
    assert fetched.status_code == 200
    assert fetched.json()["content"] == doc["content"]

    assert (await client.get("/api/v1/documents/nope", headers=operator_headers)).status_code == 404


async def test_document_generation_validates_its_input(client, operator_headers):
    bad_kind = await client.post(
        "/api/v1/documents/generate",
        headers=operator_headers,
        json={"lead_id": LEAD_IDS["orion"], "kind": "invoice"},
    )
    assert bad_kind.status_code == 422
    missing_lead = await client.post(
        "/api/v1/documents/generate",
        headers=operator_headers,
        json={"lead_id": "nope", "kind": "proposal"},
    )
    assert missing_lead.status_code == 404
