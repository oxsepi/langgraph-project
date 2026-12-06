# Database Layer

## 1. Overview

The `database` package is the PostgreSQL persistence boundary. It defines the ORM models, the session lifecycle, and the repositories that read and write rows. It does not call external APIs, run the agent graph, evaluate safety rules, or hash passwords.

The current schema has 18 tables. Workspace-owned configuration (API sources, endpoints, metrics, domain entities) is separate from runtime history (executions, raw payloads, measurements, agent runs, audit events).

Two schema sources exist, and they are not identical:

- The ORM models in `models/` are what SQLAlchemy uses at runtime.
- The Alembic revisions in `migrations/versions/` are what `alembic upgrade head` applies to PostgreSQL.

Section 11 lists the columns and constraint names that differ. A database created only from the current revisions does not yet contain `workspaces.system_prompt` or `agent_runs.session_id`.

## 2. Package structure

| Module | Responsibility |
|---|---|
| `base.py` | Declarative base and the constraint naming convention. |
| `settings.py` | Load `DATABASE_URL` as a `SecretStr`. |
| `connection.py` | Create the engine, session factory, and `session_scope()`. |
| `__init__.py` | Export `Base` immediately. Load the engine only when a caller asks for it. |
| `models/` | One ORM class per table. `models/__init__.py` imports every model so Alembic sees the full metadata. |
| `repositories/base.py` | Generic add, create, update, delete, count, and exists helpers. |
| `repositories/api_source_repository.py` | Workspace-scoped source lookup and the single auth-config row. |
| `repositories/endpoint_repository.py` | Endpoint, version, and parameter queries. |
| `repositories/execution_repository.py` | Create API executions and move them through the status machine. |

There is no repository for users, roles, workspaces, memberships, metrics, domain entities, field mappings, raw payloads, measurements, agent runs, or audit events. Those tables are mapped, and other layers use the models or ad-hoc queries.

## 3. Tools and why they are used

| Tool | Where it appears | Why this layer uses it |
|---|---|---|
| PostgreSQL | All migrations and column types. | The schema uses `JSONB`, `timestamptz`, partial unique indexes, and boolean-to-int checks. Those are PostgreSQL features, not generic SQL. |
| SQLAlchemy 2 | `DeclarativeBase`, `Mapped`, `mapped_column`. | Models, sessions, and repositories share one metadata object. The project requires SQLAlchemy `>=2.1.8`. |
| Alembic | `migrations/`. | Schema changes are versioned revisions. `env.py` points Alembic at `Base.metadata` and enables `compare_type` and `compare_server_default`. |
| psycopg 3 | `psycopg[binary]` in `pyproject.toml`. | PostgreSQL driver expected by the SQLAlchemy URL. The URL itself is not hardcoded. |
| Pydantic Settings | `settings.py`. | `database_url` is a `SecretStr`, read from the environment or `.env`. Extra environment variables are ignored. |
| `JSONB` | Auth config, endpoint schemas, metrics, payloads, measurements, run steps, audit details. | Nested provider and agent data stays queryable without a new table for every shape. |
| `sa.Uuid()` | Every primary key. | Identifiers are UUIDs generated in Python. The database columns have no `gen_random_uuid()` default. |

The package does not use a SQLite dialect, database enums, or row-level security. Status and role fields are strings plus `CHECK` constraints so the allowed values stay visible in the migration.

## 4. Connection, settings, and transactions

`Settings.database_url` is required. Importing `langgraph_project.database.connection` builds the engine immediately:

- `pool_pre_ping=True`, so a connection that the server has already closed is checked before use.
- `echo=False`. SQL is not logged by the engine.
- `SessionLocal` uses `autoflush=False` and `expire_on_commit=False`.

`session_scope()` opens a session, commits on a clean exit, rolls back and re-raises on any exception, and always closes the session. Loaded attributes remain readable after commit because instances are not expired. Unloaded relationships cannot be lazy-loaded after the session is closed.

Repositories take a caller-owned `Session`. They flush when asked. They do not commit, roll back, or close. The application code that opens the session owns the transaction.

`from langgraph_project.database import Base` does not open a connection. `SessionLocal`, `engine`, and `session_scope` are loaded through `__getattr__` on first use. Alembic's `env.py` imports the engine, so `alembic upgrade` requires `DATABASE_URL`.

