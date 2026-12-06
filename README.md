# LangGraph Project

Reusable agent infrastructure: register HTTP APIs on a workspace, expose them as tools, and run a LangGraph loop with safety checks, conversation memory, and a live execution view.

## What is implemented

- Workspace registry for API sources, endpoints, credentials, and dynamic JSON-path safety rules
- OpenAPI 3.x, Swagger 2.0, and Postman Collection v2.1 import (file upload or remote URL) with `$ref` and `allOf`/`oneOf`/`anyOf` resolution
- Live JSON path discovery (`discover-paths`), conditional `When` filters, unit conversion, and dry-run rule testing
- Scheduled background threshold monitoring (`RuleMonitorService`) with live advisory/critical alerts
- Dynamic tools built from registered endpoints, with parameter normalization
- LangGraph loop: agent reasoning, tool execution, and a unified `DataGuardPipeline` stage
- Conversation memory (sliding window plus a rolling summary) and a per-workspace system prompt
- FastAPI backend with SSE streaming of graph and guard events
- Postgres models for runs, steps, and an audit trail
- React dashboard: registry, prompt console, live execution trace stepper, and monitor controls

## Layout

```text
langgraph-project/
├── frontend/                 # Vite + React dashboard
├── src/langgraph_project/
│   ├── api/                  # FastAPI routes
│   ├── application/          # Tool building, execution, conversation memory
│   ├── connectors/           # HTTP client and API configuration
│   ├── database/             # SQLAlchemy models and repositories
│   ├── graph/                # LangGraph state, nodes, and routing
│   └── processing/           # Field mapping, units, and the rule engine
├── migrations/
└── docs/                     # Layer-by-layer architecture and API documentation
```

## Requirements

- Python 3.12
- uv
- Node.js 20+ for the dashboard
- PostgreSQL

## Run

```bash
uv sync
uv run alembic upgrade head
uv run uvicorn langgraph_project.api.app:app --reload
```

Dashboard, from `frontend/`:

```bash
npm install
npm run dev
```

The dev server proxies `/api` to `http://127.0.0.1:8000`.

## Tests

```bash
uv run pytest
```

## Scope

Connectors, the graph, and the rule engine stay free of product-specific business rules. Domain behavior belongs in workspace data: endpoints, prompts, and safety rules.
