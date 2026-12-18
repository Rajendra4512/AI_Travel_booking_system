# Graph Report - AI-Travel-Planning-App-using-LangGraph-and-MCP  (2026-12-18)

## Corpus Check
- 8 files · ~4,616 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 1 file(s) not represented in the graph (top: (none) 1)

## Summary
- 83 nodes · 120 edges · 8 communities (6 shown, 2 thin omitted)
- Extraction: 100% EXTRACTED · 0% INFERRED · 0% AMBIGUOUS
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `f26c2024`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- README.md
- custom_weather_mcp_server.py
- Universal AI Coding Agent Rules
- asyncio
- Setup AviationStack MCP Server (Local MCP Server)
- mcp_client.py
- weather_agent

## God Nodes (most connected - your core abstractions)
1. `Universal AI Coding Agent Rules` - 15 edges
2. `Setup AviationStack MCP Server (Local MCP Server)` - 7 edges
3. `TravelState` - 6 edges
4. `weather_agent()` - 6 edges
5. `flight_agent()` - 4 edges
6. `hotel_agent()` - 4 edges
7. `initialize_mcp()` - 4 edges
8. `tavily_mcp_search()` - 4 edges
9. `weather_mcp_search()` - 4 edges
10. `forecast_mcp_search()` - 4 edges

## Surprising Connections (you probably didn't know these)
- `hotel_agent()` --calls--> `tavily_mcp_search()`  [EXTRACTED]
  main.py → mcp_client.py
- `flight_agent()` --calls--> `aviation_mcp_call()`  [EXTRACTED]
  main.py → mcp_client.py
- `weather_agent()` --calls--> `extract_destination()`  [EXTRACTED]
  main.py → mcp_client.py
- `weather_agent()` --calls--> `forecast_mcp_search()`  [EXTRACTED]
  main.py → mcp_client.py
- `weather_agent()` --calls--> `weather_mcp_search()`  [EXTRACTED]
  main.py → mcp_client.py

## Import Cycles
- None detected.

## Communities (8 total, 2 thin omitted)

### Community 0 - "README.md"
Cohesion: 0.11
Nodes (17): APIs, Build a Multi-Agent Travel Planning System using LangGraph + MCP, Example Prompt, Features, Part 1 of This Project, Requirements, Run the Application, Setup Weather MCP Server (+9 more)

### Community 2 - "Universal AI Coding Agent Rules"
Cohesion: 0.12
Nodes (15): 10\. Git and Restoration Safety, 11\. Checkpoints, Logs, and Resume, 12\. Stop, Escalate, and Report, 13\. Standard Execution Sequence, 14\. Project-Specific Extension, 1\. Operating Principles, 2\. Adaptive Complexity and Scope, 3\. Token and Context Efficiency (+7 more)

### Community 3 - "asyncio"
Cohesion: 0.33
Nodes (5): flight_agent(), hotel_agent(), itinerary_agent(), TravelState, aviation_mcp_call()

### Community 5 - "Setup AviationStack MCP Server (Local MCP Server)"
Cohesion: 0.29
Nodes (7): Activate Environment, Create .env File, Install Dependencies, Install UV, Setup AviationStack MCP Server (Local MCP Server), Start MCP Server, Stop Server

### Community 6 - "mcp_client.py"
Cohesion: 0.53
Nodes (4): get_airlines(), get_airports(), initialize_mcp(), tavily_mcp_search()

### Community 7 - "weather_agent"
Cohesion: 0.50
Nodes (5): weather_agent(), extract_destination(), forecast_mcp_search(), initialize_weather_tools(), weather_mcp_search()

## Knowledge Gaps
- **2 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Setup AviationStack MCP Server (Local MCP Server)` connect `Setup AviationStack MCP Server (Local MCP Server)` to `README.md`?**
  _High betweenness centrality (0.037) - this node is a cross-community bridge._
- **Should `README.md` be split into smaller, more focused modules?**
  _Cohesion score 0.1111111111111111 - nodes in this community are weakly interconnected._
- **Should `Universal AI Coding Agent Rules` be split into smaller, more focused modules?**
  _Cohesion score 0.125 - nodes in this community are weakly interconnected._