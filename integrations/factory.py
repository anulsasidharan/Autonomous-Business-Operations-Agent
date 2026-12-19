"""Chooses integration implementations from configuration.

    CRM_MODE=mock|hubspot|salesforce   EMAIL_MODE=mock|gmail|graph
    CALENDAR_MODE=mock|google|microsoft  RESEARCH_MODE=mock|tavily

PRODUCTION EXTENSION: implement the Protocol in `integrations/real/` and return it here.
In DEMO_MODE the mocks are always used so nothing external is ever triggered.
"""

from __future__ import annotations

from functools import lru_cache

from app.core.config import settings
from integrations.mock.services import (
    MockCalendarService,
    MockCRMService,
    MockDocumentStorageService,
    MockEmailService,
    MockResearchService,
    MockTaskService,
)
from integrations.protocols import (
    CalendarService,
    CRMService,
    DocumentStorageService,
    EmailService,
    ResearchService,
    TaskService,
)


def _real_or_mock(mode: str, mock_factory):
    if settings.demo_mode or mode == "mock":
        return mock_factory()
    # PRODUCTION EXTENSION: e.g. `if mode == "hubspot": return HubSpotCRMService(settings.crm_api_key)`
    raise NotImplementedError(
        f"integration mode '{mode}' has no adapter yet - see integrations/real/*.md for what to implement"
    )


@lru_cache(maxsize=1)
def get_crm() -> CRMService:
    return _real_or_mock(settings.crm_mode, MockCRMService)


@lru_cache(maxsize=1)
def get_email() -> EmailService:
    return _real_or_mock(settings.email_mode, MockEmailService)


@lru_cache(maxsize=1)
def get_calendar() -> CalendarService:
    return _real_or_mock(settings.calendar_mode, MockCalendarService)


@lru_cache(maxsize=1)
def get_research() -> ResearchService:
    return _real_or_mock(settings.research_mode, MockResearchService)


@lru_cache(maxsize=1)
def get_document_storage() -> DocumentStorageService:
    return MockDocumentStorageService()


@lru_cache(maxsize=1)
def get_task_service() -> TaskService:
    return MockTaskService()


def integration_modes() -> dict[str, str]:
    return {
        "crm": settings.crm_mode,
        "email": settings.email_mode,
        "calendar": settings.calendar_mode,
        "research": settings.research_mode,
    }


async def check_integrations() -> dict[str, dict[str, str]]:
    """Used by /health/ready."""
    out: dict[str, dict[str, str]] = {}
    for name, factory in (("crm", get_crm), ("email", get_email), ("calendar", get_calendar)):
        try:
            factory()
            out[name] = {"status": "ok", "detail": integration_modes().get(name, "mock")}
        except Exception as exc:  # pragma: no cover
            out[name] = {"status": "error", "detail": str(exc)[:200]}
    return out
