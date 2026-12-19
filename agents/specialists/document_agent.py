"""Document Agent: generates proposals, meeting summaries, sales briefs and follow-up documents (markdown)."""

from __future__ import annotations

from typing import Any

from agents import prompts
from agents.schemas import DocumentOut
from agents.specialists.base import call_structured, is_offline_demo_text

KINDS = ("proposal", "meeting_summary", "sales_brief", "follow_up")


class DocumentAgent:
    name = "document_agent"
    role = "Document generation"
    description = (
        "Generates proposals, meeting summaries, sales briefs and follow-up documents from workflow facts."
    )
    tools = ["generate_document"]

    async def generate(self, kind: str, facts: dict[str, Any]) -> tuple[str, str, dict[str, Any], int]:
        """Returns (title, markdown, usage, duration_ms)."""
        if kind not in KINDS:
            raise ValueError(f"unknown document kind {kind}")
        fact_lines = "\n".join(f"- {k}: {v}" for k, v in facts.items() if v not in (None, "", [], {}))
        result, usage, ms = await call_structured(
            DocumentOut, prompts.DOCUMENT_SYSTEM, f"Document kind: {kind}\nFacts:\n{fact_lines}"
        )
        title, body = result.title, result.body_markdown
        if is_offline_demo_text(title) or not title:
            title = f"{kind.replace('_', ' ').title()} - {facts.get('company', 'Prospect')}"
        if is_offline_demo_text(body) or len(body) < 80:
            body = self._template(kind, facts)
        return title, body, usage, ms

    @staticmethod
    def _template(kind: str, f: dict[str, Any]) -> str:
        company = f.get("company", "the prospect")
        products = ", ".join(f.get("products") or ["Meridian platform"])
        evidence = "\n".join(f"- {e}" for e in (f.get("evidence") or [])[:4]) or "- (no knowledge references)"
        if kind == "proposal":
            return (
                f"# Proposal for {company}\n\n## Understanding of your needs\n{f.get('need', 'n/a')}\n\n"
                f"## Proposed solution\n{products}\n\n## Why Meridian\n{evidence}\n\n"
                f"## Next steps\n1. Discovery call\n2. Tailored demo\n3. Pilot scope & commercial proposal\n\n"
                f"_Pricing is indicative and subject to a formal quote._"
            )
        if kind == "meeting_summary":
            return (
                f"# Meeting summary - {company}\n\n## Attendees\n- {f.get('contact', 'prospect contact')}\n- Meridian sales\n\n"
                f"## Discussion\n- Need: {f.get('need', 'n/a')}\n- Products discussed: {products}\n- Timeline: {f.get('timeline', 'unknown')}\n\n"
                f"## Actions\n- Send follow-up materials\n- Confirm next meeting"
            )
        if kind == "sales_brief":
            return (
                f"# Sales brief - {company}\n\n## Company\n{f.get('research', 'n/a')}\n\n## Inquiry\n{f.get('need', 'n/a')}\n\n"
                f"## Qualification\n- Fit: {f.get('fit', 'n/a')} (score {f.get('score', 'n/a')})\n- Recommended next step: {f.get('next_step', 'n/a')}\n\n"
                f"## Products\n{products}\n\n## Supporting knowledge\n{evidence}"
            )
        return (
            f"# Follow-up - {company}\n\nHi {f.get('contact', 'there')},\n\nThanks again for your interest in {products}. "
            f"As discussed, here are the next steps:\n\n1. Review the attached material\n2. Confirm a time for the next conversation\n\n"
            f"Best regards,\nMeridian Sales Team"
        )
