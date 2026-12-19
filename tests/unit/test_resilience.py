"""Failure recovery: retry with backoff, then fallback, then manual intervention.

TEACHING POINT: `run_with_recovery` is the single place where "the outside
world failed" is turned into a decision. Every attempt is recorded so the UI
and the audit log can show what happened.
"""

from __future__ import annotations

import asyncio

import pytest

from agents.resilience import run_with_recovery


class _Flaky:
    """Fails `fail_times` times, then succeeds."""

    def __init__(self, fail_times: int, error: Exception | None = None) -> None:
        self.fail_times = fail_times
        self.calls = 0
        self.error = error or ConnectionError("CRM API unreachable (HTTP 503)")

    async def __call__(self):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise self.error
        return {"ok": True, "call": self.calls}


async def test_first_attempt_success_records_no_retries():
    fn = _Flaky(0)
    outcome = await run_with_recovery(fn, step="crm_check", tool="get_crm_history", backoff=0)
    assert outcome.ok is True
    assert outcome.attempts == 1
    assert outcome.used_fallback is False
    assert outcome.retries == []
    assert outcome.value == {"ok": True, "call": 1}


async def test_transient_failure_is_retried_then_succeeds():
    fn = _Flaky(1)
    outcome = await run_with_recovery(fn, step="crm_check", tool="get_crm_history", retries=2, backoff=0)
    assert outcome.ok is True
    assert fn.calls == 2
    assert outcome.attempts == 2
    assert len(outcome.retries) == 1
    record = outcome.retries[0]
    assert record["step"] == "crm_check"
    assert record["attempt"] == 1
    assert record["outcome"] == "retried"
    assert "ConnectionError" in record["error"]


async def test_permanent_failure_uses_the_fallback_and_says_so():
    fn = _Flaky(99)

    async def fallback(_exc):
        return {"company": None, "degraded": True}

    outcome = await run_with_recovery(
        fn,
        step="crm_check",
        tool="get_crm_history",
        retries=2,
        backoff=0,
        fallback=fallback,
        fallback_description="CRM unavailable - continuing with an empty snapshot",
    )
    assert outcome.ok is False
    assert outcome.used_fallback is True
    assert outcome.value == {"company": None, "degraded": True}
    assert fn.calls == 3  # first try + 2 retries
    outcomes = [r["outcome"] for r in outcome.retries]
    assert outcomes == ["retried", "retried", "fallback"]
    assert outcome.error is not None and "ConnectionError" in outcome.error


async def test_permanent_failure_without_a_fallback_asks_for_a_human():
    fn = _Flaky(99)
    outcome = await run_with_recovery(fn, step="crm_update", tool="update_crm_record", retries=1, backoff=0)
    assert outcome.ok is False
    assert outcome.used_fallback is False
    assert outcome.value is None
    assert [r["outcome"] for r in outcome.retries] == ["retried", "manual"]


async def test_timeout_is_treated_as_a_failure_and_retried():
    calls = {"n": 0}

    async def slow():
        calls["n"] += 1
        if calls["n"] == 1:
            await asyncio.sleep(0.5)
        return "fast"

    outcome = await run_with_recovery(
        slow, step="research_company", tool="research_company", retries=1, backoff=0, timeout=0.05
    )
    assert outcome.ok is True
    assert outcome.value == "fast"
    assert len(outcome.retries) == 1
    assert "TimeoutError" in outcome.retries[0]["error"]


async def test_every_attempt_is_reported_to_the_tracer():
    class RecordingTracer:
        def __init__(self) -> None:
            self.events: list[tuple[str, str]] = []

        async def retry(self, step, tool, attempt, error):
            self.events.append(("retry", f"{step}:{tool}:{attempt}"))

        async def fallback(self, step, tool, description):
            self.events.append(("fallback", f"{step}:{tool}"))

        async def record(self, event_type, message="", **kw):
            self.events.append((event_type, message))

    tracer = RecordingTracer()

    async def fallback(_exc):
        return "degraded"

    await run_with_recovery(
        _Flaky(99),
        step="schedule_meeting",
        tool="list_calendar_slots",
        tracer=tracer,
        retries=1,
        backoff=0,
        fallback=fallback,
    )
    kinds = [k for k, _ in tracer.events]
    assert kinds == ["retry", "fallback"]

    tracer2 = RecordingTracer()
    await run_with_recovery(
        _Flaky(99), step="crm_update", tool="update_crm_record", tracer=tracer2, retries=0, backoff=0
    )
    assert [k for k, _ in tracer2.events] == ["error"]


@pytest.mark.parametrize("retries", [0, 1, 3])
async def test_retry_budget_is_honoured(retries):
    fn = _Flaky(99)
    outcome = await run_with_recovery(fn, step="s", tool="t", retries=retries, backoff=0)
    assert fn.calls == retries + 1
    assert outcome.attempts == retries + 1
