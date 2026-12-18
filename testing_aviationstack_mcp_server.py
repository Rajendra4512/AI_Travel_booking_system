"""
Smoke-test script for the local AviationStack MCP Server (`aviationstack_mcp`).

Spawns `python -m aviationstack_mcp mcp run` over stdio and lists all registered
flight/airport/airline MCP tools to verify installation and environment keys.
"""

# ── Imports & Environment Setup ───────────────────────────────────────────────
import os
import sys
from dotenv import load_dotenv
from langchain_mcp_adapters.client import MultiServerMCPClient

load_dotenv()

AVIATION_STACK_API_KEY = (
    os.getenv("AVIATIONSTACK_API_KEY")
    or os.getenv("AVIATION_STACK_API_KEY")
    or ""
)

# ── MCP Client Configuration (AviationStack Server Only) ──────────────────────
client = MultiServerMCPClient(
    {
        "aviationstack": {
            "transport": "stdio",
            "command": sys.executable,
            "args": [
                "-m",
                "aviationstack_mcp",
                "mcp",
                "run"
            ],
            "env": {
                **os.environ,
                "AVIATION_STACK_API_KEY": AVIATION_STACK_API_KEY,
                "AVIATIONSTACK_API_KEY": AVIATION_STACK_API_KEY,
            }
        }
    }
)


# ── Async Tool Discovery Test ─────────────────────────────────────────────────
import asyncio

async def main():
    """Connect to the AviationStack MCP server and print each available tool name."""

    tools = await client.get_tools()

    print("\nAvailable Tools:\n")

    for tool in tools:
        print(tool.name)

# ── Script Entrypoint ─────────────────────────────────────────────────────────
if __name__ == "__main__":
    asyncio.run(main())