## 5. Identifiers, timestamps, and names

Primary keys are Python `uuid.uuid4` defaults on the ORM column. An `INSERT` that omits `id` and does not go through the ORM fails the `NOT NULL` constraint, because PostgreSQL has no default for these columns.

`created_at` columns use `server_default=now()`. `updated_at` has the same server default and, on the ORM attribute, `onupdate=func.now()`. That `onupdate` runs when SQLAlchemy emits an ORM `UPDATE`. The migrations do not install a trigger, so a raw SQL update leaves `updated_at` unchanged.

Constraint names created from model metadata use:

| Kind | Pattern |
|---|---|
| Index | `ix_<table>_<first_column>` |
| Unique | `uq_<table>_<first_column>` |
| Check | `ck_<table>_<constraint_name>` |
| Foreign key | `fk_<table>_<first_column>_<referred_table>` |
| Primary key | `pk_<table>` |

The initial revision was autogenerated and uses this convention. The second revision names many constraints by hand. Section 11 records that split.

Explicit unique-constraint names such as `uq_api_source_workspace_name` are kept as written on the model. They do not go through the short `uq_<table>_<column>` pattern.

## 6. Tables

Delete actions in this section are the foreign-key `ON DELETE` actions. They are not application policy checks.

### 6.1 `users`

Account row. This table stores `password_hash` only. It does not hash, verify, or expire passwords.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | UUID | no | Python `uuid4` | Primary key. |
| `email` | `varchar(255)` | no | | Unique. |
| `password_hash` | `varchar(255)` | no | | Opaque string. |
| `full_name` | `varchar(150)` | no | | |
| `is_active` | boolean | no | `true` | |
| `is_platform_admin` | boolean | no | `false` | Platform-wide flag, separate from workspace roles. |
| `email_verified_at` | `timestamptz` | yes | | |
| `last_login_at` | `timestamptz` | yes | | |
| `created_at` | `timestamptz` | no | `now()` | |
| `updated_at` | `timestamptz` | no | `now()` | ORM `onupdate` only. |

### 6.2 `roles`

Lookup of the four workspace role names. The migration does not insert these rows. A membership cannot be created until a matching role row exists.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | UUID | no | Python `uuid4` | Primary key. |
| `name` | `varchar(50)` | no | | Unique. Check: `owner`, `admin`, `operator`, `viewer`. |
| `description` | text | yes | | |
| `created_at` | `timestamptz` | no | `now()` | |

Check name on the model: `ck_roles_valid_role_name`.

### 6.3 `workspaces`

One isolated configuration scope. `slug` is globally unique. `name` is not.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | UUID | no | Python `uuid4` | Primary key. |
| `name` | `varchar(150)` | no | | |
| `slug` | `varchar(100)` | no | | Unique. |
| `description` | text | yes | | |
| `system_prompt` | text | yes | | On the ORM model only. See section 11. |
| `status` | `varchar(20)` | no | `active` | Check: `active`, `suspended`, `archived`. |
| `created_by` | UUID | no | | FK to `users.id`, `ON DELETE RESTRICT`. |
| `created_at` | `timestamptz` | no | `now()` | |
| `updated_at` | `timestamptz` | no | `now()` | ORM `onupdate` only. |

Check name: `ck_workspaces_valid_status`.

### 6.4 `workspace_memberships`

A user has at most one membership row per workspace. The role lives on this row, not on `users`.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | UUID | no | Python `uuid4` | Primary key. |
| `workspace_id` | UUID | no | | FK to `workspaces.id`, `RESTRICT`. |
| `user_id` | UUID | no | | FK to `users.id`, `RESTRICT`. |
| `role_id` | UUID | no | | FK to `roles.id`, `RESTRICT`. |
| `status` | `varchar(20)` | no | `active` | Check: `invited`, `active`, `suspended`. |
| `joined_at` | `timestamptz` | yes | | |
| `created_at` | `timestamptz` | no | `now()` | |

Unique: `uq_workspace_membership_user` on `(workspace_id, user_id)`. Check: `ck_workspace_memberships_valid_membership_status`.

### 6.5 `api_sources`

