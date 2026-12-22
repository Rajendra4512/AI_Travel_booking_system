
"""
LangGraph Multi-Agent Travel Booking System powered by Agentic RAG & Long-Term Memory.

Pipeline execution order (5 domain agents):
    START -> flight_agent -> hotel_agent -> weather_agent -> sightseeing_agent -> itinerary_agent -> END

Agentic RAG (`rag_engine.py` + `knowledge_base/*.md`) operates as a shared retrieval
layer (BM25 + self-grading relevance gate + autonomous Tavily web fallback) invoked
internally by `itinerary_agent` to ground visa, transit pass, budget, packing, and
safety guidance with source citations — without adding a separate RAG agent node.
"""

# ── Standard Library & Third-Party Imports ────────────────────────────────────
import os
import re
import json
from typing import TypedDict, Annotated, Any
import operator
import asyncio
import psycopg
from psycopg.rows import dict_row
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from langchain_core.messages import (
    AnyMessage,
    HumanMessage,
    AIMessage,
    SystemMessage,
)

from langchain_groq import ChatGroq

# from tools.tavily_tool import tavily_search

#from mcp_client import tavily_mcp_search

from mcp_client import (
    tavily_mcp_search,
    get_airports,
    get_airlines,
    aviation_mcp_call,extract_destination,forecast_mcp_search,weather_mcp_search
)
from rag_engine import retrieve_grounded_context


#from tools.flight_tool import search_flights


# ── Environment Configuration & LLM Initialization ────────────────────────────
from dotenv import load_dotenv
#load_dotenv()
load_dotenv(override=True)
DATABASE_URL = os.getenv("DATABASE_URL")

GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

# Shared Groq chat model used by the flight, sightseeing, and itinerary agents
llm = ChatGroq(
    model=GROQ_MODEL
)

# ── Shared LangGraph State Schema ─────────────────────────────────────────────
class TravelState(TypedDict):
    """State dictionary passed sequentially between all 5 domain agents in the graph."""
    messages: Annotated[list[AnyMessage], operator.add]
    user_query: str
    flight_results: str
    hotel_results: str
    itinerary: str
    llm_calls: int
    weather_results: str
    sightseeing_results: str

# Flight Agent
# def flight_agent(state: TravelState):
#     query = state["user_query"]
#     flight_data = search_flights(query)
#     return {
#         "flight_results": flight_data,
#         "messages": [
#             AIMessage(content=f"Flight results fetched")
#         ],
#         "llm_calls": state.get("llm_calls", 0) + 1
#     }


# Flight Tool Router Prompt
FLIGHT_AGENT_PROMPT = """
You are a travel flight expert.

User Query:
{query}

Airport Information:
{airport_data}

Airline Information:
{airline_data}

Generate:

1. Likely departure airport
2. Likely arrival airport
3. Airlines serving this route
4. Typical flight duration
5. Estimated airfare range
6. Peak season pricing warning
7. Booking advice

Return concise travel guidance.
"""



# ── 1. Flight Agent ───────────────────────────────────────────────────────────
def flight_agent(state: TravelState):
    """Fetch airport/airline context via AviationStack MCP and synthesize flight advice with Groq."""
    print("\nINSIDE FLIGHT AGENT\n")

    query = state["user_query"]

    try:

        airports = asyncio.run(
            aviation_mcp_call(
                "list_airports"
            )
        )

        airlines = asyncio.run(
            aviation_mcp_call(
                "list_airlines"
            )
        )

        prompt = FLIGHT_AGENT_PROMPT.format(
            query=query,
            airport_data=str(airports)[:3000],
            airline_data=str(airlines)[:3000]
        )

        response = llm.invoke([
            SystemMessage(
                content="You are an expert travel flight planner."
            ),
            HumanMessage(content=prompt)
        ])

        flight_data = response.content

    except Exception as e:

        flight_data = f"Flight information unavailable: {str(e)}"

    return {
        "flight_results": flight_data,
        "messages": [
            AIMessage(
                content="Flight recommendations generated"
            )
        ],
        "llm_calls": state.get("llm_calls", 0) + 1
    }




