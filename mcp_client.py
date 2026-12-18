"""
Multi-Server MCP (Model Context Protocol) Client.

Configures and lazily initializes connections to three MCP servers:
1. Tavily (remote streamable HTTP) — web & hotel/attraction search.
2. AviationStack (local stdio subprocess) — airport and airline reference data.
3. Custom Weather Server (local FastMCP stdio subprocess) — OpenWeatherMap data.

Also provides a lightweight Groq-powered `extract_destination()` helper used by
the weather and sightseeing agents.
"""

# ── Imports & Environment Loading ─────────────────────────────────────────────
import os
import sys
import asyncio
from pathlib import Path

from dotenv import load_dotenv
from langchain_mcp_adapters.client import MultiServerMCPClient

load_dotenv(override=True)

# Cross-platform path to the local custom Weather MCP script
BASE_DIR = Path(__file__).resolve().parent
WEATHER_SERVER_PATH = str(BASE_DIR / "custom_weather_mcp_server.py")

# API keys with fallback support for alternate env variable names
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "")
AVIATION_STACK_API_KEY = (
    os.getenv("AVIATIONSTACK_API_KEY")
    or os.getenv("AVIATION_STACK_API_KEY")
    or ""
)
OPENWEATHER_API_KEY = (
    os.getenv("OPENWEATHER_API_KEY")
    or os.getenv("OPENWEATHERMAP_API_KEY")
    or ""
)

# ── MCP Client Configuration (Remote HTTP + Local Stdio Subprocesses) ─────────
client = MultiServerMCPClient(
    {
        "tavily": {
            "transport": "streamable_http",
            "url": f"https://mcp.tavily.com/mcp/?tavilyApiKey={TAVILY_API_KEY}",
        },
        "aviationstack": {
            "transport": "stdio",
            "command": sys.executable,
            "args": [
                "-m",
                "aviationstack_mcp",
                "mcp",
                "run",
            ],
            "env": {
                **os.environ,
                "AVIATION_STACK_API_KEY": AVIATION_STACK_API_KEY,
                "AVIATIONSTACK_API_KEY": AVIATION_STACK_API_KEY,
            },
        },
        "weather": {
            "transport": "stdio",
            "command": sys.executable,
            "args": [
                WEATHER_SERVER_PATH,
            ],
            "env": {
                **os.environ,
                "OPENWEATHER_API_KEY": OPENWEATHER_API_KEY,
                "OPENWEATHERMAP_API_KEY": OPENWEATHER_API_KEY,
            },
        },
    }
)


# tools discovery
# async def main():

#     tools = await client.get_tools()

#     print("\nAvailable MCP Tools:\n")

#     for tool in tools:
#         print(tool.name)


# async def main():
#     tools = await client.get_tools()

#     search_tool = next(
#         tool
#         for tool in tools
#         if tool.name == "tavily_search"
#     )

#     result = await search_tool.ainvoke(
#         {
#             "query": "Best hotels in Delhi"
#         }
#     )

#     print(result)

# asyncio.run(main()) 


# search_tool = None

# async def initialize_mcp():
#     global search_tool
#     if search_tool is not None:
#         return

#     tools = await client.get_tools()
#     print("\nAvailable MCP Tools:")

#     for tool in tools:
#         print(tool.name)

#     search_tool = next(
#         tool
#         for tool in tools
#         if tool.name == "tavily_search"
#     )



# ── Lazy Tool Discovery & Cached MCP Tool Handles ─────────────────────────────
search_tool = None
aviation_tools = {}

async def initialize_mcp():
    """Discover and cache Tavily and AviationStack MCP tools on first use."""

    global search_tool
    global aviation_tools

    if search_tool is not None and aviation_tools:
        return

    tools = await client.get_tools()

    print("\nAvailable MCP Tools:\n")

    for tool in tools:
        print(tool.name)

    search_tool = next(
        tool
        for tool in tools
        if tool.name == "tavily_search"
    )

    aviation_tools = {
        tool.name: tool
        for tool in tools
        if tool.name != "tavily_search"
    }





# ── Tavily & AviationStack Tool Wrappers ──────────────────────────────────────
async def tavily_mcp_search(query: str):
    """Run a web search query through the remote Tavily MCP server."""
    await initialize_mcp()
    result = await search_tool.ainvoke(
        {
            "query": query
        }
    )
    return result




async def aviation_mcp_call(
    tool_name: str,
    tool_args: dict = None
):
    """Invoke a named AviationStack MCP tool with optional arguments."""

    tools = await client.get_tools()

    tool = next(
        t for t in tools
        if t.name == tool_name
    )

    result = await tool.ainvoke(
        tool_args or {}
    )

    return result



async def get_airports():
    """Fetch airport listings using the cached `list_airports` MCP tool."""

    await initialize_mcp()

    tool = aviation_tools.get("list_airports")

    if not tool:
        return "Airport tool unavailable"

    result = await tool.ainvoke({})

    return result


async def get_airlines():
    """Fetch airline listings using the cached `list_airlines` MCP tool."""

    await initialize_mcp()

    tool = aviation_tools.get("list_airlines")

    if not tool:
        return "Airline tool unavailable"

    result = await tool.ainvoke({})

    return result





# ── Weather MCP Tool Discovery & Wrappers ─────────────────────────────────────
weather_tool = None
forecast_tool = None


async def initialize_weather_tools():
    """Discover and cache `get_current_weather` and `get_forecast` tools on first use."""

    global weather_tool, forecast_tool

    if weather_tool is not None:
        return

    tools = await client.get_tools()

    weather_tool = next(
        t for t in tools
        if t.name == "get_current_weather"
    )

    forecast_tool = next(
        t for t in tools
        if t.name == "get_forecast"
    )


async def weather_mcp_search(city: str):
    """Fetch current weather conditions for a city via the local Weather MCP server."""

    await initialize_weather_tools()

    return await weather_tool.ainvoke(
        {
            "city": city
        }
    )


async def forecast_mcp_search(city: str):
    """Fetch upcoming weather forecast entries for a city via the local Weather MCP server."""

    await initialize_weather_tools()

    return await forecast_tool.ainvoke(
        {
            "city": city
        }
    )




# ── Destination Extractor (Groq LLM Helper) ───────────────────────────────────
from langchain_groq import ChatGroq

GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

# LLM
llm = ChatGroq(
    model=GROQ_MODEL
)

###################################
# Destination Extractor
###################################

def extract_destination(query: str):
    """Use Groq to extract a concise destination city or country name from a free-text travel query."""

    prompt = f"""
    Extract only the destination city or country.

    Query:
    {query}

    Return only destination name.
    """

    response = llm.invoke(prompt)

    return response.content.strip()


# ── Standalone Tool Discovery Entrypoint ──────────────────────────────────────
if __name__ == "__main__":
    asyncio.run(initialize_mcp())