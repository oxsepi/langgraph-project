# API Layer

## 1. Overview

The `api` package is the FastAPI process. Every route is mounted under `/api`. Interactive docs stay at `/docs` and `/redoc`, outside that prefix.

The package composes the other layers. It does not implement HTTP calls, unit conversion, or the graph scheduler. `/agent/query` and `/agent/stream` load workspace tools, build a graph, invoke it, and write an `agent_runs` row. The workspace routes insert and delete registry rows directly.

No route checks a user, a membership, or a session cookie. Any caller who can reach the process can read every workspace and pass any `workspace_id`.

## 2. Package structure

| Module | Responsibility |
|---|---|
| `app.py` | `create_app()`, CORS, and router registration. `app` is the module-level instance. |
| `schemas.py` | Pydantic request and response models. |
| `routes/health.py` | `GET /api/health`. |
| `routes/agent.py` | Agent query, SSE stream, run persistence, and the safety-rule dependency. |
| `routes/workspaces.py` | Workspace, source, endpoint, rule, audit, and run listings. |
| `routes/__init__.py` | Package marker. It does not re-export routers. |

`__init__.py` of the API package has no public names.

## 3. Tools and why they are used

| Tool | Where it appears | Why this layer uses it |
|---|---|---|
| FastAPI | `create_app` and the routers. | HTTP routing, dependency injection, and response models. |
| CORSMiddleware | `create_app`. | The Vite dev servers on ports 5173 and 3000 call this API from another origin. |
| `session_scope` | `get_db_session` and health. | A request gets one session that commits if the dependency exits cleanly and rolls back if it raises. |
| `StreamingResponse` | `POST /agent/stream`. | The graph is iterated on a worker thread and each SSE chunk is flushed to the client. |
| `load_workspace_tools`, `build_agent_graph`, `get_local_chat_model` | Agent routes. | Tool construction, the loop, and the local model stay in their packages. |
| `ConversationMemoryService` | Agent routes. | Prior completed runs are loaded from the database. The compiled graph has no checkpointer. |

## 4. Application and CORS

`create_app()` sets the title `Agentic AI Drilling & Telemetry Platform`, version `0.1.0`, `docs_url="/docs"`, and `redoc_url="/redoc"`.

CORS allows `http://localhost:5173`, `http://127.0.0.1:5173`, `http://localhost:3000`, and `http://127.0.0.1:3000`. Credentials are allowed. Methods and headers are `*`. No other origin is listed.

Routers are included with prefix `/api`:

| Router | Extra prefix | Tag |
|---|---|---|
| health | `/health` | `Health` |
| agent | `/agent` | `Agent` |
| workspaces | none | `Workspaces & Rules` |

## 5. Sessions

`get_db_session` yields the session from `session_scope()`. When the request finishes without an exception, that context commits. Routes that also call `session.commit()` commit early. The context then commits again.

`get_safety_rules` depends on `get_db_session`, and the agent routes depend on both. FastAPI caches a dependency per request, so those two uses share one session.

Health opens its own `session_scope` and runs `SELECT 1`. Any exception makes `database_connected` false. The status is `healthy` or `degraded`. The schema also allows `unhealthy`, and this route never returns it. `details` is always `{"environment": "development"}`. The version string is `0.1.0`.

## 6. Routes

