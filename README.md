# LangGraph Project

Reusable agent infrastructure: register HTTP APIs on a workspace, expose them as tools, and run a LangGraph loop with safety checks, conversation memory, and a live execution view.

## What is implemented

- Workspace registry for API sources, endpoints, credentials, and declarative safety rules
- Dynamic tools built from registered endpoints, with parameter normalization
- LangGraph loop: agent reasoning, tool execution, and a data-guard stage
- Conversation memory (sliding window plus a rolling summary) and a per-workspace system prompt
- FastAPI backend with SSE streaming of graph and guard events
- Postgres models for runs, steps, and an audit trail
- React dashboard: registry, prompt console, and a live execution graph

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
└── docs/connectors/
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
