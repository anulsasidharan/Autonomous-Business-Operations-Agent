"""Tool permissioning.

TEACHING POINT: an agent may *propose* any action but only *execute* safe ones.
`ToolPolicy` classifies every tool as read-only or approval-required.
Approval-required tools return `ApprovalRequired` instead of running, and the
LangGraph pauses for a human (send_email, CRM mutation, meeting creation).
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any

from langchain_core.tools import BaseTool

from app.core.config import settings


@dataclass
class ToolPolicy:
    name: str
    description: str
    requires_approval: bool = False
    roles_allowed: tuple[str, ...] = ("operator", "admin")
    external_side_effect: bool = False


@dataclass
class ApprovalRequired:
    tool: str
    arguments: dict[str, Any]
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": "approval_required",
            "tool": self.tool,
            "arguments": self.arguments,
            "reason": self.reason,
        }


@dataclass
class ToolResult:
    tool: str
    arguments: dict[str, Any]
    ok: bool
    output: Any = None
    error: str | None = None
    duration_ms: int = 0
    approval_required: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": self.tool,
            "ok": self.ok,
            "output": self.output,
            "error": self.error,
            "duration_ms": self.duration_ms,
            "approval_required": self.approval_required,
        }


TOOL_POLICIES: dict[str, ToolPolicy] = {
    "get_company": ToolPolicy(
        "get_company", "Read a company from the CRM", roles_allowed=("viewer", "operator", "admin")
    ),
    "get_contact": ToolPolicy("get_contact", "Read a contact from the CRM"),
    "get_crm_history": ToolPolicy("get_crm_history", "Read opportunities and activity history"),
    "research_company": ToolPolicy("research_company", "Research a company (mock or web)"),
    "search_knowledge": ToolPolicy(
        "search_knowledge",
        "Search product / pricing / policy knowledge",
        roles_allowed=("viewer", "operator", "admin"),
    ),
    "list_calendar_slots": ToolPolicy("list_calendar_slots", "Read free meeting slots"),
    "list_open_tasks": ToolPolicy(
        "list_open_tasks", "Read open follow-up tasks", roles_allowed=("viewer", "operator", "admin")
    ),
    "create_task": ToolPolicy("create_task", "Create an internal follow-up task"),
    "generate_document": ToolPolicy("generate_document", "Generate an internal document (proposal, brief)"),
    "send_email": ToolPolicy(
        "send_email",
        "Send an email to an external contact",
        requires_approval=settings.approval_required_send_email,
        external_side_effect=True,
    ),
    "update_crm_record": ToolPolicy(
        "update_crm_record",
        "Mutate a CRM record (lead, opportunity, company)",
        requires_approval=settings.approval_required_crm_update,
        external_side_effect=True,
    ),
    "create_meeting": ToolPolicy(
        "create_meeting",
        "Create a calendar meeting with an external attendee",
        requires_approval=settings.approval_required_create_meeting
        and not settings.demo_auto_approve_meetings,
        external_side_effect=True,
    ),
}


def needs_approval(tool_name: str, arguments: dict[str, Any]) -> tuple[bool, str]:
    policy = TOOL_POLICIES.get(tool_name)
    if policy is None:
        return True, f"unknown tool '{tool_name}' is never auto-executed"
    if policy.requires_approval:
        return True, f"'{tool_name}' has an external side effect and requires human approval"
    return False, ""


class ToolRegistry:
    """Central place that executes tools with policy, timeout and telemetry."""

    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}

    def register(self, tool: BaseTool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> BaseTool:
        return self._tools[name]

    def names(self) -> list[str]:
        return sorted(self._tools)

    def describe(self) -> list[dict[str, Any]]:
        return [
            {
                "name": name,
                "description": tool.description,
                "requires_approval": TOOL_POLICIES.get(name, ToolPolicy(name, "")).requires_approval,
            }
            for name, tool in sorted(self._tools.items())
        ]

    async def execute(self, name: str, arguments: dict[str, Any], *, approved: bool = False) -> ToolResult:
        start = time.perf_counter()
        required, reason = needs_approval(name, arguments)
        if required and not approved:
            return ToolResult(
                tool=name,
                arguments=arguments,
                ok=False,
                output=ApprovalRequired(name, arguments, reason).to_dict(),
                error=reason,
                approval_required=True,
            )
        tool = self._tools.get(name)
        if tool is None:
            return ToolResult(tool=name, arguments=arguments, ok=False, error=f"unknown tool {name}")
        try:
            output = await asyncio.wait_for(tool.ainvoke(arguments), timeout=settings.tool_timeout_seconds)
            result = ToolResult(tool=name, arguments=arguments, ok=True, output=output)
        except TimeoutError:
            result = ToolResult(tool=name, arguments=arguments, ok=False, error="tool timeout")
        except Exception as exc:  # noqa: BLE001 - tool failures must not crash the workflow
            result = ToolResult(
                tool=name, arguments=arguments, ok=False, error=f"{type(exc).__name__}: {exc}"[:500]
            )
        result.duration_ms = int((time.perf_counter() - start) * 1000)
        return result


registry = ToolRegistry()