An external API registered inside one workspace. Names are unique per workspace, not globally.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | UUID | no | Python `uuid4` | Primary key. |
| `workspace_id` | UUID | no | | FK to `workspaces.id`, `RESTRICT`. |
| `name` | `varchar(150)` | no | | |
| `description` | text | yes | | |
| `base_url` | text | no | | Stored as text. This table does not apply the connector URL checks. |
| `version` | `varchar(50)` | yes | | Provider version label, not an endpoint version. |
| `status` | `varchar(20)` | no | `draft` | Check: `draft`, `active`, `disabled`. |
| `created_by` | UUID | no | | FK to `users.id`, `RESTRICT`. |
| `created_at` | `timestamptz` | no | `now()` | |
| `updated_at` | `timestamptz` | no | `now()` | ORM `onupdate` only. |

Unique: `uq_api_source_workspace_name` on `(workspace_id, name)`. Check: `ck_api_sources_valid_status`.

### 6.6 `api_auth_configs`

At most one auth row per source. Deleting the source deletes this row.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | UUID | no | Python `uuid4` | Primary key. |
| `api_source_id` | UUID | no | | Unique FK to `api_sources.id`, `CASCADE`. |
| `auth_type` | `varchar(30)` | no | | Check: `none`, `api_key`, `bearer`, `basic`, `oauth2`. |
| `config` | `jsonb` | no | `{}` | Not encrypted by this layer. |
| `secret_ref` | `varchar(255)` | yes | | Reference string. This layer does not resolve it. |
| `is_active` | boolean | no | `true` | |
| `created_at` | `timestamptz` | no | `now()` | |
| `updated_at` | `timestamptz` | no | `now()` | ORM `onupdate` only. |

Check: `ck_api_auth_configs_valid_auth_type`. Unique: `uq_api_auth_configs_api_source_id`.

The check allows `basic` and `oauth2`. Whether a caller can execute those types is decided outside this package.

### 6.7 `api_endpoints`

A named operation on one source. `operation_key` is unique per source.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | UUID | no | Python `uuid4` | Primary key. |
| `api_source_id` | UUID | no | | FK to `api_sources.id`, `RESTRICT`. |
| `operation_key` | `varchar(100)` | no | | |
| `name` | `varchar(150)` | no | | |
| `description` | text | no | | |
| `is_enabled` | boolean | no | `true` | |
| `created_at` | `timestamptz` | no | `now()` | |
| `updated_at` | `timestamptz` | no | `now()` | ORM `onupdate` only. |

Unique: `uq_api_endpoint_source_operation` on `(api_source_id, operation_key)`.

### 6.8 `api_endpoint_versions`

History of method, path, timeout, and schemas for one endpoint. HTTP shape lives here, not on `api_endpoints`.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | UUID | no | Python `uuid4` | Primary key. |
| `endpoint_id` | UUID | no | | FK to `api_endpoints.id`, `RESTRICT`. |
| `version_number` | integer | no | | |
| `http_method` | `varchar(10)` | no | | Check: `GET`, `POST`, `PUT`, `PATCH`, `DELETE`. |
| `path` | text | no | | |
| `timeout_seconds` | `numeric(6,2)` | no | `10.00` | Check: greater than 0. |
| `retry_config` | `jsonb` | no | `{}` | Stored only. The connector does not retry. |
| `pagination_config` | `jsonb` | yes | | |
| `request_body_schema` | `jsonb` | yes | | |
| `response_schema` | `jsonb` | yes | | |
| `is_active` | boolean | no | `true` | |
| `created_at` | `timestamptz` | no | `now()` | No `updated_at`. |

Unique: `uq_api_endpoint_version_number` on `(endpoint_id, version_number)`.

Partial unique index `uq_active_endpoint_version` on `(endpoint_id)` where `is_active = true`. PostgreSQL therefore allows many inactive versions and at most one active version per endpoint. The index predicate is `postgresql_where`, so only PostgreSQL enforces it.

`EndpointRepository.get_active_version()` orders active rows by `version_number` descending and returns the first. Under that partial index there is at most one active row.

### 6.9 `api_parameters`