| Method and path | Success | What it does |
|---|---|---|
| `GET /api/health` | 200 `HealthResponse` | Database ping. |
| `POST /api/agent/query` | 200 `AgentQueryResponse` | Runs the graph and returns the answer, steps, plan, and alerts. |
| `POST /api/agent/stream` | 200 `text/event-stream` | Same setup, then SSE. |
| `GET /api/workspaces` | 200 | Active workspaces, ordered by name. |
| `PATCH /api/workspaces/{workspace_id}` | 200 or 404 | Updates name, description, and system prompt. |
| `GET /api/workspaces/{workspace_id}/sources` | 200 | Sources in that workspace, newest first, with active auth metadata. |
| `POST /api/workspaces/{workspace_id}/sources` | 201 or 404 | Creates a source, auth row, optional endpoints, and optional rules. |
| `GET /api/workspaces/{workspace_id}/endpoints` | 200 | Enabled and disabled endpoints of active sources. |
| `POST /api/workspaces/{workspace_id}/endpoints` | 201 or 404 | Adds an endpoint on the first source, or creates a placeholder source. |
| `POST /api/sources/{source_id}/endpoints` | 201 or 404 | Adds an endpoint on that source. |
| `DELETE /api/sources/{source_id}` | 200 or 404 | Deletes the source after deleting children that `RESTRICT` would block. |
| `DELETE /api/endpoints/{endpoint_id}` | 200 or 404 | Deletes one endpoint the same way. |
| `PUT /api/endpoints/{endpoint_id}` | 200 or 404 | Updates the endpoint and its active version. |
| `GET /api/rules` | 200 | Rules from `get_safety_rules`. |
| `POST /api/workspaces/{workspace_id}/rules` | 201 or 404 | Appends one rule on a metric. |
| `GET /api/audit-events` | 200 | Latest 50 audit rows. Optional `severity` filter. |
| `GET /api/agent-runs` | 200 | Latest 30 runs by `started_at`. |

Audit and run lists are not filtered by workspace. Source and endpoint deletes are not scoped to a workspace id in the path.

## 7. Agent query

`AgentQueryRequest` requires `prompt` of at least one character and a `workspace_id`. `session_id` is optional.

`execute_agent_query`:

1. Load tools for that workspace.
2. Use the workspace `system_prompt` when it is non-blank, otherwise `DEFAULT_SYSTEM_PROMPT`. Append `CORE_AGENT_DIRECTIVES`.
3. Load up to five completed turns. If older turns exist, append their text summary to the system prompt.
4. Build a graph with the request model, those tools, that prompt, and `get_safety_rules()`. No checkpointer.
5. Invoke with prior messages plus the new human message, `workspace_id`, and `recursion_limit` 25.
6. Turn messages into `AgentStep`s. The final answer is the content of the last AI message that has no tool calls. If every AI message had tool calls, the last AI text is used. If there is still no text, the response answer is `Agent completed reasoning without final text.`
7. Copy `alerts`, `plan`, and `has_critical_violation` from the graph state.
8. Persist the run. Return the response even if persistence fails.

An exception during steps 1–5 is stored as a failed run with `has_critical=True` and `error_message` set to `str(exc)`. The HTTP result is 500 and `detail` is `Agent graph execution failed: {exc}`. The exception text is not redacted.

`/query` does not run `_redact`. Tool arguments and tool JSON in `steps` are returned as the graph produced them.

## 8. Safety rules used by the agent

`get_safety_rules` always starts with metric key `pressure_psi` and two hardcoded rules: critical above `4000.0` and warning above `3500.0`.

It then loads every active `MetricDefinition` in the database, with no `workspace_id` filter. Parsed rules are appended. If the metric key is `pressure_psi`, they are added after the hardcoded pair. Any exception while reading metrics is ignored, and the hardcoded pair is still returned.

`GET /api/rules` lists that same dictionary. `unit` and `metric_name` stay null on those items. A rule created for one workspace therefore appears in every agent's rule map until the metric is inactive.

## 9. Stream

`POST /api/agent/stream` prepares tools, prompt, memory, and the graph before the response starts. A failure there is a normal HTTP error, not an SSE `error` event.

The body is `text/event-stream` with `Cache-Control: no-cache, no-transform`, `Connection: keep-alive`, and `X-Accel-Buffering: no`. The producer runs in a thread. Each chunk is queued back to the event loop, then `asyncio.sleep(0)` yields. The first chunk is a comment of 2048 spaces so a proxy flushes before the model returns.

`generate_agent_events` reads `graph.stream(..., stream_mode=["updates", "custom"], config={"recursion_limit": 25})`.

