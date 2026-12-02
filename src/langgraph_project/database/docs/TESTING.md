# Database Test Strategy

`DATABASE.md` describes the tables and repositories. This file describes which tests protect that behavior and which commands to run.

## Isolation rules

Database unit tests must not require a running PostgreSQL instance, `DATABASE_URL`, or Alembic.

Repository tests pass a `MagicMock` session or an in-memory model. Observability tests read `Model.__table__` and construct model objects. They do not prove that a migrated database accepts the same rows.

A test that opens `session_scope()`, calls `create_all`, or runs `alembic upgrade` is an integration test. None of the modules below do that.

## Unit modules

Run these from the repository root:

```powershell
uv run pytest src/langgraph_project/tests/test_repositories_unit.py src/langgraph_project/tests/test_observability_models.py -v
```

| Module | What it currently asserts |
|---|---|
| `src/langgraph_project/tests/test_repositories_unit.py` | `add()` and `create(flush=True)` do not commit or close. `update()` rejects an unknown field and a primary key. `create_execution()` starts at `queued`, flushes, and does not commit. `mark_succeeded()` from `running` sets `duration_ms`, `http_status`, and clears both error fields. `mark_running()` from `succeeded` raises `InvalidStateTransitionError` and does not flush. HTTP status `99` raises `ValueError` and does not flush. `list_parameters()` filters `api_parameters.endpoint_version_id`. `list_available_by_workspace()` joins `api_endpoints` to `api_sources` and filters `api_sources.workspace_id`. |
| `src/langgraph_project/tests/test_observability_models.py` | `AgentRun`, `AgentRunStep`, and `AuditEvent` store the attributes passed to the constructor. The ORM metadata contains the expected check and index names, including the naming-convention prefix `ck_agent_runs_valid_agent_run_status`. `APIExecution.agent_run_id` can point at a run id. |

The observability checks inspect metadata. They do not inspect the names written by `b2c3d4e5f6a7`. A constraint can pass this test and still have a different name in PostgreSQL. Section 10 of `DATABASE.md` lists that difference.

## Behaviors these modules do not cover

The implementation includes the following. The two unit modules do not yet assert them against a database or a fake session:

- `APISourceRepository` lookup, workspace name match, pagination limits, and auth-config `active_only`.
- Duplicate `operation_key`, duplicate source name, and the partial unique active version.
- The measurement check that exactly one value column is set, and the raw-payload check that exactly one representation is set.
- `FOR UPDATE`, `EntityNotFoundError`, timeout and cancel transitions, and a `completed_at` earlier than `started_at`.
- `session_scope()` commit, rollback, and close.
- Alembic upgrade and downgrade of either revision.
- The missing `system_prompt` and `session_id` columns relative to head.
- Cross-workspace foreign keys. The schema allows them, and no test tries to insert one.

Application tests in `test_application_execution_service.py` and `test_api_workspaces.py` mock sessions or repositories. They are not part of this unit command.

Add PostgreSQL coverage with a real migrated database before describing constraints, cascades, or partial indexes as tested. Keep the current unit command free of that dependency.