Parameters belong to one endpoint version. Deleting the version deletes its parameters.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | UUID | no | Python `uuid4` | Primary key. |
| `endpoint_version_id` | UUID | no | | FK to `api_endpoint_versions.id`, `CASCADE`. |
| `name` | `varchar(150)` | no | | |
| `location` | `varchar(20)` | no | | Check: `query`, `path`, `header`. |
| `data_type` | `varchar(30)` | no | | Check: `string`, `integer`, `number`, `boolean`, `array`, `object`. |
| `description` | text | yes | | |
| `is_required` | boolean | no | `false` | |
| `default_value` | `jsonb` | yes | | JSON value, not a string column. |
| `validation_rules` | `jsonb` | yes | | Stored only. This package does not evaluate the rules. |
| `created_at` | `timestamptz` | no | `now()` | |

Unique: `uq_api_parameter_version_location_name` on `(endpoint_version_id, location, name)`. The same name may exist once per location on a version.

### 6.10 `metric_definitions`

Workspace-level definition of a measurable field.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | UUID | no | Python `uuid4` | Primary key. |
| `workspace_id` | UUID | no | | FK to `workspaces.id`, `RESTRICT`. |
| `key` | `varchar(100)` | no | | |
| `name` | `varchar(150)` | no | | |
| `description` | text | yes | | |
| `data_type` | `varchar(20)` | no | `number` | Check: `number`, `integer`, `boolean`, `string`, `json`. |
| `unit` | `varchar(50)` | yes | | |
| `aggregation_method` | `varchar(20)` | no | `last` | Check: `none`, `sum`, `avg`, `min`, `max`, `count`, `last`. |
| `metadata` | `jsonb` | no | `{}` | ORM attribute name is `metadata_json`. |
| `is_active` | boolean | no | `true` | |
| `created_at` | `timestamptz` | no | `now()` | |
| `updated_at` | `timestamptz` | no | `now()` | ORM `onupdate` only. |

Unique: `uq_metric_definition_workspace_key` on `(workspace_id, key)`, and `uq_metric_definition_id_workspace` on `(id, workspace_id)`. No child foreign key currently targets that second unique pair. Index: `ix_metric_definitions_workspace_active` on `(workspace_id, is_active)`.

### 6.11 `domain_entities`

A workspace object that measurements can point at. `entity_type` is a free string, not a check constraint.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | UUID | no | Python `uuid4` | Primary key. |
| `workspace_id` | UUID | no | | FK to `workspaces.id`, `RESTRICT`. |
| `entity_type` | `varchar(100)` | no | | |
| `external_key` | `varchar(255)` | yes | | |
| `name` | `varchar(200)` | no | | |
| `description` | text | yes | | |
| `attributes` | `jsonb` | no | `{}` | |
| `created_at` | `timestamptz` | no | `now()` | |
| `updated_at` | `timestamptz` | no | `now()` | ORM `onupdate` only. |

Unique: `uq_domain_entity_workspace_type_external_key` on `(workspace_id, entity_type, external_key)`, and `uq_domain_entity_id_workspace` on `(id, workspace_id)`. In PostgreSQL, `NULL` external keys do not collide, so several rows may share a workspace and type when `external_key` is null. The `(id, workspace_id)` unique pair is not the target of a child foreign key. Index: `ix_domain_entities_workspace_type` on `(workspace_id, entity_type)`.

### 6.12 `api_field_mappings`

Binds one JSON path on an endpoint version to one metric. The same path may map to more than one metric. The same metric may be filled from more than one path. The same path and metric pair may appear only once on a version.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | UUID | no | Python `uuid4` | Primary key. |
| `endpoint_version_id` | UUID | no | | FK to `api_endpoint_versions.id`, `RESTRICT`. |
| `metric_definition_id` | UUID | no | | FK to `metric_definitions.id`, `RESTRICT`. |
| `source_path` | `varchar(500)` | no | | Check: `length(source_path) > 0`. |
| `description` | text | yes | | |
| `transform_config` | `jsonb` | no | `{}` | Stored only. |
| `is_required` | boolean | no | `false` | |
| `is_active` | boolean | no | `true` | |
| `created_at` | `timestamptz` | no | `now()` | |
| `updated_at` | `timestamptz` | no | `now()` | ORM `onupdate` only. |

Unique: `uq_api_field_mapping_version_path_metric`. Indexes: `ix_api_field_mappings_metric`, `ix_api_field_mappings_version_active`.

Nothing in this table checks that the metric and the endpoint's source belong to the same workspace.

### 6.13 `api_executions`

