# API Test Strategy

`API.md` describes the routes. This file describes which tests exercise them and which command to run.

## Isolation rules

API unit tests must not require Uvicorn, PostgreSQL, LM Studio, or a live external API.

They use FastAPI's test client, mock sessions, and the scripted chat model from the graph tests. A test that calls `http://127.0.0.1:8000` is a live server test and is not part of this command.

## Unit modules

Run these from the repository root:

```powershell
uv run pytest src/langgraph_project/tests/test_api_health.py src/langgraph_project/tests/test_api_agent.py src/langgraph_project/tests/test_api_workspaces.py src/langgraph_project/tests/test_api_streaming.py -v
```

| Module | What it currently asserts |
|---|---|
| `src/langgraph_project/tests/test_api_health.py` | The health route returns `healthy` when `SELECT 1` succeeds and `degraded` when the session raises. The OpenAPI schema includes `/api/health`. |
| `src/langgraph_project/tests/test_api_agent.py` | OpenAPI includes `/api/agent/query`. A scripted one-tool graph returns the final answer and the execution service is called once. A raising graph becomes HTTP 500 and the detail contains `Agent graph execution failed`. |
| `src/langgraph_project/tests/test_api_workspaces.py` | OpenAPI includes the workspace, source, endpoint, and rule paths. Listing workspaces, endpoints, rules, and sources reads the mock session. Creating a source writes the source and auth objects. Creating a rule appends `metadata_json["rules"]`. Creating an endpoint under a source flushes the endpoint. Deleting a source deletes that source. |
| `src/langgraph_project/tests/test_api_streaming.py` | OpenAPI includes `/api/agent/stream`. The generator emits `start` and `context_loaded` before node events, then `guard_checked`, `completed`, and `[DONE]`. A `node_started` custom event is yielded before the scripted model returns its message. The route response media type is `text/event-stream` and the body starts with the colon padding comment. |

## Behaviors these modules do not cover

The implementation includes the following. The unit command above does not yet assert them:

- No authentication on any route, and audit or run lists returning rows from every workspace.
- `get_safety_rules` always including `pressure_psi` and merging active metrics from all workspaces.
- `secret_value` written to `os.environ` and `.env`, including a swallowed file error.
- `ParameterInput.location="body"` failing the database check.
- `POST /workspaces/{id}/endpoints` attaching to the first source or creating `https://api.example.com`.
- An unknown HTTP method stored as `GET` on create and ignored on update.
- `_redact` on stream tool args, and the absence of redaction on `/agent/query`.
- `save_agent_run_and_audit` returning a new UUID after a failed insert, and the 100 ms fallback used only to compute `started_at`.
- SSE `error` after the body has started, versus HTTP 500 before the stream opens.
- `recursion_limit` 25 and the lack of a checkpointer.
- Health never returning `unhealthy`.

Add those cases with the test client and fakes before describing them as covered. Do not point a unit test at a real `.env` when asserting secret writes.