| SSE `event` | When |
|---|---|
| `start` | Immediately. Includes the prompt, workspace id, and session id. |
| `context_loaded` | Tool count, tool names, `memory_turns` as `len(recent_messages) // 2`, `has_summary`, and the total rule count. |
| custom graph events | `node_started`, `tool_executing`, and any other dict the graph writer emits. Passed through. |
| `plan_created` | The first time an update contains a longer `plan`. Later updates that are not longer are ignored. |
| `tool_call` | Each coerced tool call on an agent `AIMessage`. Args are redacted. |
| `ai_message` | Non-empty AI content. The last one is stored as the final response. |
| `tool_result` | Each message on the `tools` update, with empty alerts. If that update had no messages but the guard later returns enriched messages, those are emitted here instead, with the guard's alerts. |
| `guard_checked` | Every `process_and_guard` update. `rules_evaluated` is the context rule count, not the number of comparisons. |
| `completed` | After a normal stream, once persistence has been attempted. |
| `error` | An exception inside the stream. `message` is `str(exc)`. |
| `[DONE]` | After `completed` or `error`. |

Redaction replaces a dict value with `***` when the key, after lowercasing and turning `-` into `_`, contains `authorization`, `api_key`, `apikey`, `secret`, `secret_value`, `secret_ref`, `token`, `password`, or `passwd`. Nested dicts and lists are walked. Other values are unchanged. The `start` prompt is not redacted.

A stream exception is persisted with `has_critical=True` and the steps collected so far. The client still receives `error` and `[DONE]`. It does not receive HTTP 500 for an exception that starts after the response has opened.

## 10. Run persistence

`save_agent_run_and_audit` opens its own `session_scope`. It does not use the request session.

| Condition | `agent_runs.status` |
|---|---|
| `error_message` is set | `failed` |
| otherwise, `has_critical` | `blocked_by_guard` |
| otherwise | `completed` |

`started_at` is `completed_at` minus `latency_ms`. If latency is missing or not positive, the code uses 100 milliseconds for that subtraction. The stored `latency_ms` column still receives the original argument.

`session_id` is written on the run. The current Alembic head does not create that column. A database migrated only to head fails this insert. The `except` prints `Failed to persist agent run or audit event:` and returns a new random UUID that was not inserted.

Steps are stored from index 1. `tool_output` is kept when it is a dict. Any other non-empty output is wrapped as `{"raw": output}`. `node_name` defaults to `agent` and `step_type` to `thought` when the caller omits them. The query path always sends `node_name="agent"`. The stream path uses `agent` for model events and `tools` for tool results.

A critical run also inserts an audit row: actor `agent`, category `data_guard`, severity `CRITICAL`, action `block_execution`. Every attempt inserts a second audit row, category `agent_execution`, action `execution_completed` or `execution_failed`. Failure severity is `CRITICAL`. Success severity is `INFO`. Prompts in audit details are cut at 120 characters. The full prompt remains on `agent_runs.prompt`.

The function calls `session.commit()` inside `session_scope`, which commits again on the way out.

## 11. Workspace writes

Missing workspace, source, or endpoint ids raise 404 with a fixed detail string. There is no 403.

`PATCH` writes only the fields that are not `None`. Strings are stripped. A blank system prompt is stored as `NULL`. A blank name is stored as an empty string. An audit row records `update_workspace` and whether a system prompt remains. The slug and status are not editable here.

`POST .../sources` sets the source `status` to `active` and `created_by` to the workspace creator. The name, description, base URL, and version are stripped. A missing version becomes `v1`. The base URL is not checked with `APIConfig`.

Auth accepts only `none`, `api_key`, and `bearer`. For the latter two, a missing `secret_ref` becomes `{NAME}_KEY`, where the source name keeps alphanumerics and turns every other character into `_`, then is uppercased. `secret_ref` is stored only for those two types. The config JSON stores `header_name`, `param_name`, and `placement`. `placement` defaults to `header`. The execution service reads `header_name` for `api_key` and always uses `Authorization` for `bearer`. It does not read `placement` or `param_name`.