One attempt to call one endpoint version.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | UUID | no | Python `uuid4` | Primary key. |
| `workspace_id` | UUID | no | | FK to `workspaces.id`, `RESTRICT`. |
| `endpoint_version_id` | UUID | no | | FK to `api_endpoint_versions.id`, `RESTRICT`. |
| `agent_run_id` | UUID | yes | | FK to `agent_runs.id`, `SET NULL`. Added by the second revision. |
| `status` | `varchar(20)` | no | `queued` | Check: `queued`, `running`, `succeeded`, `failed`, `cancelled`, `timeout`. |
| `attempt_number` | integer | no | `1` | Check: at least 1. |
| `started_at` | `timestamptz` | no | `now()` | |
| `completed_at` | `timestamptz` | yes | | Check: null or `>= started_at`. |
| `duration_ms` | integer | yes | | Check: null or `>= 0`. |
| `http_status` | integer | yes | | Check: null or between 100 and 599. |
| `request_metadata` | `jsonb` | no | `{}` | |
| `error_code` | `varchar(100)` | yes | | |
| `error_message` | text | yes | | |
| `created_at` | `timestamptz` | no | `now()` | No `updated_at`. |

Indexes: `ix_api_executions_workspace_started`, `ix_api_executions_workspace_status`, `ix_api_executions_endpoint_version`, `ix_api_executions_agent_run`.

The database check allows any jump between the six status strings. `ExecutionRepository` is what narrows the transitions. Section 8.4 describes that machine. The workspace on the execution is not checked against the workspace that owns the endpoint version.

ORM relationship: `agent_run` back to `AgentRun.api_executions`. Deleting a run sets `agent_run_id` to null. It does not delete the execution.

### 6.14 `raw_payloads`

The body kept for one execution. A payload row cannot be deleted while a measurement still references it unless that measurement's `raw_payload_id` is cleared first. The measurement foreign key itself is `SET NULL`.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | UUID | no | Python `uuid4` | Primary key. |
| `api_execution_id` | UUID | no | | FK to `api_executions.id`, `RESTRICT`. |
| `payload_json` | `jsonb` | yes | | |
| `payload_text` | text | yes | | |
| `content_type` | `varchar(150)` | yes | | |
| `size_bytes` | integer | yes | | Check: null or `>= 0`. |
| `checksum_sha256` | `varchar(64)` | yes | | Stored string. This layer does not calculate it. |
| `received_at` | `timestamptz` | no | `now()` | |

Check `ck_raw_payloads_exactly_one_payload_representation`: exactly one of `payload_json` and `payload_text` is SQL `NOT NULL`. A JSON scalar `null` inside `JSONB` is still SQL not-null, so it does not by itself satisfy the text side of this check. Index: `ix_raw_payloads_execution_received` on `(api_execution_id, received_at)`.

### 6.15 `measurements`

One observed value for one entity and one metric, produced by one execution.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | UUID | no | Python `uuid4` | Primary key. |
| `workspace_id` | UUID | no | | FK to `workspaces.id`, `RESTRICT`. |
| `entity_id` | UUID | no | | FK to `domain_entities.id`, `RESTRICT`. |
| `metric_definition_id` | UUID | no | | FK to `metric_definitions.id`, `RESTRICT`. |
| `api_execution_id` | UUID | no | | FK to `api_executions.id`, `RESTRICT`. |
| `raw_payload_id` | UUID | yes | | FK to `raw_payloads.id`, `SET NULL`. |
| `value_numeric` | `numeric(24,8)` | yes | | |
| `value_text` | text | yes | | |
| `value_boolean` | boolean | yes | | |
| `value_json` | `jsonb` | yes | | |
| `quality` | `varchar(20)` | no | `good` | Check: `good`, `uncertain`, `bad`, `missing`. |
| `observed_at` | `timestamptz` | no | | Caller supplies the observation time. |
| `recorded_at` | `timestamptz` | no | `now()` | |

Check `ck_measurements_exactly_one_measurement_value` uses PostgreSQL `(column IS NOT NULL)::int`. Exactly one of the four value columns is SQL not-null. Quality `missing` can still be stored only when one value column is present. The database does not require that value column to match `metric_definitions.data_type`.

Indexes: `ix_measurements_workspace_observed`, `ix_measurements_entity_metric_observed`, `ix_measurements_execution`, `ix_measurements_raw_payload`.

