"""
Custom Weather MCP Server (FastMCP / stdio).

Exposes two MCP tools backed by the OpenWeatherMap REST API:
- `get_current_weather(city)` — current temperature, humidity, wind, and sky condition.
- `get_forecast(city)` — next 5 three-hour forecast snapshots.

Spawned automatically over stdio by `mcp_client.py`.
"""

# ── Imports & Server Initialization ───────────────────────────────────────────
# pip install mcp requests

from mcp.server.fastmcp import FastMCP
import requests
import os

from dotenv import load_dotenv
load_dotenv()

mcp = FastMCP("Weather Server")


# Read OpenWeatherMap API key (supports both OPENWEATHER_API_KEY and OPENWEATHERMAP_API_KEY)
OPENWEATHER_API_KEY = (
    os.getenv("OPENWEATHER_API_KEY")
    or os.getenv("OPENWEATHERMAP_API_KEY")
    or ""
)

# ── MCP Tool 1: Current Weather ───────────────────────────────────────────────
@mcp.tool()
def get_current_weather(city: str):
    """Return current metric weather metrics for `city` from OpenWeatherMap."""

    response = requests.get(
        "https://api.openweathermap.org/data/2.5/weather",
        params={
            "q": city,
            "appid": OPENWEATHER_API_KEY,
            "units": "metric"
        },
        timeout=15,
    )

    data = response.json()

    if response.status_code != 200:
        return data

    return {
        "city": data["name"],
        "temperature_c": data["main"]["temp"],
        "feels_like_c": data["main"]["feels_like"],
        "humidity": data["main"]["humidity"],
        "condition": data["weather"][0]["description"],
        "wind_speed": data["wind"]["speed"]
    }



# ── MCP Tool 2: Short-Term Forecast ───────────────────────────────────────────
@mcp.tool()
def get_forecast(city: str):
    """Return the first 5 upcoming 3-hour forecast entries for `city` from OpenWeatherMap."""

    url = (
        "https://api.openweathermap.org/data/2.5/forecast"
    )

    params = {
        "q": city,
        "appid": OPENWEATHER_API_KEY,
        "units": "metric"
    }

    response = requests.get(
        url,
        params=params,
        timeout=15,
    )

    data = response.json()

    if response.status_code != 200 or "list" not in data:
        return data

    forecast = []

    # Return first 5 forecast entries
    for item in data["list"][:5]:

        forecast.append(
            {
                "datetime": item["dt_txt"],
                "temperature": item["main"]["temp"],
                "weather": item["weather"][0]["description"]
            }
        )

    return {
        "city": city,
        "forecast": forecast
    }




# ── MCP Server Entrypoint (stdio transport) ───────────────────────────────────
if __name__ == "__main__":
    mcp.run()