# ── MCP Response Unwrapping & Markdown Formatters ─────────────────────────────
def _extract_mcp_payload(raw: Any) -> Any:
    """Unwrap LangChain MCP content blocks ([{'type': 'text', 'text': '...'}]) and parse JSON when possible."""
    text: str | None = None
    if isinstance(raw, list):
        parts = []
        for item in raw:
            if isinstance(item, dict) and "text" in item:
                parts.append(str(item["text"]))
            elif isinstance(item, str):
                parts.append(item)
        if parts:
            text = "\n".join(parts).strip()
    elif isinstance(raw, dict) and "text" in raw:
        text = str(raw["text"]).strip()
    elif isinstance(raw, str):
        text = raw.strip()
    else:
        return raw

    if text is None:
        return raw

    try:
        return json.loads(text)
    except (ValueError, TypeError):
        return text


def _format_hotel_results(raw: Any) -> str:
    """Convert raw Tavily MCP search results into clean numbered Markdown with sanitized snippets."""
    payload = _extract_mcp_payload(raw)
    if isinstance(payload, dict) and isinstance(payload.get("results"), list):
        lines = ["### 🏨 Recommended Hotels & Guides\n"]
        if payload.get("answer"):
            lines.append(f"{payload['answer']}\n")
        for idx, item in enumerate(payload["results"][:6], start=1):
            title = (item.get("title") or f"Option {idx}").strip()
            url = item.get("url") or ""
            raw_snippet = item.get("content") or ""
            # Strip scraped Markdown headings (#, ##, ...) and collapse whitespace
            snippet = re.sub(r"(?:^|\s)#+\s*", " ", raw_snippet)
            snippet = re.sub(r"\s+", " ", snippet).strip()
            if len(snippet) > 260:
                snippet = snippet[:257].rstrip() + "..."
            heading = f"{idx}. **[{title}]({url})**" if url else f"{idx}. **{title}**"
            lines.append(f"{heading}  \n   {snippet}\n" if snippet else f"{heading}\n")
        return "\n".join(lines).strip()
    if isinstance(payload, str):
        return payload
    return json.dumps(payload, indent=2)


def _format_weather_results(city: str, raw_weather: Any, raw_forecast: Any) -> str:
    """Format current weather and forecast MCP payloads into readable Markdown bullets and a table."""
    w = _extract_mcp_payload(raw_weather)
    f = _extract_mcp_payload(raw_forecast)
    sections: list[str] = []

    if isinstance(w, dict) and "temperature_c" in w:
        place = w.get("city") or city
        cond = str(w.get("condition", "N/A")).capitalize()
        sections.append(
            f"### 🌤️ Current Weather — {place}\n"
            f"- **Temperature:** {w.get('temperature_c')}°C (feels like {w.get('feels_like_c')}°C)\n"
            f"- **Condition:** {cond}\n"
            f"- **Humidity:** {w.get('humidity')}%\n"
            f"- **Wind Speed:** {w.get('wind_speed')} m/s"
        )
    elif isinstance(w, dict) and w.get("message"):
        sections.append(f"### 🌤️ Current Weather — {city}\n⚠️ Weather API notice: `{w.get('message')}`")
    else:
        sections.append(f"### 🌤️ Current Weather — {city}\n{w}")

    if isinstance(f, dict) and isinstance(f.get("forecast"), list) and f["forecast"]:
        rows = [
            "### 📅 Upcoming Forecast",
            "| Date & Time | Temp (°C) | Condition |",
            "|---|---|---|",
        ]
        for entry in f["forecast"]:
            dt = entry.get("datetime", "—")
            temp = entry.get("temperature", "—")
            cond = str(entry.get("weather", "—")).capitalize()
            rows.append(f"| {dt} | {temp}°C | {cond} |")
        sections.append("\n".join(rows))
    elif isinstance(f, dict) and f.get("message"):
        sections.append(f"### 📅 Upcoming Forecast\n⚠️ Forecast API notice: `{f.get('message')}`")
    elif f:
        sections.append(f"### 📅 Upcoming Forecast\n{f}")

    return "\n\n".join(sections)


# ── 2. Hotel Agent ────────────────────────────────────────────────────────────
def hotel_agent(state: TravelState):
    """Search hotel recommendations via the remote Tavily MCP server and format them for display."""
    query = f"Best hotels for {state['user_query']}"
    try:
        raw_hotels = asyncio.run(tavily_mcp_search(query))
        hotel_results = _format_hotel_results(raw_hotels)
    except Exception as e:
        hotel_results = f"Hotel information unavailable: {str(e)}"

    return {
        "hotel_results": hotel_results,
        "messages": [
            AIMessage(content="Hotel information fetched")
        ],
        "llm_calls": state.get("llm_calls", 0) + 1
    }


