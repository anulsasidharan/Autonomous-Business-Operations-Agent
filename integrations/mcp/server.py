"""MCP server exposing read-only Meridian operations tools over stdio.

    Agent (any MCP-capable client)
      ↓
    MCP client  (integrations/mcp/client_example.py)
      ↓
    MCP server  (this file)
      ↓
    Business tools (app/tools/ops_tools.py, same ToolPolicy as the API)

Run:  python -m integrations.mcp.server        (PYTHONPATH=.;backend)

TEACHING POINT: MCP (Model Context Protocol) standardises how agents discover
and call tools. Only read-only tools are exposed here; consequential tools
(send_email, update_crm_record, create_meeting) stay behind the API's approval flow.
"""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer

server = MCPServer(
    name="meridian-operations",
    instructions="Read-only Meridian operations tools: company lookup, knowledge search, open tasks.",
)


@server.tool()
async def get_company(name: str = "", domain: str = "") -> dict[str, Any]:
    """Look up a company in the CRM by name or email domain."""
    from app.tools.policy import registry

    return (await registry.execute("get_company", {"name": name, "domain": domain})).to_dict()


@server.tool()
async def search_knowledge(query: str, top_k: int = 4) -> dict[str, Any]:
    """Search Meridian product, pricing, security, SLA and policy knowledge. Returns cited snippets."""
    from app.tools.policy import registry

    return (await registry.execute("search_knowledge", {"query": query, "top_k": top_k})).to_dict()


@server.tool()
async def list_open_tasks(lead_id: str | None = None) -> dict[str, Any]:
    """List open follow-up tasks for the sales team (optionally for one lead)."""
    from app.tools.policy import registry

    return (await registry.execute("list_open_tasks", {"lead_id": lead_id})).to_dict()


async def _bootstrap() -> None:
    from app.services.seed_service import bootstrap_demo_data

    await bootstrap_demo_data()


if __name__ == "__main__":
    import asyncio

    asyncio.run(_bootstrap())
    server.run(transport="stdio")
