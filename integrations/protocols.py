"""Integration interfaces (Protocols).

TEACHING POINT: the agents depend on these *interfaces*. `integrations/mock/`
implements them safely for demos (nothing leaves the process); a real
HubSpot / Gmail / Google Calendar / Tavily adapter can be added later without
touching agent code. `integrations/factory.py` chooses by configuration.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol


class CRMService(Protocol):
    async def get_company(self, name: str = "", domain: str = "") -> dict[str, Any] | None: ...

    async def get_contact(self, email: str) -> dict[str, Any] | None: ...

    async def get_history(self, company_id: str) -> dict[str, Any]: ...

    async def update_record(self, entity: str, crm_id: str, changes: dict[str, Any]) -> dict[str, Any]: ...


class EmailService(Protocol):
    async def list_inbox(self, folder: str = "inbox") -> list[dict[str, Any]]: ...

    async def send(self, to: str, subject: str, body: str) -> dict[str, Any]: ...


class CalendarService(Protocol):
    async def available_slots(
        self, start: datetime, end: datetime, duration_minutes: int = 30
    ) -> list[dict[str, str]]: ...

    async def create_meeting(
        self, title: str, start: datetime, end: datetime, attendees: list[str]
    ) -> dict[str, Any]: ...


class ResearchService(Protocol):
    async def research_company(self, name: str, domain: str = "") -> dict[str, Any]: ...


class DocumentStorageService(Protocol):
    async def store(self, name: str, content: str) -> dict[str, Any]: ...


class TaskService(Protocol):
    async def create_task(self, title: str, due_at: datetime, description: str = "") -> dict[str, Any]: ...
