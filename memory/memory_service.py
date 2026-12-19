"""Facade over the four memory scopes.

    working   -> Redis, per workflow, temporary         (memory/working_memory.py)
    semantic  -> vector store, organisational knowledge (memory/semantic_memory.py)
    episodic  -> DB, past interactions & outcomes       (memory/episodic_memory.py)
    long_term -> DB, durable customer history           (memory/long_term_memory.py)

`recall(company_id, query)` returns all four for the UI / the agents;
`remember_workflow(state)` is called by the `memory_update` node.
"""

from __future__ import annotations

from typing import Any

from app.core.database import session_scope
from memory.episodic_memory import episodic_memory
from memory.long_term_memory import long_term_memory
from memory.semantic_memory import semantic_memory
from memory.working_memory import working_memory


class MemoryService:
    working = working_memory
    semantic = semantic_memory
    episodic = episodic_memory
    long_term = long_term_memory

    async def recall(
        self, company_id: str | None, query: str = "", workflow_run_id: str | None = None
    ) -> dict[str, Any]:
        async with session_scope() as db:
            episodic = await self.episodic.recall(db, company_id)
            long_term = await self.long_term.recall(db, company_id)
        semantic = await self.semantic.recall(query, top_k=4) if query else []
        working = await self.working.snapshot(workflow_run_id) if workflow_run_id else None
        return {"working": working, "semantic": semantic, "episodic": episodic, "long_term": long_term}

    async def remember_workflow(self, state: dict[str, Any]) -> list[str]:
        """Persist what we learned from a finished workflow. Returns the notes written."""
        lead = state.get("lead") or {}
        company_id = lead.get("company_id")
        company = lead.get("company_name", "the company")
        qualification = state.get("qualification") or {}
        research = state.get("research") or {}
        notes: list[str] = []
        async with session_scope() as db:
            episode = (
                f"Inquiry from {company} ({lead.get('contact_email', '')}): {state.get('inquiry_summary') or lead.get('inquiry_summary', '')}. "
                f"Qualified as {qualification.get('fit', 'n/a')} fit (score {qualification.get('score', 'n/a')}), "
                f"next step {qualification.get('recommended_next_step', 'n/a')}; approval {state.get('approval_status')}; "
                f"outcome {state.get('status')}."
            )
            await self.episodic.remember(
                db,
                company_id,
                state.get("workflow_run_id"),
                episode,
                {"lead_id": lead.get("id"), "status": state.get("status")},
            )
            notes.append(episode)
            if research.get("summary"):
                fact = f"{company}: {research['summary']} Industry: {research.get('industry')}. Size ~{research.get('employee_estimate')}."
                if await self.long_term.remember(
                    db, company_id, fact, {"source": "research", "provider": research.get("provider")}
                ):
                    notes.append(fact)
            if qualification.get("need"):
                pref = f"{company} need: {qualification['need']}; timeline: {qualification.get('timeline', 'unknown')}."
                if await self.long_term.remember(db, company_id, pref, {"source": "qualification"}):
                    notes.append(pref)
            if state.get("meeting_id"):
                note = f"Meeting proposed with {company} (meeting {state['meeting_id']})."
                if await self.long_term.remember(db, company_id, note, {"source": "calendar"}):
                    notes.append(note)
        return notes


memory_service = MemoryService()
