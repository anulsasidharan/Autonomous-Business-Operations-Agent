"""Calendar slot computation (mock provider): business hours, weekdays, no overlaps, no past."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.core.config import settings
from app.core.database import session_scope
from app.repositories import ops as ops_repo
from integrations.mock.services import MockCalendarService


def _naive_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


async def test_slots_are_inside_business_hours_on_weekdays_and_in_the_future():
    start = (_naive_now() + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    slots = await MockCalendarService().available_slots(start, start + timedelta(days=5), 30)
    assert slots, "the demo calendar should always have free slots"
    for slot in slots:
        begin = datetime.fromisoformat(slot["start"])
        end = datetime.fromisoformat(slot["end"])
        assert settings.business_hours_start <= begin.hour < settings.business_hours_end
        assert begin.weekday() < 5
        assert begin > _naive_now()
        assert (end - begin) == timedelta(minutes=30)


async def test_slot_duration_is_configurable():
    start = (_naive_now() + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    slots = await MockCalendarService().available_slots(start, start + timedelta(days=2), 60)
    assert slots
    for slot in slots:
        begin = datetime.fromisoformat(slot["start"])
        end = datetime.fromisoformat(slot["end"])
        assert (end - begin) == timedelta(minutes=60)


async def test_existing_meetings_block_their_slot():
    start = (_naive_now() + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=5)
    calendar = MockCalendarService()
    before = await calendar.available_slots(start, end, 30)
    assert before

    # Book the first genuinely free slot, then prove it disappears from the list.
    busy_start = datetime.fromisoformat(before[0]["start"])
    busy_end = datetime.fromisoformat(before[0]["end"])

    async with session_scope() as db:
        await ops_repo.create_meeting(
            db,
            lead_id=None,
            company_id=None,
            title="Blocked slot (test)",
            start=busy_start,
            end=busy_end,
            attendees=["internal@meridian.demo"],
            provider="mock",
        )
    after = await calendar.available_slots(start, end, 30)
    assert not any(s["start"] == busy_start.isoformat() for s in after)
    assert len(after) == len(before) - 1


async def test_a_window_entirely_in_the_past_yields_no_slots():
    past_end = _naive_now() - timedelta(days=1)
    slots = await MockCalendarService().available_slots(past_end - timedelta(days=3), past_end, 30)
    assert slots == []
