"""Test configuration.

TEACHING POINT: the whole suite runs offline - fake LLM, fake embeddings,
in-memory vector store, fakeredis, a temporary SQLite database. Environment
variables MUST be set before `app` is imported because settings are read once.

Unlike projects 1 and 2 the LangGraph checkpointer points at a real SQLite
*file* inside the temp directory: project 3's headline feature is a durable,
resumable workflow, and `tests/workflow/test_durable_resume.py` proves a paused
run can be continued by a brand-new graph object reading that file.
"""

from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path

_TMP = Path(tempfile.gettempdir()) / f"meridian-tests-{uuid.uuid4().hex[:8]}"
_TMP.mkdir(parents=True, exist_ok=True)
_PROJECT_ROOT = Path(__file__).resolve().parents[1]
CHECKPOINT_PATH = (_TMP / "checkpoints.db").as_posix()

os.environ.update(
    {
        "DEMO_MODE": "true",
        "ENVIRONMENT": "test",
        "LLM_PROVIDER": "fake",
        "EMBEDDING_PROVIDER": "fake",
        "VECTOR_STORE": "memory",
        "USE_FAKE_REDIS": "true",
        "REDIS_URL": "",
        "DATABASE_URL": f"sqlite+aiosqlite:///{(_TMP / 'test.db').as_posix()}",
        "CHECKPOINT_DB_PATH": CHECKPOINT_PATH,
        "SAMPLE_DATA_DIR": str(_PROJECT_ROOT / "sample_data"),
        "LOG_LEVEL": "WARNING",
        "RATE_LIMIT_PER_MINUTE": "100000",
        "JWT_SECRET": "test-secret-not-for-production-0123456789abcdef",
        "TOOL_RETRY_BACKOFF_SECONDS": "0.01",
        "TOOL_TIMEOUT_SECONDS": "2",
    }
)

import httpx  # noqa: E402
import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402

from agents.checkpointer import close_checkpointer  # noqa: E402
from app.core.security import DEMO_USERS, create_access_token  # noqa: E402
from app.main import app  # noqa: E402
from app.services.seed_service import bootstrap_demo_data  # noqa: E402

# Seeded ids (sample_data/*.json) - stable so tests can reference them directly.
COMPANY_IDS = {
    "acme": "c0000000-0000-4000-8000-000000000001",
    "brightleaf": "c0000000-0000-4000-8000-000000000002",
    "northwind": "c0000000-0000-4000-8000-000000000003",
    "datastreamly": "c0000000-0000-4000-8000-000000000004",
    "orion": "c0000000-0000-4000-8000-000000000006",
    "verdant": "c0000000-0000-4000-8000-000000000008",
    "quantum": "c0000000-0000-4000-8000-000000000010",
}
LEAD_IDS = {
    "acme": "1d000000-0000-4000-8000-000000000001",
    "brightleaf": "1d000000-0000-4000-8000-000000000002",
    "orion": "1d000000-0000-4000-8000-000000000003",
    "verdant": "1d000000-0000-4000-8000-000000000004",
    "quantum": "1d000000-0000-4000-8000-000000000005",
    "datastreamly": "1d000000-0000-4000-8000-000000000006",
}
EMAIL_IDS = {
    "enterprise": "e0000000-0000-4000-8000-000000000001",
    "smb": "e0000000-0000-4000-8000-000000000002",
    "support": "e0000000-0000-4000-8000-000000000003",
    "partnership": "e0000000-0000-4000-8000-000000000004",
    "spam": "e0000000-0000-4000-8000-000000000005",
    "injection": "e0000000-0000-4000-8000-000000000006",
    "pioneer": "e0000000-0000-4000-8000-000000000007",
    "processed": "e0000000-0000-4000-8000-000000000008",
}
OPPORTUNITY_IDS = {
    "orion": "0b000000-0000-4000-8000-000000000001",
    "verdant": "0b000000-0000-4000-8000-000000000002",
}
TASK_IDS = {"orion": "7a000000-0000-4000-8000-000000000001"}


@pytest_asyncio.fixture(scope="session", autouse=True)
async def _bootstrap():
    await bootstrap_demo_data()
    yield
    # Release the aiosqlite worker thread so pytest can exit cleanly.
    await close_checkpointer()


@pytest_asyncio.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


def _headers(role: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(DEMO_USERS[role])}"}


@pytest.fixture
def admin_headers() -> dict[str, str]:
    return _headers("admin")


@pytest.fixture
def operator_headers() -> dict[str, str]:
    return _headers("operator")


@pytest.fixture
def viewer_headers() -> dict[str, str]:
    return _headers("viewer")


@pytest.fixture
def company_ids() -> dict[str, str]:
    return dict(COMPANY_IDS)


@pytest.fixture
def lead_ids() -> dict[str, str]:
    return dict(LEAD_IDS)


@pytest.fixture
def email_ids() -> dict[str, str]:
    return dict(EMAIL_IDS)


@pytest.fixture
def checkpoint_path() -> str:
    return CHECKPOINT_PATH
