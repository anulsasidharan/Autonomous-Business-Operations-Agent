"""Shared helper for specialist agents: one structured LLM call with telemetry + fault injection."""

from __future__ import annotations

import time
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel

from app.core.llm import estimate_cost_usd, get_llm, usage_from_message
from integrations.faults import fault_injector


class LLMProviderError(RuntimeError):
    """Raised when the model provider fails (real 5xx or injected `llm_error`)."""


async def call_structured[T: BaseModel](
    schema: type[T], system_prompt: str, user_prompt: str
) -> tuple[T, dict[str, Any], int]:
    """Run `llm.with_structured_output(schema)` and return (result, usage, duration_ms).

    TEACHING POINT: structured output turns the model into a typed function.
    The Pydantic schema *is* the contract between the LLM and the rest of the app.
    """
    # Demo hook: POST /workflows/simulate-failure {"failure": "llm_error"} makes the *first* call fail.
    await fault_injector.maybe_fail(
        "llm_error", LLMProviderError, "LLM provider returned HTTP 503 (injected)"
    )
    llm = get_llm()
    messages = [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)]
    start = time.perf_counter()
    result: Any
    try:
        runnable = llm.with_structured_output(schema, include_raw=True)
        result = await runnable.ainvoke(messages)
    except TypeError:  # provider does not accept include_raw
        result = await llm.with_structured_output(schema).ainvoke(messages)
    duration_ms = int((time.perf_counter() - start) * 1000)

    if isinstance(result, dict) and "parsed" in result:
        parsed = result["parsed"]
        usage = usage_from_message(result["raw"]) if result.get("raw") is not None else {}
        if parsed is None:
            raise LLMProviderError(
                f"LLM returned unparseable structured output: {result.get('parsing_error')}"
            )
    else:
        parsed = result
        text_len = len(system_prompt) + len(user_prompt)
        prompt_tokens, completion_tokens = max(1, text_len // 4), 120
        model = getattr(llm, "model_name", "fake-chat")
        usage = {
            "model": model,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
            "estimated_cost_usd": estimate_cost_usd(model, prompt_tokens, completion_tokens),
        }
    return parsed, usage, duration_ms


async def call_text(system_prompt: str, user_prompt: str) -> tuple[str, dict[str, Any], int]:
    await fault_injector.maybe_fail(
        "llm_error", LLMProviderError, "LLM provider returned HTTP 503 (injected)"
    )
    llm = get_llm()
    start = time.perf_counter()
    msg = await llm.ainvoke([SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)])
    return str(msg.content), usage_from_message(msg), int((time.perf_counter() - start) * 1000)


def is_offline_demo_text(text: str) -> bool:
    return (
        text.startswith("Offline demo answer") or "Offline demo response" in text or text.startswith("Demo ")
    )