The single-column foreign keys do not force the entity, metric, execution, and payload to belong to `workspace_id`.

### 6.16 `agent_runs`

One agent invocation in a workspace.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | UUID | no | Python `uuid4` | Primary key. |
| `workspace_id` | UUID | no | | FK to `workspaces.id`, `CASCADE`. |
| `session_id` | UUID | yes | | On the ORM model only. See section 11. |
| `user_id` | UUID | yes | | FK to `users.id`, `SET NULL`. |
| `prompt` | text | no | | |
| `status` | `varchar(32)` | no | `pending` | Check: `pending`, `running`, `completed`, `failed`, `blocked_by_guard`. |
| `error_message` | text | yes | | |
| `total_steps` | integer | no | `0` | No check that it matches `agent_run_steps`. |
| `latency_ms` | float | yes | | Check: null or `>= 0`. |
| `token_usage` | `jsonb` | no | `{}` | |
| `final_response` | text | yes | | |
| `started_at` | `timestamptz` | no | `now()` | |
| `completed_at` | `timestamptz` | yes | | Check: null or `>= started_at`. |
| `created_at` | `timestamptz` | no | `now()` | |

ORM relationships: `workspace`, `user`, `steps` with `cascade="all, delete-orphan"` ordered by `step_index`, and `api_executions`.

Indexes declared on the model: `ix_agent_runs_workspace_started`, `ix_agent_runs_workspace_session_started` on `(workspace_id, session_id, started_at)`, `ix_agent_runs_workspace_status`, `ix_agent_runs_user_started`, plus the single-column index created by `session_id` (`ix_agent_runs_session_id`). The second revision creates only the three indexes that do not involve `session_id`.

Deleting a workspace deletes its agent runs. That is the opposite of the `RESTRICT` used by sources, metrics, entities, executions, and measurements.

### 6.17 `agent_run_steps`

One recorded graph step. Deleting the run deletes its steps, both by foreign key and by the ORM cascade.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | UUID | no | Python `uuid4` | Primary key. |
| `agent_run_id` | UUID | no | | FK to `agent_runs.id`, `CASCADE`. |
| `step_index` | integer | no | | Check: `>= 1`. |
| `node_name` | `varchar(64)` | no | | |
| `step_type` | `varchar(32)` | no | | Free string. No check of allowed types. |
| `tool_name` | `varchar(128)` | yes | | |
| `tool_args` | `jsonb` | no | `{}` | |
| `tool_output` | `jsonb` | yes | | |
| `alerts` | `jsonb` | no | `[]` | |
| `has_critical_violation` | boolean | no | `false` | |
| `latency_ms` | float | yes | | Check: null or `>= 0`. |
| `created_at` | `timestamptz` | no | `now()` | |

Unique: `uq_agent_run_step_index` on `(agent_run_id, step_index)`. Indexes: `ix_agent_run_steps_run_step`, `ix_agent_run_steps_node_name`.

### 6.18 `audit_events`

A recorded security, guard, or configuration event. The class docstring calls the trail immutable. The table has no trigger, revoke, or repository that prevents `UPDATE` or `DELETE`.

| Column | Type | Null | Default | Notes |
|---|---|---|---|---|
| `id` | UUID | no | Python `uuid4` | Primary key. |
| `workspace_id` | UUID | yes | | FK to `workspaces.id`, `SET NULL`. |
| `actor_type` | `varchar(32)` | no | `system` | Check: `user`, `agent`, `system`. |
| `actor_id` | UUID | yes | | Not a foreign key. |
| `event_category` | `varchar(64)` | no | | Free string. |
| `severity` | `varchar(16)` | no | `INFO` | Check: `INFO`, `WARNING`, `CRITICAL`. |
| `action` | `varchar(128)` | no | | Free string. |
| `details` | `jsonb` | no | `{}` | |
| `ip_address` | `varchar(64)` | yes | | Text, not the PostgreSQL `inet` type. |
| `created_at` | `timestamptz` | no | `now()` | |

Indexes: `ix_audit_events_workspace_created`, `ix_audit_events_severity`, `ix_audit_events_category`, `ix_audit_events_actor` on `(actor_type, actor_id)`.

## 7. Delete behavior

