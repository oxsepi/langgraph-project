# Database Layer

`DATABASE.md` in this folder is the table-by-table description. This file is the short map. `ARCHITECTURE.md` records the design choices, and `TESTING.md` records how the layer is tested.

## Purpose

The `database` package maps the project onto PostgreSQL and exposes a session plus three repositories. Models describe 18 tables. Repositories never commit the caller's session. `session_scope()` is the helper that commits, rolls back, and closes.

The package does not import the connector, the graph, or the processing modules.

## Layout

| Path | Responsibility |
|---|---|
| `base.py` | `Base` and the constraint naming convention. |
| `settings.py` | Required `DATABASE_URL`, stored as `SecretStr`. |
| `connection.py` | Engine, `SessionLocal`, and `session_scope()`. |
| `models/` | ORM classes. Importing `models` registers every table on `Base.metadata`. |
| `repositories/` | `BaseRepository`, `APISourceRepository`, `EndpointRepository`, `ExecutionRepository`. |

`from langgraph_project.database import Base` does not connect. Asking the package for `engine`, `SessionLocal`, or `session_scope` builds the engine and requires `DATABASE_URL`.

## Schema install

From the repository root, with `DATABASE_URL` set:

```powershell
uv run alembic upgrade head
```

The head revision is `b2c3d4e5f6a7`. It does not add `workspaces.system_prompt` or `agent_runs.session_id`. Those columns exist on the ORM models and are listed in section 10 of `DATABASE.md`.

No revision seeds `roles`. The allowed names are `owner`, `admin`, `operator`, and `viewer`, but the rows have to be inserted separately.

## Session usage

```python
from langgraph_project.database import session_scope
from langgraph_project.database.repositories import APISourceRepository

with session_scope() as session:
    sources = APISourceRepository(session).list_by_workspace(workspace_id)
```

The context manager commits if the block returns, and rolls back if it raises. Repository methods may flush. They do not commit.

## Tables

| Group | Tables |
|---|---|
| Identity | `users`, `roles`, `workspaces`, `workspace_memberships` |
| API registry | `api_sources`, `api_auth_configs`, `api_endpoints`, `api_endpoint_versions`, `api_parameters` |
| Meaning of data | `metric_definitions`, `domain_entities`, `api_field_mappings` |
| Call history | `api_executions`, `raw_payloads`, `measurements` |
| Agent history | `agent_runs`, `agent_run_steps`, `audit_events` |

Column types, checks, indexes, and delete actions are in `DATABASE.md`.

## Repository surface

- `APISourceRepository` lists and loads sources inside a workspace and reads the one auth-config row.
- `EndpointRepository` loads endpoints, versions, and parameters. `list_available_by_workspace()` returns enabled endpoints of active sources. It does not require an active version.
- `ExecutionRepository` creates a `queued` execution and moves it through `running` to `succeeded`, `failed`, `timeout`, or `cancelled`. Terminal states do not move again. Status changes take a row lock with `FOR UPDATE`.

`BaseRepository.update()` refuses unknown columns and primary-key changes.

Users, workspaces, metrics, entities, payloads, measurements, runs, and audit events have models and no repository class.

## Boundaries that affect callers

- Workspace filtering is a method argument, not row-level security. A primary-key get does not infer the workspace.
- `api_auth_configs.config` and `users.password_hash` are stored as given. This layer does not encrypt or hash them.
- `measurements` does not force the entity, metric, and execution to share `workspace_id`.
- `audit_events` can be updated or deleted. The table has no append-only rule.
- `updated_at` changes on ORM updates. A raw SQL update does not refresh it.
