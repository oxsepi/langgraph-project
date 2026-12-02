# Application Layer

`APPLICATION.md` in this folder is the behavioral reference. This file is the short map. `ARCHITECTURE.md` records the design choices, and `TESTING.md` records how the layer is tested.

## Purpose

The application package connects a workspace's stored API definitions to a connector call, and it turns those definitions into agent tools. It also reads completed agent runs back as recent messages plus a text summary of older ones.

It does not import the graph builder, FastAPI, or the processing package.

## Layout

| Module | Responsibility |
|---|---|
| `api_execution_service.py` | Load one endpoint, call it, and persist the attempt. |
| `agent_tools.py` | Build `StructuredTool` objects for the workspace. |
| `conversation_service.py` | Read completed runs for a session. |
| `secrets.py` | Resolve `secret_ref` from the environment or `.env`. |
| `exceptions.py` | Failures raised before an execution row exists. |

The package export includes `APIExecutionService`, `APIExecutionResult`, `EnvSecretProvider`, and the exceptions in `exceptions.py`. Import `load_workspace_tools` and `ConversationMemoryService` from their modules.

## Execute one endpoint

```python
from langgraph_project.application import APIExecutionService

result = APIExecutionService().execute(
    workspace_id,
    endpoint_id,
    parameters={"city": "Ahvaz"},
)
```

`result.status` is `succeeded`, `failed`, or `timeout`. `result.data` is set only for success.

The service commits a `queued` row, commits `running`, and only then performs HTTP. Parameter errors, inactive resources, missing secrets, and unsupported auth modes are raised first and do not insert a row. `basic` and `oauth2` are stored by the database and rejected here.

`EnvSecretProvider` reads the variable named by `secret_ref`. The process environment overrides `.env`.

## Tools and memory

`load_workspace_tools(session, workspace_id, execution_service)` returns one tool per enabled endpoint on an active source that also has an active version. The tool name is `operation_key`. The tool returns a JSON string. Configuration and secret failures use a fixed message so the secret name is not returned to the model.

`ConversationMemoryService.get_session_history` keeps the last five completed turns by default and folds older turns into truncated lines. It queries `agent_runs.session_id`. That column is on the ORM model and is not created by the current Alembic head.

## Boundaries

- This layer does not set `agent_run_id` on the execution it creates.
- It does not write measurements, audit events, or field mappings.
- It does not hold a database transaction open during the HTTP call.
- A disabled endpoint is reported as disabled before the service checks that its source belongs to the workspace.
