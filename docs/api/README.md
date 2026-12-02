# API Layer

`API.md` in this folder is the route reference. This file is the short map. `ARCHITECTURE.md` records the design choices, and `TESTING.md` records how the layer is tested.

## Purpose

The API package is the FastAPI entry point. It serves health, agent runs, and workspace registry routes under `/api`. OpenAPI is `/docs`. ReDoc is `/redoc`.

Routes do not check a user or a workspace membership.

## Layout

| Module | Responsibility |
|---|---|
| `app.py` | App factory, CORS, router mount. |
| `schemas.py` | Request and response models. |
| `routes/health.py` | Database ping. |
| `routes/agent.py` | `/agent/query`, `/agent/stream`, run persistence, rule loading. |
| `routes/workspaces.py` | Workspaces, sources, endpoints, rules, audit, runs. |

## Run

From the repository root, with `DATABASE_URL` set:

```powershell
uv run uvicorn langgraph_project.api.app:app --reload
```

CORS allows the Vite origins on ports 5173 and 3000, plus localhost port 3000. Credentials are allowed.

## Agent

`POST /api/agent/query` and `POST /api/agent/stream` take `prompt`, `workspace_id`, and an optional `session_id`.

Both load that workspace's tools, the workspace system prompt or the built-in default, five recent completed turns, and `get_safety_rules()`. The graph is invoked with `recursion_limit` 25 and without a checkpointer. Memory between calls is the conversation service, not LangGraph thread state.

`get_safety_rules()` always includes the hardcoded `pressure_psi` rules and every active metric in the database, not only the requested workspace.

The query returns JSON. The stream returns SSE: a 2048-space comment, then `start`, `context_loaded`, graph events, and `[DONE]`. Stream tool arguments are redacted. The query response is not.

A query exception is HTTP 500 and the detail includes the exception text. A stream exception that happens after the body starts is an `error` event.

## Registry

`GET /api/workspaces` returns active workspaces. Creating a source can store `secret_value` in the process environment and in `.env`. The database stores `secret_ref`, not that value.

`POST /api/workspaces/{id}/endpoints` attaches the endpoint to the first source in the workspace, or creates `workspace-custom-apis` at `https://api.example.com`.

`GET /api/audit-events` and `GET /api/agent-runs` return the latest 50 and 30 rows across all workspaces.
