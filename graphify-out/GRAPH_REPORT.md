# Graph Report - AI-Travel-Planning-App-using-LangGraph-and-MCP  (2026-12-22)

## Corpus Check
- 21 files · ~80,516 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 7 file(s) not represented in the graph (top: (none) 4, .example 1, .agentcore 1)

## Summary
- 286 nodes · 495 edges · 11 communities (10 shown, 1 thin omitted)
- Extraction: 100% EXTRACTED · 0% INFERRED · 0% AMBIGUOUS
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
- agentcore_entrypoint.py
- agent_runner.py
- db
- AWS Deployment Guide — AI Travel Planning App (LangGraph + MCP)
- travel-app
- aws_manage.ps1
- custom_weather_mcp_server.py

## God Nodes (most connected - your core abstractions)
1. `_connect()` - 23 edges
2. `test_rbac_end_to_end()` - 18 edges
3. `Universal AI Coding Agent Rules` - 15 edges
4. `require_permission()` - 13 edges
5. `_record_audit()` - 10 edges
6. `hash_password()` - 9 edges
7. `create_user()` - 9 edges
8. `set_user_active()` - 9 edges
9. `travel-app` - 9 edges
10. `_stream_agentcore()` - 8 edges

## Surprising Connections (you probably didn't know these)
- `test_password_hashing()` --calls--> `hash_password()`  [EXTRACTED]
  test_rbac.py → auth_rbac.py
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

## Communities (11 total, 1 thin omitted)

### Community 0 - "README.md"
Cohesion: 0.08
Nodes (24): Activate Environment, APIs, Build a Multi-Agent Travel Planning System using LangGraph + MCP, Create .env File, Example Prompt, Features, Install Dependencies, Install UV (+16 more)

### Community 1 - "main.py"
Cohesion: 0.06
Nodes (20): _extract_mcp_payload(), flight_agent(), _format_hotel_results(), _format_weather_results(), hotel_agent(), itinerary_agent(), sightseeing_agent(), TravelState (+12 more)

### Community 2 - "Universal AI Coding Agent Rules"
Cohesion: 0.12
Nodes (15): 10\. Git and Restoration Safety, 11\. Checkpoints, Logs, and Resume, 12\. Stop, Escalate, and Report, 13\. Standard Execution Sequence, 14\. Project-Specific Extension, 1\. Operating Principles, 2\. Adaptive Complexity and Scope, 3\. Token and Context Efficiency (+7 more)

### Community 3 - "auth_rbac.py"
Cohesion: 0.08
Nodes (25): authenticate(), change_password(), _connect(), create_session(), create_user(), _get_database_url(), get_user_by_session(), has_permission() (+17 more)

### Community 4 - "agentcore_entrypoint.py"
Cohesion: 0.10
Nodes (5): handle_travel_request(), invoke(), verify_password(), test_agentcore_entrypoint_handler(), test_password_hashing()

### Community 5 - "agent_runner.py"
Cohesion: 0.11
Nodes (10): get_execution_mode(), get_runtime_label(), _normalize_session_id(), _parse_agentcore_bytes(), _stream_agentcore(), _stream_local(), stream_travel_plan(), test_agentcore_invocation_paths() (+2 more)

### Community 6 - "db"
Cohesion: 0.11
Nodes (18): container_name, environment, healthcheck, image, restart, volumes, POSTGRES_DB, POSTGRES_PASSWORD (+10 more)

### Community 7 - "AWS Deployment Guide — AI Travel Planning App (LangGraph + MCP)"
Cohesion: 0.12
Nodes (15): 1. Build & Push Image to Amazon ECR, 2. Provision Amazon RDS (PostgreSQL 15), 3. Store API Keys & Database URL in AWS Secrets Manager, 4.1 Create CloudWatch Log Group & ECS Cluster, 4.2 Ensure Task Execution Role can read Secrets Manager, 4.3 Register Task Definition (`task-def.json`), 4.4 Create ECS Service behind an Application Load Balancer (ALB), 4. Deploy to AWS ECS (Fargate) (+7 more)

### Community 8 - "travel-app"
Cohesion: 0.13
Nodes (15): context, dockerfile, condition, db, DATABASE_URL, EXECUTION_MODE, travel-app, build (+7 more)

### Community 9 - "aws_manage.ps1"
Cohesion: 0.58
Nodes (9): Assert-AwsAuthenticated(), Assert-NotAwsBank(), Get-TravelInstance(), Invoke-Deploy(), Invoke-Start(), Invoke-Stop(), Invoke-Teardown(), Show-Status() (+1 more)

## Knowledge Gaps
- **1 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `test_rbac_end_to_end()` connect `auth_rbac.py` to `agentcore_entrypoint.py`?**
  _High betweenness centrality (0.020) - this node is a cross-community bridge._
- **Should `README.md` be split into smaller, more focused modules?**
  _Cohesion score 0.08 - nodes in this community are weakly interconnected._
- **Why does `stream_travel_plan()` connect `agent_runner.py` to `auth_rbac.py`?**
  _High betweenness centrality (0.015) - this node is a cross-community bridge._
- **Should `main.py` be split into smaller, more focused modules?**
  _Cohesion score 0.05764145954521417 - nodes in this community are weakly interconnected._
- **Should `Universal AI Coding Agent Rules` be split into smaller, more focused modules?**
  _Cohesion score 0.125 - nodes in this community are weakly interconnected._
- **Should `auth_rbac.py` be split into smaller, more focused modules?**
  _Cohesion score 0.08087431693989071 - nodes in this community are weakly interconnected._
- **Should `agentcore_entrypoint.py` be split into smaller, more focused modules?**
  _Cohesion score 0.1038961038961039 - nodes in this community are weakly interconnected._