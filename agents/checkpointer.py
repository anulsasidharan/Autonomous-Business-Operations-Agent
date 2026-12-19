"""LangGraph checkpointer factory (durable workflows).

TEACHING POINT: a checkpointer saves the graph state after every node. That is
what makes `interrupt()` durable: the backend can restart while a lead waits
for approval and `Command(resume=...)` still continues from the same node.
Project 3 defaults to a SQLite *file* so the pause survives restarts.

PRODUCTION EXTENSION: use `langgraph-checkpoint-postgres` pointed at Supabase.
"""

from __future__ import annotations

import os

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver

from app.core.config import settings

_saver: BaseCheckpointSaver | None = None


async def make_checkpointer(path: str | None = None) -> BaseCheckpointSaver:
    """Create a new saver. `":memory:"` => in-process, otherwise a SQLite file."""
    path = path or settings.checkpoint_db_path
    if path == ":memory:":
        return InMemorySaver()
    import aiosqlite
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    conn = await aiosqlite.connect(path)
    saver = AsyncSqliteSaver(conn)
    await saver.setup()
    return saver


async def get_checkpointer() -> BaseCheckpointSaver:
    global _saver
    if _saver is None:
        _saver = await make_checkpointer()
    return _saver


async def close_checkpointer() -> None:
    """Close the SQLite connection behind the checkpointer.

    TEACHING POINT: `aiosqlite` runs the database on a background *non-daemon*
    thread. If nobody closes the connection the interpreter refuses to exit once
    the event loop finishes, so scripts appear to hang after printing their
    result. Always close what you open.
    """
    global _saver
    saver = _saver
    _saver = None
    from agents.graph import reset_graph

    reset_graph()
    conn = getattr(saver, "conn", None)
    if conn is not None and hasattr(conn, "close"):
        try:
            await conn.close()
        except Exception:  # pragma: no cover - best effort on shutdown
            pass


def reset_checkpointer() -> None:
    global _saver
    _saver = None
