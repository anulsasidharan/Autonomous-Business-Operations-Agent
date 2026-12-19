"""Example MCP client: an agent discovering and calling tools on the Meridian MCP server.

Run:  python -m integrations.mcp.client_example      (PYTHONPATH=.;backend)

The client launches the server as a subprocess over stdio, lists its tools,
and calls `search_knowledge` and `get_company`. Any MCP-capable agent (Claude
Desktop, an IDE, a LangGraph agent with langchain-mcp-adapters) can do the same.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client


async def main() -> None:
    env = dict(os.environ)
    env.setdefault("PYTHONPATH", os.pathsep.join([os.getcwd(), os.path.join(os.getcwd(), "backend")]))
    params = StdioServerParameters(command=sys.executable, args=["-m", "integrations.mcp.server"], env=env)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            print("Tools exposed by the MCP server:")
            for tool in tools.tools:
                print(f"  - {tool.name}: {tool.description}")
            result = await session.call_tool(
                "search_knowledge", {"query": "pricing for 350 users", "top_k": 3}
            )
            for content in result.content:
                if content.type == "text":
                    data = json.loads(content.text)
                    for hit in data.get("output", {}).get("results", []):
                        print(f"  * {hit['title']} (score {hit['score']})")
            result = await session.call_tool("get_company", {"domain": "acmelogistics.com"})
            for content in result.content:
                if content.type == "text":
                    print(
                        "  company:",
                        json.loads(content.text).get("output", {}).get("company", {}).get("name"),
                    )


if __name__ == "__main__":
    asyncio.run(main())
