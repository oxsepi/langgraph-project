# Database Architecture Decision Record

## Status

This record describes the database package as it is implemented. `DATABASE.md` is the table and repository reference. This document does not specify connector, graph, or processing behavior.

## Context

API sources, endpoint shapes, metrics, and agent history have to survive process restarts and stay separated by workspace. The shapes are not fixed provider schemas. Execution history and audit data grow separately from the configuration that produced them.

The schema also has to record which version of an endpoint was called, and it has to keep raw responses without forcing every value into one column type.

## Decision

PostgreSQL is the only database this schema targets. SQLAlchemy 2 maps 18 tables. Alembic applies two revisions. Application code uses repositories for sources, endpoints, and API executions. Every other table is a mapped model without a repository.

Transactions belong to the caller. `session_scope()` commits or rolls back. A repository flushes and returns. It does not commit.

Primary keys are application-generated UUIDs. Status, role, method, and quality fields are strings with `CHECK` constraints rather than PostgreSQL enum types. Nested provider and agent data uses `JSONB`.

Endpoint HTTP details live on `api_endpoint_versions`, with at most one active version per endpoint. That limit is a partial unique index. Parameters belong to a version and are deleted with it. Auth config is one optional row per source and is deleted with the source.

API execution status is constrained twice. The table allows six status strings. `ExecutionRepository` allows only the transitions in `DATABASE.md` and locks the row with `FOR UPDATE` before changing it.

Workspace ownership is a `workspace_id` column plus repository filters. It is not row-level security, and child tables do not use composite foreign keys back to `(id, workspace_id)`.

## Rationale

- PostgreSQL is required by the features already in the migrations: `JSONB`, partial indexes, `timestamptz`, and boolean casts inside checks. A second dialect would not enforce the active-version rule or the measurement value check.
- UUIDs avoid coupling identity to a single database sequence. The cost is that an insert outside the ORM must supply `id`, because the column has no server default.
- String checks keep the allowed values in the migration text and avoid an enum migration every time a status is added. The database still rejects values outside the list.
- Versions are separate from endpoints so a call can point at the exact method, path, and timeout that was active. The partial index prevents two active versions for one endpoint without forbidding history.
- `JSONB` stores auth config, schemas, retry config, transforms, payloads, token usage, and audit details whose keys are not stable enough for a column per field. Callers still have to validate those documents. The database only checks that the value is JSON.
- Repositories do not commit so one application operation can write an execution, a payload, and a measurement in one transaction, or roll all of them back.
- `expire_on_commit=False` keeps loaded attributes usable after `session_scope()` commits and closes. Lazy loads after close still fail.
- `pool_pre_ping=True` drops a dead pooled connection before a request uses it.
- `DATABASE_URL` is a `SecretStr` so the usual settings representation does not print the password.
- Most parent deletes are `RESTRICT` so a workspace or source with history cannot disappear accidentally. `agent_runs` is the exception: deleting a workspace cascades to runs and steps. Audit rows survive with a null workspace. Auth config and parameters are owned records, so they cascade.
- The `(id, workspace_id)` unique keys on metrics and entities are present for a future composite foreign key. No child table references them yet, so they do not enforce same-workspace links.

## Data flow

```text
users
  |
  +---- workspaces ---- memberships ---- roles
           |
           +---- api_sources ---- api_auth_configs
           |         |
           |         +---- api_endpoints ---- api_endpoint_versions ---- api_parameters
           |                                        |
           |                                        +---- api_field_mappings ---- metric_definitions
           |
           +---- domain_entities
           |
           +---- api_executions ---- raw_payloads
           |         |                    |
           |         +---- measurements --+
           |                   |
           |                   +---- domain_entities
           |                   +---- metric_definitions
           |
           +---- agent_runs ---- agent_run_steps
           |         |
           |         +---- api_executions.agent_run_id
           |
           +---- audit_events
```

`api_executions.agent_run_id` is nullable. An execution can exist before a run, or remain after the run is deleted.

## Boundaries

This package does not:

- choose or call an API;
- validate a base URL, path, or parameter value;
- resolve `secret_ref` or encrypt auth config;
- hash `password_hash`;
- decide that a user may enter a workspace;
- extract `source_path` from a payload;
- apply `aggregation_method`, `retry_config`, or `pagination_config`;
- treat `audit_events` as append-only.

The connector receives an `APIConfig` built by a higher layer from these rows. The graph does not import this package's repositories directly as part of the database package's contract. Callers above the repositories own that wiring.

## Security controls in scope

- The engine URL comes from the environment and is wrapped as `SecretStr`.
- Importing a model does not open a connection.
- Repository updates cannot assign a primary key or an unknown column.
- Execution transitions reject a finished row moving backward, and they reject an HTTP status outside 100–599 before changing state.
- Role names, workspace status, source status, auth type, HTTP method, parameter location and type, execution status, measurement quality, agent-run status, and audit severity and actor type are closed lists in `CHECK` constraints.
- One active endpoint version is unique per endpoint on PostgreSQL.

These controls do not replace membership checks, secret storage, or network policy. A query that loads by primary key alone can read a row from another workspace if the caller has a database session.

## Lifecycle decision

Configuration rows are long-lived and mostly `RESTRICT` on delete. Runtime rows point at a specific endpoint version so later edits to the active version do not rewrite old executions. Raw payload bodies stay attached to the execution. Measurements may drop the payload link without dropping the measured value.

Agent-run steps are dependent rows. The foreign key and the ORM `delete-orphan` cascade both remove them with the run.

## Alternatives deferred

- PostgreSQL enum types: deferred. Checks already restrict the current lists, and adding a value would still be a migration either way.
- Composite foreign keys from measurements and mappings to `(id, workspace_id)`: deferred. The unique keys exist. The child foreign keys are still single-column, so cross-workspace ids are possible.
- Database-side `updated_at` trigger: deferred. ORM updates refresh the column. Raw SQL does not.
- Append-only audit: deferred. The table is an ordinary table with inserts, and nothing revokes update or delete.
- Repositories for users, workspaces, metrics, measurements, runs, and audit events: not implemented. Callers use the models directly.
- Server-side UUID defaults: deferred. Identity is generated in Python.
- Seeding the four roles inside a migration: not implemented.

## Consequences

`alembic upgrade head` is the schema source for a real database. The ORM model is ahead of that head in two columns, `workspaces.system_prompt` and `agent_runs.session_id`, and the second revision does not use the metadata naming convention. Code that selects those columns against a migrated database fails until a new revision adds them.

Callers must pass `workspace_id` into the repository methods that filter on it. They must close the work of a transaction themselves when they do not use `session_scope()`. They must not treat `retry_config`, `validation_rules`, or `transform_config` as behavior this package already runs.
