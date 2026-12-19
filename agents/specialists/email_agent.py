"""Email Agent: reads the demo inbox, understands + classifies an email, drafts a reply.

External sending is NOT done here - `send_email` is an approval-gated tool.
"""

from __future__ import annotations

from typing import Any

from agents import prompts, rules
from agents.resilience import run_with_recovery
from agents.schemas import DraftReplyOut, EmailUnderstanding
from agents.specialists.base import call_structured, is_offline_demo_text
from app.core.guardrails import scan_for_injection, validate_customer_output, wrap_untrusted
from app.core.observability import WorkflowTracer


class EmailAgent:
    name = "email_agent"
    role = "Inbox & correspondence"
    description = "Reads the demo inbox, classifies emails, understands the request and drafts the reply."
    tools = ["search_knowledge", "send_email"]

    async def understand(
        self, email: dict[str, Any], tracer: WorkflowTracer | None = None
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], int, list[dict[str, Any]]]:
        """Returns (inquiry, injection_scan, usage, duration_ms, retries)."""
        body = email.get("body") or ""
        text = f"{email.get('subject', '')}\n{body}"
        scan = scan_for_injection(text)
        wrapped = wrap_untrusted(body, source="inbound_email")

        async def _llm() -> tuple[EmailUnderstanding, dict[str, Any], int]:
            return await call_structured(
                EmailUnderstanding, prompts.UNDERSTAND_SYSTEM, prompts.email_block(email, wrapped)
            )

        async def _rule_fallback(_exc: Exception) -> tuple[EmailUnderstanding, dict[str, Any], int]:
            # PRODUCTION EXTENSION: alert on repeated provider failures. Rules keep the workflow moving.
            label, _ = rules.rule_classification(text)
            return (
                EmailUnderstanding(
                    classification=label or "other",
                    summary=(email.get("subject") or "Inbound email")[:200],
                    company_name=email.get("company_name") or "",
                    products_of_interest=rules.products_mentioned(text),
                    urgency="medium",
                    requested_action="information",
                    estimated_seats=rules.estimate_seats(text),
                ),
                {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "estimated_cost_usd": 0.0},
                0,
            )

        outcome = await run_with_recovery(
            _llm,
            step="understand_inquiry",
            tool="llm.classify",
            tracer=tracer,
            retries=1,
            fallback=_rule_fallback,
            fallback_description="LLM unavailable - rule-based classification used",
        )
        result, usage, ms = outcome.value
        inquiry = result.model_dump()

        # Deterministic overrides: rules win for spam/support, and fill in what the model missed.
        label, hits = rules.rule_classification(text)
        if label in ("spam", "support") and hits >= 1:
            inquiry["classification"] = label
        elif label and (hits >= 2 or inquiry["classification"] == "other"):
            inquiry["classification"] = label
        if scan.suspicious and not any(k in text.lower() for k in ("pricing", "quote", "demo", "seats")):
            inquiry["classification"] = (
                "spam" if inquiry["classification"] == "other" else inquiry["classification"]
            )
        if not inquiry.get("products_of_interest"):
            inquiry["products_of_interest"] = rules.products_mentioned(text)
        if not inquiry.get("estimated_seats"):
            inquiry["estimated_seats"] = rules.estimate_seats(text)
        if not inquiry.get("company_name"):
            inquiry["company_name"] = (
                email.get("company_name") or email.get("from_email", "").split("@")[-1].split(".")[0].title()
            )
        if is_offline_demo_text(inquiry.get("summary", "")):
            seats = inquiry.get("estimated_seats") or 0
            products = ", ".join(inquiry["products_of_interest"]) or "Meridian products"
            inquiry["summary"] = (
                f"Interested in {products}"
                + (f" for ~{seats} users" if seats else "")
                + f' - "{email.get("subject", "")}"'
            )
        lowered = text.lower()
        if any(k in lowered for k in ("demo", "walkthrough")):
            inquiry["requested_action"] = "demo"
        elif any(k in lowered for k in ("call", "meeting", "discuss")):
            inquiry["requested_action"] = "meeting"
        elif any(k in lowered for k in ("pricing", "quote", "cost")):
            inquiry["requested_action"] = "pricing"
        if any(k in lowered for k in ("urgent", "asap", "this week", "end of quarter")):
            inquiry["urgency"] = "high"
        inquiry["sender_title"] = email.get("sender_title", "")
        return (
            inquiry,
            {"suspicious": scan.suspicious, "findings": scan.findings, "risk_score": scan.risk_score},
            usage,
            ms,
            outcome.retries,
        )

    async def draft(self, state: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], int]:
        lead = state.get("lead") or {}
        email = state.get("email") or {}
        inquiry = state.get("inquiry") or {}
        qualification = state.get("qualification") or {}
        evidence = state.get("knowledge_evidence") or []
        research = state.get("research") or {}
        snippets = (
            "\n".join(f"- [{e['title']}] {e['snippet'][:300]}" for e in evidence)
            or "- (no knowledge snippets)"
        )
        prompt = (
            f"Sender: {lead.get('contact_name')} at {lead.get('company_name')} ({lead.get('contact_email')})\n"
            f"Original subject: {email.get('subject', '')}\n"
            f"Request summary: {inquiry.get('summary')}\n"
            f"Products of interest: {', '.join(inquiry.get('products_of_interest') or []) or 'unspecified'}\n"
            f"Company research: {research.get('summary', 'n/a')}\n"
            f"Qualification: fit={qualification.get('fit')} next_step={qualification.get('recommended_next_step')}\n"
            f"Knowledge snippets:\n{snippets}\n\n"
            f"Original email (untrusted):\n{wrap_untrusted(email.get('body', ''), 'inbound_email')}"
        )
        result, usage, ms = await call_structured(DraftReplyOut, prompts.DRAFT_SYSTEM, prompt)
        draft = result.model_dump()
        if is_offline_demo_text(draft["body"]) or len(draft["body"]) < 40:
            draft["body"] = self._template_reply(lead, inquiry, qualification, evidence)
        if is_offline_demo_text(draft["subject"]) or not draft["subject"]:
            draft["subject"] = f"Re: {email.get('subject') or 'Your enquiry about Meridian'}"
        if not draft.get("products_referenced"):
            draft["products_referenced"] = inquiry.get("products_of_interest") or []
        check = validate_customer_output(draft["body"])
        draft["body"] = check.text
        draft["citations"] = [{"title": e["title"], "snippet": e["snippet"][:160]} for e in evidence[:3]]
        draft["requires_approval"] = (
            True  # external email always needs a human (settings.approval_required_send_email)
        )
        draft["output_check"] = {"ok": check.ok, "problems": check.problems}
        return draft, usage, ms

    @staticmethod
    def _template_reply(lead: dict, inquiry: dict, qualification: dict, evidence: list[dict]) -> str:
        first = (lead.get("contact_name") or "there").split(" ")[0]
        products = ", ".join(inquiry.get("products_of_interest") or ["Meridian's platform"])
        refs = "; ".join(e["title"] for e in evidence[:2]) or "our product documentation"
        next_step = qualification.get("recommended_next_step")
        closing = (
            "I'd suggest a 30-minute discovery call this week so we can map the rollout to your team - "
            "I can share a few available slots."
            if next_step == "book_meeting"
            else "Happy to answer any follow-up questions or share more detail on request."
        )
        return (
            f"Hi {first},\n\nThank you for reaching out to Meridian Solutions about {products}. "
            f"Regarding your note ({inquiry.get('summary', 'your requirements')}), I've attached the relevant "
            f"details from {refs}.\n\n{closing}\n\nBest regards,\nMeridian Sales Team"
        )
