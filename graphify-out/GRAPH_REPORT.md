# Graph Report - AI-Travel-Planning-App-using-LangGraph-and-MCP  (2026-12-22)

## Corpus Check
- 36 files · ~307,854 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 7 file(s) not represented in the graph (top: (none) 4, .example 1, .agentcore 1)

## Summary
- 355 nodes · 597 edges · 14 communities (13 shown, 1 thin omitted)
- Extraction: 99% EXTRACTED · 1% INFERRED · 0% AMBIGUOUS · INFERRED: 4 edges (avg confidence: 0.85)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `f26c2024`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- README.md
- main.py
- Universal AI Coding Agent Rules
- auth_rbac.py
- _load_archify_html
- agent_runner.py
- db
- AWS Deployment Guide — AI Travel Planning App (LangGraph + MCP)
- rag_engine.py
- aws_manage.ps1
- tesing_weather_mcp_server.py
- Visa & Entry Requirements Guide
- Budget, Currency & Booking Optimization Guide
- Packing, Connectivity & Traveler Safety Playbook

## God Nodes (most connected - your core abstractions)
1. `_connect()` - 23 edges
2. `test_rbac_end_to_end()` - 18 edges
3. `Universal AI Coding Agent Rules` - 15 edges
4. `require_permission()` - 13 edges
5. `_record_audit()` - 10 edges
6. `_stream_agentcore()` - 9 edges
7. `hash_password()` - 9 edges
8. `create_user()` - 9 edges
9. `set_user_active()` - 9 edges
10. `travel-app` - 9 edges

## Surprising Connections (you probably didn't know these)
- `itinerary_agent()` --calls--> `retrieve_grounded_context()`  [EXTRACTED]
  main.py → rag_engine.py
- `test_mode_detection()` --calls--> `get_execution_mode()`  [EXTRACTED]
  test_dual_mode.py → agent_runner.py
- `test_mode_detection()` --calls--> `get_runtime_label()`  [EXTRACTED]
  test_dual_mode.py → agent_runner.py
- `test_session_id_normalization()` --calls--> `_normalize_session_id()`  [EXTRACTED]
  test_dual_mode.py → agent_runner.py
- `test_agentcore_invocation_paths()` --calls--> `stream_travel_plan()`  [EXTRACTED]
  test_dual_mode.py → agent_runner.py

## Import Cycles
- None detected.

## Communities (14 total, 1 thin omitted)

### Community 0 - "README.md"
Cohesion: 0.08
Nodes (24): Activate Environment, APIs, Build a Multi-Agent Travel Planning System using LangGraph + MCP, Create .env File, Example Prompt, Features, Install Dependencies, Install UV (+16 more)

### Community 1 - "main.py"
Cohesion: 0.07
Nodes (19): _extract_mcp_payload(), flight_agent(), _format_hotel_results(), _format_weather_results(), hotel_agent(), itinerary_agent(), _web_fallback(), sightseeing_agent() (+11 more)

### Community 2 - "Universal AI Coding Agent Rules"
Cohesion: 0.12
Nodes (15): 10\. Git and Restoration Safety, 11\. Checkpoints, Logs, and Resume, 12\. Stop, Escalate, and Report, 13\. Standard Execution Sequence, 14\. Project-Specific Extension, 1\. Operating Principles, 2\. Adaptive Complexity and Scope, 3\. Token and Context Efficiency (+7 more)

### Community 3 - "auth_rbac.py"
Cohesion: 0.07
Nodes (27): authenticate(), change_password(), _connect(), create_session(), create_user(), _get_database_url(), get_user_by_session(), has_permission() (+19 more)

### Community 5 - "agent_runner.py"
Cohesion: 0.07
Nodes (13): get_execution_mode(), get_runtime_label(), _normalize_session_id(), _parse_agentcore_bytes(), _stream_agentcore(), _stream_local(), stream_travel_plan(), handle_travel_request() (+5 more)

### Community 6 - "db"
Cohesion: 0.06
Nodes (33): context, dockerfile, condition, container_name, environment, healthcheck, image, restart (+25 more)

### Community 7 - "AWS Deployment Guide — AI Travel Planning App (LangGraph + MCP)"
Cohesion: 0.12
Nodes (15): 1. Build & Push Image to Amazon ECR, 2. Provision Amazon RDS (PostgreSQL 15), 3. Store API Keys & Database URL in AWS Secrets Manager, 4.1 Create CloudWatch Log Group & ECS Cluster, 4.2 Ensure Task Execution Role can read Secrets Manager, 4.3 Register Task Definition (`task-def.json`), 4.4 Create ECS Service behind an Application Load Balancer (ALB), 4. Deploy to AWS ECS (Fargate) (+7 more)

### Community 8 - "rag_engine.py"
Cohesion: 0.06
Nodes (15): AgenticRAGResult, BM25KnowledgeBase, _chunk_markdown_file(), DocumentChunk, get_knowledge_base(), RAGContext, RetrievalHit, retrieve_grounded_context() (+7 more)

### Community 9 - "aws_manage.ps1"
Cohesion: 0.58
Nodes (9): Assert-AwsAuthenticated(), Assert-NotAwsBank(), Get-TravelInstance(), Invoke-Deploy(), Invoke-Start(), Invoke-Stop(), Invoke-Teardown(), Show-Status() (+1 more)

### Community 10 - "tesing_weather_mcp_server.py"
Cohesion: 0.12
Nodes (4): get_current_weather(), get_forecast(), main(), main()

### Community 11 - "Visa & Entry Requirements Guide"
Cohesion: 0.29
Nodes (6): France & Italy (Schengen Area — Paris, Rome), Indonesia (Bali, Jakarta), Japan (Tokyo, Kyoto, Osaka), Thailand (Bangkok, Phuket, Krabi), United Arab Emirates (Dubai, Abu Dhabi), Visa & Entry Requirements Guide

### Community 12 - "Budget, Currency & Booking Optimization Guide"
Cohesion: 0.33
Nodes (5): Budget, Currency & Booking Optimization Guide, Dubai Budget & Transit Tips, Europe (Paris & Rome) Budget & Transit Tips, Japan Budget & Transit Tips, Southeast Asia (Bangkok & Bali) Budget & Transit Tips

### Community 13 - "Packing, Connectivity & Traveler Safety Playbook"
Cohesion: 0.40
Nodes (4): Packing, Connectivity & Traveler Safety Playbook, Safety & Etiquette Reminders, Seasonal Packing Guidance, Universal Essentials & Connectivity

## Knowledge Gaps
- **1 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `retrieve_grounded_context()` connect `rag_engine.py` to `main.py`?**
  _High betweenness centrality (0.020) - this node is a cross-community bridge._
- **Should `README.md` be split into smaller, more focused modules?**
  _Cohesion score 0.08 - nodes in this community are weakly interconnected._
- **Should `main.py` be split into smaller, more focused modules?**
  _Cohesion score 0.07346938775510205 - nodes in this community are weakly interconnected._
- **Should `Universal AI Coding Agent Rules` be split into smaller, more focused modules?**
  _Cohesion score 0.125 - nodes in this community are weakly interconnected._
- **Should `auth_rbac.py` be split into smaller, more focused modules?**
  _Cohesion score 0.06832298136645963 - nodes in this community are weakly interconnected._
- **Should `agent_runner.py` be split into smaller, more focused modules?**
  _Cohesion score 0.07149758454106281 - nodes in this community are weakly interconnected._
- **Should `db` be split into smaller, more focused modules?**
  _Cohesion score 0.058823529411764705 - nodes in this community are weakly interconnected._