| Parent deleted | Child | Database action |
|---|---|---|
| `users` | `workspaces.created_by`, `api_sources.created_by`, `workspace_memberships.user_id` | `RESTRICT` |
| `users` | `agent_runs.user_id` | `SET NULL` |
| `workspaces` | sources, memberships, metrics, entities, executions, measurements | `RESTRICT` |
| `workspaces` | `agent_runs` | `CASCADE` |
| `workspaces` | `audit_events.workspace_id` | `SET NULL` |
| `roles` | memberships | `RESTRICT` |
| `api_sources` | `api_auth_configs` | `CASCADE` |
| `api_sources` | `api_endpoints` | `RESTRICT` |
| `api_endpoints` | versions | `RESTRICT` |
| `api_endpoint_versions` | parameters | `CASCADE` |
| `api_endpoint_versions` | field mappings and executions | `RESTRICT` |
| `api_executions` | raw payloads and measurements | `RESTRICT` |
| `agent_runs` | steps | `CASCADE` |
| `agent_runs` | `api_executions.agent_run_id` | `SET NULL` |
| `raw_payloads` | `measurements.raw_payload_id` | `SET NULL` |
| `domain_entities`, `metric_definitions` | measurements or mappings | `RESTRICT` |

`RESTRICT` means the parent row stays until the referencing rows are removed by the caller. This package does not implement that cleanup.

## 8. Repositories

### 8.1 `BaseRepository`

Constructed with a session and a model class. `update()` changes only mapped non-primary-key columns. Unknown names and primary-key names raise `ValueError`. `delete_by_id()` returns `False` when the id is missing. `exists()` raises `ValueError` for unknown filter names. `count()` passes filters through `filter_by`.

`get()`, `list_parameters()`, and `get_active_version()` do not take a workspace id. Workspace filtering exists only on the methods that accept `workspace_id`.

### 8.2 `APISourceRepository`

| Method | Behavior |
|---|---|
| `get_by_id(source_id, workspace_id=None)` | Optional workspace filter. |
| `get_by_name(workspace_id, name)` | Match on workspace and name. |
| `list_by_workspace(...)` | Newest `created_at` first, then `id`. Optional `status`. Default `limit=100`. |
| `get_auth_config(source_id, active_only=True)` | The one auth row. Inactive rows are hidden unless `active_only=False`. |

`limit` must be at least 1 and `offset` cannot be negative. There is no upper bound on `limit`. The same helper is used by the endpoint and execution repositories.

### 8.3 `EndpointRepository`

| Method | Behavior |
|---|---|
| `get_by_id(endpoint_id, api_source_id=None)` | Optional source filter. No workspace filter. |
| `get_by_operation_key(api_source_id, operation_key)` | One endpoint for that source. |
| `list_by_source(...)` | Ordered by `name`, then `id`. `enabled_only` defaults to `True`. |
| `get_active_version(endpoint_id)` | Highest `version_number` among `is_active` rows. |
| `list_versions(endpoint_id)` | All versions, newest number first. |
| `list_parameters(endpoint_version_id)` | Ordered by `location`, then `name`. |
| `list_available_by_workspace(workspace_id)` | Enabled endpoints whose source status is `active`. No pagination and no active-version filter. |
| `list_all_by_workspace(workspace_id)` | Enabled and disabled endpoints whose source status is `active`. |

`list_available_by_workspace` does not require an active endpoint version to exist.

### 8.4 `ExecutionRepository`

`create_execution()` inserts `status="queued"`, requires `attempt_number >= 1`, requires `request_metadata` to be a dict when it is supplied, and sets `started_at` to the current UTC time. The default flush is `True`.

State changes load the row with `SELECT ... FOR UPDATE`. A missing row raises `EntityNotFoundError`. A status that is not allowed for the target raises `InvalidStateTransitionError`. Both inherit from `RepositoryError`. The row lock is a PostgreSQL transaction lock. The unit tests mock the session, so they do not open a database transaction.

`mark_running()` overwrites `started_at`. A later duration therefore starts at the running timestamp, not at the original queued timestamp.

`_finish()` rejects `completed_at` earlier than `started_at` before it changes the status. If one timestamp is timezone-aware and the other is naive, the method drops or copies `tzinfo` so the comparison can run. `duration_ms` is `int(total_seconds * 1000)`, so a fraction of a millisecond is truncated toward zero.

