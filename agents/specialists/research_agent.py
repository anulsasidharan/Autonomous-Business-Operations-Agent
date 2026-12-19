"""Research Agent: researches the sender's company (mock fixture now, web search later)."""

from __future__ import annotations

from typing import Any

from agents import prompts
from agents.resilience import run_with_recovery
from agents.schemas import CompanyResearchOut
from agents.specialists.base import call_structured, is_offline_demo_text
from app.core.guardrails import wrap_untrusted
from app.core.observability import WorkflowTracer
from app.tools.policy import registry


class ResearchAgent:
    name = "research_agent"
    role = "Company research"
    description = "Researches the prospect's company (mock fixtures in demo mode; web search adapter later)."
    tools = ["research_company"]

    async def run(
        self, company_name: str, domain: str, tracer: WorkflowTracer | None = None
    ) -> tuple[dict[str, Any], dict[str, Any], int, list[dict[str, Any]], bool]:
        """Returns (research, usage, duration_ms, retries, degraded)."""

        async def _tool() -> dict[str, Any]:
            result = await registry.execute("research_company", {"name": company_name, "domain": domain})
            if not result.ok:
                raise (
                    TimeoutError(result.error)
                    if result.error == "tool timeout"
                    else RuntimeError(result.error)
                )
            return result.output

        async def _fallback(_exc: Exception) -> dict[str, Any]:
            return {
                "company_name": company_name,
                "summary": f"Research for {company_name} was unavailable (tool failure); proceeding with CRM data only.",
                "industry": "unknown",
                "employee_estimate": 0,
                "tech_signals": [],
                "recent_news": [],
                "fit_notes": ["Research unavailable - verify manually before the call."],
                "sources": [],
                "provider": "mock",
            }

        outcome = await run_with_recovery(
            _tool,
            step="research_company",
            tool="research_company",
            tracer=tracer,
            retries=1,
            fallback=_fallback,
            fallback_description="research tool unavailable - continuing with minimal profile",
        )
        raw = outcome.value
        if tracer:
            await tracer.tool_call(
                "research_company",
                {"name": company_name, "domain": domain},
                f"provider={raw.get('provider')} ok={outcome.ok}",
                outcome.duration_ms,
                step="research_company",
            )
        if outcome.used_fallback:
            return (
                raw,
                {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "estimated_cost_usd": 0.0},
                outcome.duration_ms,
                outcome.retries,
                True,
            )

        # TEACHING POINT: research text comes from *outside* - wrap it as untrusted before prompting.
        notes = wrap_untrusted(
            f"Summary: {raw.get('summary')}\nIndustry: {raw.get('industry')}\nEmployees: {raw.get('employee_estimate')}\n"
            f"Tech: {', '.join(raw.get('tech_signals', []))}\nNews: {'; '.join(n.get('title', '') for n in raw.get('recent_news', []))}",
            source="web_research",
        )
        result, usage, ms = await call_structured(
            CompanyResearchOut, prompts.RESEARCH_SYSTEM, f"Company: {company_name}\n{notes}"
        )
        research = {
            **raw,
            "company_name": company_name,
            "summary": raw.get("summary") if is_offline_demo_text(result.summary) else result.summary,
            "industry": raw.get("industry")
            if is_offline_demo_text(result.industry) or not result.industry
            else result.industry,
            "employee_estimate": int(raw.get("employee_estimate") or result.employee_estimate or 0),
            "tech_signals": raw.get("tech_signals") or result.tech_signals,
            "fit_notes": raw.get("fit_notes") or result.fit_notes,
            "provider": raw.get("provider", "mock"),
        }
        return research, usage, ms + outcome.duration_ms, outcome.retries, False