# ── 3. Weather Agent ──────────────────────────────────────────────────────────
def weather_agent(state: TravelState):
    """Extract the destination city and fetch current weather + 5-step forecast via local Weather MCP."""
    city = extract_destination(state["user_query"])
    try:
        weather_data = asyncio.run(weather_mcp_search(city))
    except Exception as e:
        weather_data = f"Current weather unavailable: {str(e)}"
    try:
        forecast_data = asyncio.run(forecast_mcp_search(city))
    except Exception as e:
        forecast_data = f"Forecast unavailable: {str(e)}"

    return {
        "weather_results": _format_weather_results(city, weather_data, forecast_data),
        "messages": [
            AIMessage(
                content="Weather information fetched"
            )
        ]
    }





# ── 4. Sightseeing Agent ──────────────────────────────────────────────────────
SIGHTSEEING_AGENT_PROMPT = """
You are an expert local travel and sightseeing guide.

User Query:
{query}

Destination:
{destination}

Web Search Context (attractions, ticket prices, timings):
{search_context}

Suggest the top 6–8 must-visit sightseeing places in {destination}.
For each place, provide clean Markdown with:
1. **Place Name & Area**
2. **Importance / Highlights** — historical, cultural, or scenic significance
3. **Ticket / Entry Cost** — entry fee (mention Free if free, plus approximate local currency and INR/USD equivalent)
4. **Opening Hours & Best Time to Visit** — typical timings, best time of day, and ideal season
5. **Recommended Duration & Visitor Tip** — how long to spend and booking/crowd advice

Also include a quick summary table at the top (Place | Entry Cost | Best Time | Duration) so the traveler can scan it easily.
"""


def sightseeing_agent(state: TravelState):
    """Search top attractions via Tavily MCP and generate a structured sightseeing guide with costs and timings."""
    query = state["user_query"]
    destination = extract_destination(query)

    try:
        raw_search = asyncio.run(
            tavily_mcp_search(
                f"Top sightseeing places to visit in {destination} ticket prices entry fees opening hours best time to visit"
            )
        )
        search_context = _format_hotel_results(raw_search)[:3500]
    except Exception as e:
        search_context = f"Live web search unavailable: {str(e)}"

    try:
        prompt = SIGHTSEEING_AGENT_PROMPT.format(
            query=query,
            destination=destination,
            search_context=search_context,
        )
        response = llm.invoke([
            SystemMessage(
                content="You are an expert travel sightseeing guide who provides accurate attractions, cultural importance, ticket costs, and visiting times."
            ),
            HumanMessage(content=prompt),
        ])
        sightseeing_data = response.content
    except Exception as e:
        sightseeing_data = f"Sightseeing recommendations unavailable: {str(e)}"

    return {
        "sightseeing_results": sightseeing_data,
        "messages": [
            AIMessage(content="Sightseeing recommendations generated")
        ],
        "llm_calls": state.get("llm_calls", 0) + 1,
    }


