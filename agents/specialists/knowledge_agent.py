"""Knowledge Agent: RAG over Meridian products, pricing, security, SLA and policies (semantic memory)."""

from __future__ import annotations

from typing import Any

from app.core.observability import WorkflowTracer
from app.tools.policy import registry


class KnowledgeAgent:
    name = "knowledge_agent"
    role = "Product knowledge (RAG)"
    description = "Searches the product / pricing / policy knowledge base and returns cited evidence."
    tools = ["search_knowledge"]

    async def lookup(
        self, inquiry: dict[str, Any], tracer: WorkflowTracer | None = None
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        products = inquiry.get("products_of_interest") or []
        query = (
            f"{inquiry.get('summary', '')} {' '.join(products)} {inquiry.get('requested_action', '')}".strip()
        )
        if not query:
            query = "Meridian products overview pricing"
        result = await registry.execute("search_knowledge", {"query": query, "top_k": 4})
        evidence = (result.output or {}).get("results", []) if result.ok else []
        if tracer:
            await tracer.tool_call(
                "search_knowledge",
                {"query": query[:120]},
                f"{len(evidence)} snippets",
                result.duration_ms,
                step="knowledge_lookup",
            )
        return evidence, {
            "query": query,
            "took_ms": result.duration_ms,
            "ok": result.ok,
            "error": result.error,
        }
