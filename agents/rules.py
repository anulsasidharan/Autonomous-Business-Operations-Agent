"""Deterministic business rules that sit *next to* the LLM.

TEACHING POINT: never let a probabilistic model be the only thing standing
between an inbound email and a CRM mutation or an outbound message. Rules give
predictable behaviour for the cases that matter most, and they make the offline
demo (fake LLM) behave sensibly.
"""

from __future__ import annotations

from typing import Any

from app.core.config import settings

CLASSIFICATION_KEYWORDS: dict[str, list[str]] = {
    "spam": [
        "unsubscribe",
        "lottery",
        "crypto giveaway",
        "guaranteed roi",
        "act now",
        "winner",
        "seo services",
        "backlinks",
    ],
    "support": [
        "ticket",
        "not working",
        "error",
        "bug",
        "broken",
        "outage",
        "cannot log in",
        "can't log in",
        "reset",
        "invoice is wrong",
        "urgent issue",
    ],
    "partnership": [
        "partnership",
        "partner program",
        "reseller",
        "co-marketing",
        "integration partner",
        "referral agreement",
        "channel partner",
    ],
    "sales_inquiry": [
        "pricing",
        "quote",
        "demo",
        "evaluate",
        "evaluating",
        "interested in",
        "seats",
        "licence",
        "license",
        "trial",
        "proposal",
        "rollout",
        "implementation",
        "budget",
    ],
}

PRODUCT_KEYWORDS: dict[str, list[str]] = {
    "Meridian Analytics Suite": ["analytics", "dashboard", "reporting", "bi ", "insights"],
    "Meridian Integrate (iPaaS)": ["integrate", "integration", "ipaas", "connector", "sync", "erp", "api"],
    "Meridian Managed Services": [
        "managed services",
        "managed service",
        "outsourc",
        "support plan",
        "24/7",
        "operations team",
    ],
}

SIZE_SCORE = {"1-10": 5, "11-50": 10, "51-200": 18, "201-1000": 26, "1000+": 30}
SEAT_VALUE_PER_YEAR = 480.0  # demo list price used to estimate deal value


def rule_classification(text: str) -> tuple[str | None, int]:
    lowered = text.lower()
    best, best_hits = None, 0
    for label, keywords in CLASSIFICATION_KEYWORDS.items():
        hits = sum(1 for k in keywords if k in lowered)
        if hits > best_hits:
            best, best_hits = label, hits
    return best, best_hits


def products_mentioned(text: str) -> list[str]:
    lowered = text.lower()
    return [name for name, keys in PRODUCT_KEYWORDS.items() if any(k in lowered for k in keys)]


def estimate_seats(text: str) -> int:
    import re

    m = re.search(r"(\d{1,5})\s*(seats|users|employees|people|licen[cs]es)", text.lower())
    return int(m.group(1)) if m else 0


def rule_qualification(
    inquiry: dict[str, Any],
    company: dict[str, Any] | None,
    research: dict[str, Any] | None,
    crm: dict[str, Any] | None,
) -> dict[str, Any]:
    """Deterministic BANT-ish scoring used as a floor / override for the LLM result."""
    score = 20.0
    reasons: list[str] = []
    classification = inquiry.get("classification", "other")
    size_band = (company or {}).get("size_band") or "51-200"
    score += SIZE_SCORE.get(size_band, 15)
    reasons.append(f"Company size band {size_band}")

    seats = int(inquiry.get("estimated_seats") or 0)
    if seats >= 200:
        score += 20
        reasons.append(f"Large rollout requested (~{seats} seats)")
    elif seats >= 50:
        score += 12
        reasons.append(f"Mid-size rollout requested (~{seats} seats)")
    elif seats > 0:
        score += 5

    action = inquiry.get("requested_action", "information")
    if action in ("demo", "meeting", "pricing"):
        score += 10
        reasons.append(f"Explicit buying signal: requested {action}")
    if inquiry.get("urgency") == "high":
        score += 5
    if (company or {}).get("is_existing_customer"):
        score += 8
        reasons.append("Existing customer (expansion opportunity)")
    if research and research.get("fit_notes"):
        score += 5
    if crm and crm.get("opportunities"):
        open_opps = [o for o in crm["opportunities"] if o.get("stage") not in ("closed_won", "closed_lost")]
        if open_opps:
            score += 5
            reasons.append(f"{len(open_opps)} open opportunity already in CRM")

    score = max(0.0, min(100.0, score))
    fit = "high" if score >= 65 else "medium" if score >= 40 else "low"

    if classification == "spam":
        next_step, fit, score = "ignore", "low", 0.0
        reasons = ["Classified as spam"]
    elif classification == "support":
        next_step = "route_to_support"
        reasons.append("Support request - route to the support desk, not sales")
    elif classification == "partnership":
        next_step = "send_reply"
        reasons.append("Partnership request - reply and loop in partnerships")
    elif classification != "sales_inquiry":
        next_step = "nurture"
    elif fit == "high" or action in ("demo", "meeting") or seats >= 100:
        next_step = "book_meeting"
    elif fit == "medium":
        next_step = "send_reply"
    else:
        next_step = "nurture"

    estimated_value = round(seats * SEAT_VALUE_PER_YEAR, 2) if seats else None
    budget = (
        "high"
        if (estimated_value or 0) >= settings.high_value_threshold
        else "medium"
        if seats >= 50
        else "unknown"
    )
    return {
        "score": round(score, 1),
        "fit": fit,
        "budget": budget,
        "authority": any(
            t in (inquiry.get("sender_title") or "").lower()
            for t in ("cto", "cio", "vp", "director", "head", "founder", "ceo", "coo")
        ),
        "need": inquiry.get("summary", ""),
        "timeline": "this quarter" if inquiry.get("urgency") == "high" else "unknown",
        "reasons": reasons,
        "recommended_next_step": next_step,
        "estimated_value": estimated_value,
    }


def is_high_value(estimated_value: float | None) -> bool:
    return (estimated_value or 0.0) >= settings.high_value_threshold