# ── 5. Itinerary Agent (Grounded via Embedded Agentic RAG Layer) ──────────────
def itinerary_agent(state: TravelState):
    """
    Combine flight, hotel, weather, and sightseeing outputs with embedded Agentic RAG
    retrieval (BM25 knowledge base + self-grading web fallback) to synthesize a grounded
    day-by-day travel itinerary within Groq's 8,000 TPM ceiling.
    """
    query = state["user_query"]
    destination = extract_destination(query)

    def _web_fallback(search_query: str) -> str:
        raw = asyncio.run(tavily_mcp_search(search_query))
        return _format_hotel_results(raw)

    # Embedded Agentic RAG retrieval layer (not a separate agent node)
    try:
        rag_ctx = retrieve_grounded_context(
            user_query=query,
            destination=destination,
            web_search_fn=_web_fallback,
        )
        rag_block = (
            f"Mode: {rag_ctx.mode} (top_score={rag_ctx.top_score})\n"
            f"{rag_ctx.kb_context[:1400]}\n"
            f"{rag_ctx.web_context[:800] if rag_ctx.used_web_fallback else ''}"
        ).strip()
        rag_footer = (
            f"\n\n---\n*📚 Grounded via Agentic RAG (`{rag_ctx.mode}` · "
            f"KB Chunks: `{rag_ctx.chunks_used}` · Top Score: `{rag_ctx.top_score}`)*\n"
            + ("**Sources:** " + ", ".join(f"`{c}`" for c in rag_ctx.citations) if rag_ctx.citations else "")
        )
    except Exception:
        rag_block = "Knowledge base advisory unavailable."
        rag_footer = ""

    # Bound each upstream section so the combined prompt stays well under Groq's 8,000 TPM ceiling
    prompt = f"""
    Create a concise, practical day-by-day travel itinerary that incorporates
    verified visa/entry rules, transit passes, budget optimization, and safety tips.

    User Query:
    {query}

    Grounded Travel Knowledge (Agentic RAG — cite sources where used):
    {rag_block[:1800]}

    Flight Results:
    {str(state['flight_results'])[:1300]}

    Hotel Results:
    {str(state['hotel_results'])[:1300]}

    Weather Information:
    {str(state['weather_results'])[:700]}

    Sightseeing Places & Ticket Details:
    {str(state.get('sightseeing_results', ''))[:1900]}
    """

    try:
        response = llm.invoke([
            SystemMessage(
                content="You are an expert travel planner. Return a clear, structured day-by-day itinerary incorporating visa, transit, budget, and safety tips grounded in the provided knowledge."
            ),
            HumanMessage(content=prompt)
        ])
        itinerary_text = response.content + rag_footer
        out_msg = AIMessage(content=itinerary_text)
    except Exception as e:
        itinerary_text = (
            f"Itinerary synthesis temporarily limited by LLM provider: {str(e)}\n\n"
            "All upstream agent outputs (flights, hotels, weather, and sightseeing) "
            "are available above."
        ) + rag_footer
        out_msg = AIMessage(content=itinerary_text)

    return {
        "itinerary": itinerary_text,
        "messages": [out_msg],
        "llm_calls": state.get("llm_calls", 0) + 1
    }







# ── LangGraph Workflow Definition & PostgreSQL Checkpointer ───────────────────
graph = StateGraph(TravelState)

graph.add_node("flight_agent", flight_agent)
graph.add_node("hotel_agent", hotel_agent)
graph.add_node("weather_agent", weather_agent)
graph.add_node("sightseeing_agent", sightseeing_agent)
graph.add_node("itinerary_agent", itinerary_agent)


graph.add_edge(START, "flight_agent")
graph.add_edge("flight_agent", "hotel_agent")
graph.add_edge("hotel_agent", "weather_agent")
graph.add_edge("weather_agent", "sightseeing_agent")
graph.add_edge("sightseeing_agent", "itinerary_agent")
graph.add_edge("itinerary_agent", END)


# Use PostgreSQL persistence when DATABASE_URL is configured (local Docker / RDS);
# fall back to in-memory checkpointing for stateless serverless runtimes (e.g., Bedrock AgentCore).
if DATABASE_URL:
    _conn = psycopg.connect(
        DATABASE_URL,
        autocommit=True,
        prepare_threshold=0,
        row_factory=dict_row,
    )
    checkpointer = PostgresSaver(_conn)
    checkpointer.setup()
else:
    _conn = None
    checkpointer = MemorySaver()

app = graph.compile(checkpointer=checkpointer)


# ── CLI Entrypoint (Interactive Local Execution) ──────────────────────────────
if __name__ == "__main__":
    # config = {
    #     "configurable": {
    #         "thread_id": "rajendra_user"
    #     }
    # }

    # every run starts fresh.
    import uuid
    config = {
        "configurable": {
            "thread_id": str(uuid.uuid4())
        }
    }


    user_input = input("Enter travel request: ")

    result = app.invoke(
        {
            "messages": [
                HumanMessage(content=user_input)
            ],
            "user_query": user_input,
            "flight_results": "",
            "hotel_results": "",
            "weather_results": "",
            "sightseeing_results": "",
            "itinerary": "",
            "llm_calls": 0
        },
        config=config
    )

    print("\nFINAL RESPONSE:\n")

    for msg in result["messages"]:
        print(msg.content)