If `secret_value` is non-empty, it is stripped, assigned to `os.environ[secret_ref]`, and written into the process's `.env` file. An existing line that starts with `{secret_ref}=` is replaced. Other lines are copied. A write error is ignored. The secret is not put in `api_auth_configs.config`. The response does not echo `secret_value`. It does return `auth_header`, `auth_param`, and `auth_placement`.

Initial endpoints use version number 1 and `is_active=True`. An HTTP method outside `GET`, `POST`, `PUT`, `PATCH`, and `DELETE` is stored as `GET`. A path without a leading slash gains one. A missing description becomes `Endpoint {name}`.

`ParameterInput.location` allows `body`. The database check allows only `query`, `path`, and `header`. A `body` parameter fails at commit. `default_value` on the schema is a string or null, while the column is JSON.

Initial rules append to `metadata_json["rules"]` or create an active numeric metric with `aggregation_method="last"`. The rule id is `{metric_key}_rule_` plus six hex characters.

`POST .../workspaces/{id}/endpoints` uses the first `APISource` in that workspace, with no status or name filter. If none exists it inserts `workspace-custom-apis` with base URL `https://api.example.com`. `operation_key` and `name` are not stripped on this route. Description is stored as given, including `None`, and the endpoint description column is non-null.

`POST /sources/{source_id}/endpoints` strips the operation key, name, and description. It does not check that the caller named a workspace.

`PUT /endpoints/{endpoint_id}` updates only provided fields. An invalid method is ignored and the previous method stays. Replacing `parameters` deletes the active version's parameters and inserts the new list. If there is no active version, path, method, and parameters are not changed. The response then shows method `GET` and path `/`.

Deletes remove measurements, raw payloads, executions, field mappings, and parameters before the version, endpoint, auth row, and source. That order exists because those foreign keys are `ON DELETE RESTRICT`. Auth on a source is deleted even though its own foreign key is `CASCADE`. An audit row uses severity `WARNING` and action `delete_source` or `delete_endpoint`. The response is `{"status": "deleted", ...}`.

`POST .../rules` does not write an audit row. `list_workspace_endpoints` calls `list_all_by_workspace`, which only includes endpoints whose source status is `active`. A non-list return would fall back to `list_available_by_workspace`. The repository returns a list, so that fallback does not run.

## 12. Dynamic Endpoint Rules, Path Discovery, Import, and Monitoring Routes

Additional route groups extend workspace management without hardcoding domain logic:

- **OpenAPI / Swagger / Postman Import (`api/routes/workspaces.py`):**
  - `POST /api/workspaces/{workspace_id}/sources/import/preview` and `POST /api/workspaces/{workspace_id}/sources/import` accept a multipart file upload (`.json`, `.yaml`, `.yml`) for OpenAPI 3.x, Swagger 2.0, or Postman Collection v2.1 specs.
  - `POST /api/workspaces/{workspace_id}/sources/import/preview-url` and `POST /api/workspaces/{workspace_id}/sources/import-url` fetch a remote specification URL (`http://` or `https://`), parse it with `OpenAPIImportService`, and preview or register the source, auth config, selected endpoints, and parameters.
- **Dynamic Endpoint Rules & Live Path Discovery (`api/routes/workspaces.py`):**
  - `GET /api/workspaces/{workspace_id}/endpoints/{endpoint_id}/rules` lists active rules bound to an endpoint's `APIFieldMapping` rows.
  - `POST /api/workspaces/{workspace_id}/endpoints/{endpoint_id}/rules` creates a `MetricDefinition` rule and `APIFieldMapping` (supporting `source_path`, `operator`, `threshold`, `severity`, `message`, optional `source_unit`/`target_unit`, optional `when_path`/`when_equals` filter, and optional `monitor_enabled`/`monitor_interval_seconds`/`monitor_parameters`).
  - `POST /api/workspaces/{workspace_id}/endpoints/{endpoint_id}/rules/test` dry-runs a rule against a sample JSON payload before saving.
  - `GET /api/workspaces/{workspace_id}/endpoints/{endpoint_id}/parameters` returns the active version's parameter definitions for probing.
  - `POST /api/workspaces/{workspace_id}/endpoints/{endpoint_id}/discover-paths` executes the endpoint live with supplied parameters and returns flattened JSON paths and sample values via `extract_json_paths`.
  - `DELETE /api/workspaces/{workspace_id}/rules/{metric_key}/{rule_id}` deletes a rule (and removes orphaned mappings/metrics when no rules remain).
