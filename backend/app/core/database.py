"""Async SQLAlchemy engine + session factory.

TEACHING POINT: the same code talks to SQLite (zero-setup demo) or Supabase
PostgreSQL (production) - only DATABASE_URL changes. Models stay portable by
using JSON (not JSONB) and String(36) primary keys.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.core.config import settings


class Base(DeclarativeBase):
    """Declarative base shared by all ORM models."""


def _make_engine():
    url = settings.database_url
    if url.startswith("sqlite"):
        # Make sure the ./data folder exists for file-based SQLite databases.
        path = url.split("///")[-1]
        if path and path != ":memory:":
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        # NullPool: every session gets a fresh aiosqlite connection (safe across event loops / background tasks).
        return create_async_engine(url, connect_args={"timeout": 30}, poolclass=NullPool, echo=False)
    # PRODUCTION EXTENSION: tune pool_size / max_overflow for Postgres, enable SSL for Supabase.
    return create_async_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=10, echo=False)


engine = _make_engine()
SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def create_tables() -> None:
    """Create tables that do not exist yet (demo convenience; real deployments use schema.sql)."""
    from app import models  # noqa: F401 - registers models on Base.metadata

    async with engine.begin() as conn:
        if settings.is_sqlite:
            await conn.exec_driver_sql("PRAGMA journal_mode=WAL")
            await conn.exec_driver_sql("PRAGMA busy_timeout=30000")
        await conn.run_sync(Base.metadata.create_all)


async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one session per request."""
    async with SessionLocal() as session:
        yield session


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """Use outside requests (agents, background tasks, scripts). Commits on success."""
    async with SessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def check_database() -> dict:
    try:
        async with engine.connect() as conn:
            await conn.exec_driver_sql("SELECT 1")
        return {"status": "ok", "detail": "sqlite" if settings.is_sqlite else "postgres"}
    except Exception as exc:  # pragma: no cover - only on broken infra
        return {"status": "error", "detail": str(exc)[:200]}
