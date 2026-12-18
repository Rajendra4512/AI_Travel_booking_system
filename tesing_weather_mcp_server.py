"""
Smoke-test script for the local Custom Weather MCP Server (`custom_weather_mcp_server.py`).

Spawns the FastMCP weather server over stdio using the active Python interpreter
and prints all discovered tool names to verify MCP connectivity.
"""

# ── Imports & Environment Setup ───────────────────────────────────────────────
import os
import sys
from pathlib import Path
from dotenv import load_dotenv
import asyncio

from langchain_mcp_adapters.client import MultiServerMCPClient
load_dotenv(override=True)

OPENWEATHER_API_KEY = (
    os.getenv("OPENWEATHER_API_KEY")
    or os.getenv("OPENWEATHERMAP_API_KEY")
    or ""
)
WEATHER_SERVER_PATH = str(Path(__file__).resolve().parent / "custom_weather_mcp_server.py")

# ── MCP Client Configuration (Weather Server Only) ────────────────────────────
client = MultiServerMCPClient(
    {
        "weather": {
            "transport": "stdio",
            "command": sys.executable,
            "args": [
                WEATHER_SERVER_PATH
            ],
            "env": {
                **os.environ,
                "OPENWEATHER_API_KEY": OPENWEATHER_API_KEY,
                "OPENWEATHERMAP_API_KEY": OPENWEATHER_API_KEY,
            }
        }
    }
)

# ── Async Tool Discovery Test ─────────────────────────────────────────────────
async def main():
    """Connect to the Weather MCP server and print each available tool name."""

    print("Loading tools...")

    tools = await client.get_tools()

    print("Tools loaded!")

    for tool in tools:
        print(tool.name)

# ── Script Entrypoint ─────────────────────────────────────────────────────────
if __name__ == "__main__":
    asyncio.run(main())