- **Scheduled Background Monitor (`api/routes/monitor.py`):**
  - `GET /api/monitor/status` returns scheduler state, monitored rule statuses, and active background alerts.
  - `POST /api/monitor/alerts/clear` clears active background alerts from memory.
  - `PATCH /api/monitor/rules/{metric_key}/{rule_id}` updates monitoring schedule (`enabled`, `interval_seconds`, `parameters`) on a rule.
  - `POST /api/monitor/rules/{metric_key}/{rule_id}/check-now` triggers an immediate one-off background check for a rule.
- **WebSocket Real-Time Agent Streaming (`api/routes/agent.py`):**
  - `WS /api/agent/ws/stream` accepts the initial `AgentQueryRequest` JSON frame and streams LangGraph lifecycle events (`start`, `context_loaded`, `node_started`, `plan_created`, `tool_call`, `tool_executing`, `tool_result`, `guard_checked`, `ai_message`, `completed`, `done`) frame-by-frame without HTTP proxy buffering.
- **Workspace Filtering, Auth Modes, and Retry Policy:**
  - `GET /api/rules`, `GET /api/audit-events`, and `GET /api/agent-runs` accept optional `?workspace_id=<uuid>` filtering.
  - `POST /api/workspaces/{workspace_id}/sources` supports `none`, `api_key` (header or query placement), `bearer`, `basic`, and `oauth2` (Client Credentials with automatic token caching/refresh).
  - `PUT /api/endpoints/{endpoint_id}` accepts `retry_config` (`max_retries`, `backoff_seconds`, `backoff_factor`).

Hardcoded `pressure_psi` fallback rules have been removed; only rules defined in the database are loaded by the guard pipeline and monitor.

## 13. Boundaries

This package does not:

- authenticate or authorize;
- filter safety rules, audit events, or agent runs by the caller's workspace;
- pass a graph checkpointer;
- redact `/agent/query` tool payloads;
- validate `base_url` with the connector;
- apply `placement=query` when the tool later runs;
- return `unhealthy` from health;
- hide exception text on a failed query or stream.

## 14. Testing status

API tests use FastAPI's test client or call route functions with a mock session. They do not start Uvicorn.

| Module | What it currently asserts |
|---|---|
| `test_api_health.py` | A successful `SELECT 1` is `healthy`. A database exception is `degraded`. OpenAPI contains `/api/health`. |
| `test_api_agent.py` | OpenAPI contains `/api/agent/query`. A scripted graph returns the answer, one tool step, and calls the execution service. A graph exception becomes HTTP 500 and the detail contains `Agent graph execution failed`. |
| `test_api_workspaces.py` | OpenAPI paths for workspaces, sources, endpoints, and rules. List and create helpers read the mock session. Rule creation appends metadata. Source delete removes the source row. |
| `test_api_streaming.py` | OpenAPI contains `/api/agent/stream`. `generate_agent_events` emits `start`, `context_loaded`, `node_started`, tool activity, `guard_checked`, `completed`, and `[DONE]`. `node_started` is yielded before the scripted model returns. The route response is `text/event-stream` and includes the padding comment. |
| `test_api_endpoint_rules.py` | Endpoint rule CRUD, dry-run testing, parameter inspection, live path discovery, and conditional `when_path`/`when_equals` persistence. |
| `test_api_openapi_import.py` | File upload and remote URL preview/import routes for OpenAPI 3.x, Swagger 2.0, and Postman v2.1 specs. |
| `test_rule_monitor_service.py` | Background monitor polling, alert triggering, alert clearing, and schedule updates. |

`TESTING.md` lists the command and the branches these modules do not cover.