`mark_succeeded()` is allowed only from `running`. It clears `error_code` and `error_message`. `mark_failed()`, `mark_timeout()`, and `mark_cancelled()` are allowed from `queued` or `running`. Timeout sets `error_code` to `TIMEOUT`. Cancel does not set an error code. HTTP status, when provided, must be from 100 through 599. That check runs before the status is changed.

Terminal statuses are `succeeded`, `failed`, `timeout`, and `cancelled`. No repository method leaves a terminal status.

```text
queued ----> running ----> succeeded
   |            |
   |            +---------> failed
   |            +---------> timeout
   |            +---------> cancelled
   +----------------------> failed
   +----------------------> timeout
   +----------------------> cancelled
```

## 9. Migrations

| Revision | Id | What it applies |
|---|---|---|
| Initial schema | `0f7b7d532e02` | The 15 tables from `roles` through `measurements`, using the metadata naming convention. |
| Agent runs and audit | `b2c3d4e5f6a7` | `agent_runs`, `agent_run_steps`, `audit_events`, and nullable `api_executions.agent_run_id`. |

Apply both from the repository root:

```powershell
uv run alembic upgrade head
```

`env.py` imports `langgraph_project.database.models` so every model is registered before Alembic compares metadata. Online mode uses the application engine. Offline mode reads `DATABASE_URL` from settings and escapes percent signs for config interpolation.

The revisions do not seed roles, users, or workspaces.

## 10. Model and migration differences

These are differences between the current ORM metadata and `b2c3d4e5f6a7`, not planned features.

| Item | ORM model | Alembic revisions |
|---|---|---|
| `workspaces.system_prompt` | Nullable text column. | Column is absent. |
| `agent_runs.session_id` | Nullable UUID with `index=True`. | Column is absent. |
| `ix_agent_runs_workspace_session_started` | Declared on the model. | Index is absent. |
| `ix_agent_runs_session_id` | Created by `index=True` on `session_id`. | Index is absent. |
| Check and key names on `agent_runs`, `agent_run_steps`, and `audit_events` | Prefixed by the naming convention, for example `ck_agent_runs_valid_agent_run_status`. | Handwritten short names such as `valid_agent_run_status`. Primary keys and several foreign keys in that revision are also unnamed in the migration source. |
| `updated_at` refresh | ORM `onupdate=func.now()`. | Server default `now()` only. No trigger. |

`uv run alembic revision --autogenerate` compares model metadata with the database. Against a database at `b2c3d4e5f6a7`, that comparison will see at least the missing `system_prompt` and `session_id` columns. Do not treat an autogenerate diff as an already-applied migration.

## 11. Boundaries

This package does not:

- authenticate a user or check a workspace membership before a query;
- encrypt `password_hash`, `api_auth_configs.config`, or `secret_ref`;
- validate `base_url` with the connector rules;
- execute HTTP calls, retries, or pagination described by JSON config;
- extract JSON paths or write measurements from a payload;
- keep an entity, a metric, and an execution in the same workspace;
- seed the four role names;
- make `audit_events` append-only;
- open an engine when a caller only imports a model.

Workspace isolation in this layer is a `WHERE` clause on the repository methods that accept `workspace_id`. It is not a PostgreSQL policy.

## 12. Testing status

Database unit tests do not open PostgreSQL.

| Module | What it currently asserts |
|---|---|
| `src/langgraph_project/tests/test_repositories_unit.py` | The base repository does not commit or close. `update()` rejects unknown fields and primary keys. A new execution is `queued` and is flushed without commit. Success from `running` sets duration, HTTP status, and clears errors. `mark_running()` from `succeeded` raises `InvalidStateTransitionError`. HTTP status 99 is rejected. Parameter and available-endpoint statements are compiled against a mock session. |
| `src/langgraph_project/tests/test_observability_models.py` | In-memory attributes and ORM constraint or index names for `AgentRun`, `AgentRunStep`, `AuditEvent`, and the `APIExecution.agent_run` relationship. |

`APISourceRepository` has no unit test in that module. The tests do not cover duplicate-name constraints, partial version indexes, measurement value checks, migration drift, or `FOR UPDATE` against PostgreSQL. `TESTING.md` in this folder lists the commands and that gap.

Application tests that mock these repositories belong to the application layer. They are not the database unit suite.
