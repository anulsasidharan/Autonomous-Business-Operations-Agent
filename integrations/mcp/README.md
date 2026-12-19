# MCP (Model Context Protocol) - optional integration

```text
Agent  →  MCP client  →  MCP server (integrations/mcp/server.py)  →  Business tools (app/tools/ops_tools.py)
```

The MCP server exposes three **read-only** tools - `get_company`, `search_knowledge`, `list_open_tasks` -
through the same `ToolRegistry` and `ToolPolicy` the API and the LangGraph use. Consequential tools
(`send_email`, `update_crm_record`, `create_meeting`) are deliberately **not** exposed: they stay behind
the human-approval flow.

## Run it

```bash
make mcp                          # = python -m integrations.mcp.client_example
python -m integrations.mcp.server # stdio server on its own (for Claude Desktop / IDEs)
```

Claude Desktop config example:

```json
{
  "mcpServers": {
    "meridian-operations": {
      "command": "python",
      "args": ["-m", "integrations.mcp.server"],
      "cwd": "<repo>/project-03-business-operations",
      "env": { "PYTHONPATH": ".;backend" }
    }
  }
}
```

The API also lists the exposed tools at `GET /api/v1/mcp/tools` (Settings page in the frontend).

## PRODUCTION EXTENSION
Run the server over HTTP/SSE behind authentication, add per-tool scopes, and log every call to `audit_logs`.
