# API Architecture Decision Record

## Status

This record describes the FastAPI package as it is implemented. `API.md` is the route reference. This document does not specify the graph loop, the connector, or the database DDL.

## Context

The dashboard needs one HTTP process for health, agent turns, and registry edits. Agent turns are long because they call a local model and external APIs. Registry edits are ordinary row writes. The browser runs on another origin during development.

The other packages already own tools, graph compilation, rules, and sessions. This package is the composition root.

## Decision

`create_app()` mounts three routers under `/api` and leaves OpenAPI at `/docs`. CORS allows the four local Vite and port-3000 origins, with credentials.

A request session comes from `session_scope()` through `get_db_session`. Routes that mutate call `session.commit()` themselves as well. Agent persistence uses a second, separate `session_scope` so a failed audit write can be swallowed without failing the HTTP response that already has an answer.

`/agent/query` is one JSON invoke. `/agent/stream` prepares the same graph, then iterates `graph.stream` on a worker thread and flushes SSE. Both use `recursion_limit` 25 and no checkpointer. Conversation continuity is `ConversationMemoryService` keyed by `session_id`.

Safety rules are a process-wide dependency: two hardcoded pressure rules plus every active metric. They are not filtered by `workspace_id`.

Secrets typed into source creation are written to `os.environ` and `.env`. The row stores only `secret_ref`.

Deletes walk child rows in application code because the foreign keys are `RESTRICT`.

## Rationale

- One FastAPI app keeps the dashboard on a single origin prefix. OpenAPI stays at the framework default so `/api/docs` is not required.
- CORS is an explicit origin list because `allow_credentials` is true. A wildcard origin would not match that setting.
- The request session commits on a clean exit so read routes do not need their own commit. Write routes commit before building the response so a later serialization error does not leave the client unsure about an uncommitted row. The extra context commit is then empty.
- Query and stream share setup so the model, tools, prompt, and rules cannot drift between the two endpoints. The stream adds redaction and incremental events. The query returns the raw tool payload.
- SSE is produced off the event loop because `graph.stream` is synchronous. A queue plus `sleep(0)` is what makes each chunk leave before the next model call. The 2048-space comment exists to clear proxy buffering before `start`.
- Persistence is best-effort. `save_agent_run_and_audit` prints and returns a fresh UUID when the insert fails. The user still receives the answer or the SSE `completed` event. That UUID does not identify a row.
- Hardcoded `pressure_psi` rules remain even when the metric query fails. Workspace rules are merged into the same map so the guard can see them without a second load inside the graph.
- `secret_value` is accepted on create so the dashboard can register a key without a separate secrets screen. The implementation writes the process environment and a local `.env` file. It does not encrypt the value and it ignores a file write error after the environment assignment.
- Child deletes are explicit because the schema blocks deleting a source that still has endpoints, executions, or payloads.

## Request flow

```text
HTTP /api/agent/query
    |
    +-- get_db_session
    +-- load_workspace_tools
    +-- workspace system prompt + core directives
    +-- conversation history
    +-- get_safety_rules
    |
    v
build_agent_graph(...).invoke(...)
    |
    +-- AgentQueryResponse
    +-- save_agent_run_and_audit   (separate session)
```

The stream replaces `invoke` with `stream` and yields SSE. Registry routes stop at the session. They do not build a graph.

## Boundaries

This package does not:

- verify a caller;
- scope audit, runs, or safety rules to one workspace;
- attach a checkpointer;
- validate a base URL through `APIConfig`;
- honor auth `placement=query`;
- redact the query response or the SSE `start` prompt.

## Controls in scope

- Pydantic rejects an empty prompt and a non-UUID workspace id before the route body runs.
- Unknown HTTP methods on create are stored as `GET`. On update, an unknown method is ignored.
- Paths gain a leading slash.
- Stream tool args and tool outputs pass through `_redact` for the listed key markers.
- Health does not raise when PostgreSQL is down. It returns `degraded`.
- 404 is used when a workspace, source, or endpoint id is absent.

These controls do not stop a caller from using another workspace's id.

## Alternatives deferred

- Authentication and membership checks: not implemented.
- Workspace-filtered `get_safety_rules`: not implemented. The hardcoded pressure rules are always present.
- A secret store other than the environment and `.env`: not implemented.
- Redacting `/agent/query`: not implemented.
- Returning the real run id when persistence fails: the function returns an unsaved UUID instead.
- `unhealthy` as a health status: the schema allows it and the route does not use it.
- Parameter location `body`: the schema allows it and the database check does not.

## Consequences

Any client that can reach the port can list runs and audits and can change sources. A secret entered in the create-source form is visible to this process and to whatever can read `.env`.

Agent memory depends on `agent_runs.session_id`. Until a migration adds that column, both the history read and the run insert fail against a head-migrated database. The insert failure is swallowed. The history failure fails the request.

`blocked_by_guard` means the graph state had `has_critical_violation`. A query exception is stored as `failed` but still passes `has_critical=True` into the helper, and the error message takes precedence, so the status is `failed`.
