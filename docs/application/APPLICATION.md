# Application Layer

## 1. Overview

The `application` package turns stored workspace configuration into six use cases:

- execute one database-defined HTTP endpoint and persist the attempt;
- expose the workspace's active endpoints as LangChain tools;
- rebuild recent conversation turns from completed agent runs;
- parse and import OpenAPI 3.x, Swagger 2.0, and Postman Collection v2.1 specs (from file or URL) into workspace sources and endpoints;
- manage dynamic JSON-path endpoint rules and probe live endpoints for JSON path discovery;
- run scheduled background threshold monitoring against registered endpoints.

It is the layer that sits between PostgreSQL, the connector, and the agent API. It does not decide which tool the model should call, and it does not evaluate safety rules or field mappings.

Validation and secret lookup happen before any execution row is written. The HTTP call runs only after the row has been committed as `running`, so a database transaction is not held open while the remote server responds.

## 2. Package structure

| Module | Responsibility |
|---|---|
| `exceptions.py` | Use-case failures raised before or instead of a normal execution result. |
| `secrets.py` | Resolve `secret_ref` to a `SecretStr` without returning the raw value to logs. |
| `api_execution_service.py` | Load a plan, build the connector request, call `APIManager`, and persist the outcome. |
| `agent_tools.py` | Build one `StructuredTool` per enabled endpoint that has an active version. |
| `conversation_service.py` | Read completed `agent_runs` for one workspace session. |
| `openapi_import_service.py` | Parse OpenAPI 3.x, Swagger 2.0, and Postman v2.1 specs (file or remote URL) with `$ref` and `allOf`/`oneOf`/`anyOf` resolution, preview endpoints, and persist them. |
| `endpoint_rule_service.py` | Create, list, delete, dry-run test, and live-probe dynamic JSON-path rules bound to endpoints. |
| `rule_monitor_service.py` | Periodically execute monitored endpoints in the background, evaluate rules via `DataGuardPipeline`, and track active alerts. |
| `__init__.py` | Export the execution service, its result, the secret provider, and the application exceptions. |

`load_workspace_tools`, `ConversationMemoryService`, and `ToolSchemaBuildError` are importable from their modules. They are not in `__all__`.

## 3. Tools and why they are used

| Tool | Where it appears | Why this layer uses it |
|---|---|---|
| SQLAlchemy session | Plan load, execution writes, conversation history. | The service does not open SQL of its own. It uses the database repositories and `session.get`. |
| Connector `APIConfig`, `APIRegistry`, `APIManager` | `APIExecutionService.execute`. | HTTP, URL safety, and response parsing stay in the connector. This layer only builds one config and reads `APIResult`. |
| Pydantic `SecretStr` and `ValidationError` | Auth material and `APIConfig` construction. | The secret stays wrapped until the connector reads it. A stored URL or timeout that the connector rejects becomes `APIConfigurationError`. |
| `python-dotenv` `dotenv_values` | `EnvSecretProvider`. | A local `.env` can supply a secret when the process environment does not. The file is not required. |
| LangChain `StructuredTool` and Pydantic `create_model` | `agent_tools.py`. | Each endpoint becomes a tool whose arguments match the stored parameters. |
| `langgraph.config.get_stream_writer` | Tool executor. | A running graph stream can receive `tool_executing`. Outside a stream the call is ignored. |
| `hashlib.sha256` and `json` | Raw payload row. | The saved body gets a stable checksum and byte size. |

This package does not import FastAPI, the graph builder, or the processing package.

## 4. Exceptions

| Exception | Base | When it is raised |
|---|---|---|
| `ApplicationServiceError` | `Exception` | Base type. Not raised by itself. |
| `ResourceNotFoundError` | `ApplicationServiceError` | Workspace, endpoint, in-workspace source, or active version is missing. Also raised if the execution row cannot be reread. |
| `ResourceNotActiveError` | `ApplicationServiceError` | Workspace is not `active`, endpoint is disabled, source is not `active`, or the only auth row is inactive. |
| `ParameterValidationError` | `ApplicationServiceError`, `ValueError` | Parameters, path placeholders, header shape, or `json_body` do not match the endpoint contract. |
| `UnsupportedAuthenticationError` | `ApplicationServiceError` | `auth_type` is `basic`, `oauth2`, or any value outside the handled set. |
| `AuthenticationConfigurationError` | `ApplicationServiceError` | `none` has a `secret_ref`, or `api_key` / `bearer` has no `secret_ref`. |
| `APIConfigurationError` | `ApplicationServiceError` | `APIConfig` rejects the stored base URL, timeout, or header name. The connector's `ValidationError` is not chained. |
| `SecretNotFoundError` | `LookupError` | The secret variable is missing or blank. It is not an `ApplicationServiceError`. |
| `ToolSchemaBuildError` | `Exception` | A tool schema cannot be built. It is not an `ApplicationServiceError`. |
| `ValueError` | | `attempt_number < 1`, or `secret_ref` is blank. |
| `TypeError` | | `parameters` is not a mapping. |

`execute()` lets these exceptions propagate. It does not turn them into an `APIExecutionResult`, and it does not insert an execution row for them. The tool wrapper in section 11 catches a subset and returns JSON instead.

## 5. Secrets

`SecretProvider.get_secret(secret_ref)` returns a `SecretStr`.

`EnvSecretProvider` is the default.

- Process environment wins over `.env`.
- The default file is `.env` in the current working directory. Pass `env_file=None` to ignore files.
- A missing file is an empty source, not an error.
- `secret_ref` must be a non-empty string. It is stripped and used as the variable name. The database is expected to store that name, not the secret.
- A missing value, or a value that is empty after `strip`, raises `SecretNotFoundError`. The message includes the variable name.
- Tests can inject `environ` so the real process environment is not read.

`get_secret` is called while building `APIConfig`, before the queued row is inserted.

## 6. Execution flow

`APIExecutionService` is constructed with three optional seams:

| Argument | Default | Role |
|---|---|---|
| `session_context` | `database.connection.session_scope` | Opens one short transaction. Imported only on first use. |
| `secret_provider` | `EnvSecretProvider()` | Resolves `secret_ref`. |
| `manager_factory` | `APIManager` | Builds the connector manager from a one-source registry. |

`execute(workspace_id, endpoint_id, parameters=None, json_body=None, attempt_number=1)` does the following:

1. Reject a bad `attempt_number`, a non-mapping `parameters`, or a non-JSON `json_body`.
2. Load the plan in one session and close it.
3. Build the path, query, and headers. Validate parameters.
4. Build `APIConfig`, including the secret lookup.
5. In a new session, insert an execution with status `queued` and commit it.
6. In another session, move that row to `running` and commit it.
7. Call `APIManager.fetch` with no database session open.
8. Close the manager. A close failure is ignored so the outcome can still be saved.
9. Persist success, timeout, or failure in a new session, then reread `duration_ms`.

`request_metadata` stores source, endpoint, and version ids, the HTTP method, the sorted names of parameters that were present in the runtime mapping, and `has_json_body`. It does not store parameter values, the URL, the body, or the secret.

The service does not set `agent_run_id`. Rows created here keep that column null. It also does not increment attempts on its own. The caller passes `attempt_number`, and the repository only checks that it is at least 1.

An unexpected exception from `manager.fetch`, including `APIRegistryError` and a non-serializable body that the connector raises later, is not stored as exception text. The row is marked `failed` with `INTERNAL_CONNECTOR_ERROR` and the message `An unexpected connector error occurred.` The same generic result is returned.

If persisting the connector result fails after `running` was committed, the exception propagates and the row can remain `running`. The success path marks success and inserts the raw payload in one session. A payload failure rolls that session back, which also rolls back the success mark.

## 7. What the plan requires

All of these checks use the first session. The order is the order in code.

| Check | Failure |
|---|---|
| Workspace id exists. | `ResourceNotFoundError` |
| `workspace.status == "active"`. `suspended` and `archived` stop here. | `ResourceNotActiveError` |
| Endpoint id exists. This lookup is not filtered by workspace. | `ResourceNotFoundError` |
| `endpoint.is_enabled` is true. This runs before the workspace ownership check. | `ResourceNotActiveError` |
| The endpoint's source belongs to this workspace. A source from another workspace is reported as not found. | `ResourceNotFoundError` |
| `source.status == "active"`. `draft` and `disabled` stop here. | `ResourceNotActiveError` |
| Auth row is active, or there is no auth row. | Inactive row: `ResourceNotActiveError`. No row: public API, `auth_type="none"`. |
| An active endpoint version exists. | `ResourceNotFoundError` |

The plan copies source name, base URL, method, path, timeout, auth type, auth config, `secret_ref`, and parameter specs. Timeout becomes `float(timeout_seconds)`.

A disabled endpoint that belongs to another workspace fails as disabled, because that check happens before the source workspace filter. The source filter is what stops a caller from executing another workspace's endpoint.

## 8. Authentication

| `auth_type` | Behavior |
|---|---|
| `none` | No API key. `secret_ref` must be null or empty. |
| `api_key` | `secret_ref` is required. Header name is `auth_config["header_name"]`, or `X-API-Key`. The secret is the header value. |
| `bearer` | `secret_ref` is required. Header is `Authorization`. The value is `Bearer ` plus the secret. |
| `basic`, `oauth2` | `UnsupportedAuthenticationError`. The database check allows these strings. This service does not implement them. |
| anything else | `UnsupportedAuthenticationError`. |

`APIConfig.name` is `source.name[:100]`, because the connector rejects a longer name. `default_headers` is always empty. Auth is passed as `api_key` and `api_key_header`, not as a normal default header. Connector validation failures become `APIConfigurationError` with a fixed message. A timeout outside the connector range, greater than 0 and at most 120 seconds, is one of those failures.

A runtime header parameter whose name matches the auth header, compared with `casefold`, is rejected. The caller cannot replace `Authorization` on a bearer source or the configured API-key header.

## 9. Parameter contract

Parameter names must be unique across locations. The same name in `path` and `query` is a `ParameterValidationError`. Unknown runtime names are rejected. A missing required value, including an explicit `None` and a null default, is rejected. An optional null value is omitted rather than sent.

Stored defaults are used only when the runtime mapping does not contain the name. A name that is present counts as provided in `request_metadata` even if the value is later omitted because it is null.

String values are stripped. If `validation_rules` contains `aliases`, `alias_map`, or `mappings`, a case-insensitive key is replaced by the mapped string. Then `auto_uppercase` or `uppercase` uppercases the string. These steps run only for strings, and they do not change the Python type. A numeric parameter still has to arrive as a number.

Type checks:

| `data_type` | Accepted value |
|---|---|
| `string` | `str` |
| `integer` | `int`, and not `bool` |
| `number` | `int` or `float`, and not `bool` |
| `boolean` | `bool` |
| `array` | `list` |
| `object` | `dict` |

`validation_rules` must be an object when it is present. Unknown rule keys are ignored. Applied keys:

| Rule | Effect |
|---|---|
| `enum` | Value must be in the list. Compared after alias and uppercase. |
| `minimum`, `maximum` | Compared for `int` and `float` only. |
| `min_length`, `max_length` | Compared for strings only. |

There is no pattern, format, or per-item array schema.

Path placeholders are `{name}` with a Python identifier shape. The set of placeholders must equal the set of parameters whose location is `path`. Each path value must be a scalar. It is inserted with `urllib.parse.quote(..., safe="")`, so spaces and slashes are percent-encoded. A brace left in the path after substitution is rejected.

Query objects are sent as compact JSON strings. Lists and scalars are passed through as their Python values. Header values must be scalars, the header name must be an HTTP token, and the value cannot contain CR or LF.

`json_body` is not one of these parameters. It is a separate argument. It is sent only as the connector JSON body. `POST`, `PUT`, and `PATCH` do not automatically invent a body.

## 10. Persisted outcome

`APIExecutionResult` is a frozen dataclass: `execution_id`, `status`, `data`, `http_status`, `error_code`, `error_message`, and `duration_ms`. `duration_ms` is reread from the execution row. `data` is returned only for a connector success. It is not reread from `raw_payloads`.

| Connector result | Stored status | Returned `error_code` | Payload |
|---|---|---|---|
| `status="success"` | `succeeded` | none | Saved. |
| error type `APITimeoutError` | `timeout` | `TIMEOUT` | Not saved. |
| any other `APIResult` error | `failed` | `error.type`, or `API_ERROR` | Not saved. |
| exception from `fetch` | `failed` | `INTERNAL_CONNECTOR_ERROR` | Not saved. |

The public error text is chosen by code, not copied from the exception:

| Code | Message |
|---|---|
| `APIHTTPError` | `External API returned HTTP {status}.` or a status-free sentence. |
| `APITimeoutError` | `The external API request timed out.` |
| `APIConnectionError` | `Could not connect to the external API.` |
| `APIResponseError` | `The external API returned an invalid or unsupported response.` |
| `APIRequestError` | `The configured API request is invalid.` |
| other | `The external API request failed.` |

The failed row stores `error_code` cut to 100 characters and `error_message` cut to 2000. The returned `error_code` for a normal connector error is the original `error.type`, before that cut. Timeout always returns `TIMEOUT`.

A success with `data is None` is stored as SQL `payload_text="null"` and `payload_json=NULL`, which satisfies the database check that exactly one representation is present. A dict or list is stored in `payload_json`. `content_type` comes from result metadata. `size_bytes` is the UTF-8 length of the canonical JSON, or of the four characters `null`. `checksum_sha256` is the SHA-256 of those same bytes. Canonical JSON uses `sort_keys=True`, compact separators, and `ensure_ascii=False`. The response body of an HTTP error is not available from the connector and is not stored.

## 11. Workspace tools

`load_workspace_tools(session, workspace_id, execution_service)` asks `EndpointRepository.list_available_by_workspace` for enabled endpoints on active sources. An endpoint with no active version is skipped. The first schema error aborts the whole load. The caller owns the session. This function does not commit.

`create_tool_from_endpoint` builds a `StructuredTool`:

- `name` is `operation_key`, unchanged.
- The description lists the operation, HTTP method, path, and each parameter's location, type, required flag, default, and a short hint for aliases, uppercase, and enum.
- The args model has one field per parameter. Required fields have no default. Optional fields default to `default_value`.
- `string`, `integer`, `number`, `boolean`, `array`, and `object` map to `str`, `int`, `float`, `bool`, `list`, and `dict`. Any other `data_type` raises `ToolSchemaBuildError`.
- A duplicate parameter name, or a parameter named `body`, raises `ToolSchemaBuildError`.
- `POST`, `PUT`, `PATCH`, or a non-empty `request_body_schema`, adds a `body` field. The body is required only when `request_body_schema` is set. Otherwise it defaults to `None`.

The tool function returns a JSON string. It does not raise the caught use-case errors.

| Failure | `error_code` | `retryable` | Message |
|---|---|---|---|
| `ParameterValidationError` | `PARAMETER_VALIDATION_ERROR` | `true` | `str(exc)` |
| `ResourceNotFoundError`, `ResourceNotActiveError` | `RESOURCE_UNAVAILABLE` | `false` | `str(exc)` |
| `SecretNotFoundError` or any other `ApplicationServiceError` | `CONFIGURATION_ERROR` | `false` | Fixed text. The secret name and connector details are not included. |
| execution `succeeded` | | | `{"status":"success","data": ...}` |
| execution `timeout` | result `error_code` | `true` | result `error_message` |
| other execution status | result `error_code` | `false` | result `error_message` |

Before `execute`, the tool emits `{"event":"tool_executing","tool": operation_key,"args": parameters}` when a LangGraph stream writer exists. `body` is removed from `args` first. If no writer exists, or the writer raises, the exception is ignored and the tool still runs.

`ValueError` and `TypeError` from `execute` are not caught.

## 12. Conversation memory

`ConversationMemoryService.get_session_history(session, workspace_id, session_id, max_recent_turns=5)` returns `(messages, older_summary)`.

A missing `session_id` returns `([], None)` and does not query. Otherwise it loads `agent_runs` for that workspace and session with `status="completed"`, ordered by `started_at`, then `id`. Failed, running, pending, and `blocked_by_guard` rows are excluded. The query uses `AgentRun.session_id`. The current Alembic head does not create that column. Section 10 of the database layer records that difference. This query fails on a database that has only been migrated to head.

When the completed list is longer than `max_recent_turns`, the older rows become one text block and the last `max_recent_turns` rows become messages. The block is not produced by an LLM. Each older line is `- User asked: {prompt} -> Answer: {response}`. The prompt is cut at 120 characters and the response at 140, with `...` added when cut. A missing `final_response` in that older block is the word `Completed`.

Each recent row becomes a `HumanMessage` with the full prompt. A `final_response` becomes the following `AIMessage`. A completed row with no final response contributes only the human message.

The service does not write runs, summaries, or messages. It does not filter by user.

## 13. OpenAPI / Postman Import, Dynamic Endpoint Rules, and Background Monitoring

Three additional services sit alongside execution and conversation memory:

- **`OpenAPIImportService` (`openapi_import_service.py`):** Accepts JSON or YAML content (or fetches from an `http://`/`https://` URL via `httpx`). Detects OpenAPI 3.x, Swagger 2.0, or Postman Collection v2.1 (converting Postman collections into a normalized OpenAPI structure), resolves local `#/` `$ref` pointers with cycle protection, merges `allOf` / `oneOf` / `anyOf` object schemas, extracts path/query/header parameters and auth schemes (`api_key`, `bearer`, `none`), and persists selected endpoints in one transaction.
- **`EndpointRuleService` (`endpoint_rule_service.py`):** Manages dynamic rules tied to a specific endpoint's active version via `APIFieldMapping` + `MetricDefinition`. Supports live path discovery (`discover_endpoint_paths`) by calling `APIExecutionService.execute` and flattening the returned JSON with `extract_json_paths`, dry-run validation (`dry_run_rule`), conditional filters (`when_path`, `when_equals`), unit conversion pairs (`source_unit`, `target_unit`), and optional monitoring metadata (`monitor_enabled`, `monitor_interval_seconds`, `monitor_parameters`).
- **`RuleMonitorService` (`rule_monitor_service.py`):** Runs an async background loop started by FastAPI's `lifespan`. On each tick, it checks rules with `monitor_enabled=True` whose interval has elapsed, invokes `APIExecutionService.execute` with the rule's `monitor_parameters`, evaluates the response with `DataGuardPipeline`, stores active alerts in memory (clearable via API), and writes audit events for triggered violations.

## 14. Boundaries

This package does not:

- choose a tool or run the graph;
- set `agent_run_id` on the execution it creates;
- write measurements, field mappings, audit events, or conversation rows;
- apply `retry_config` or `pagination_config`;
- implement `basic` or `oauth2`;
- hash passwords or encrypt `api_auth_configs.config`;
- hide a disabled endpoint that belongs to another workspace before reporting that it is disabled;
- keep a transaction open across the HTTP call;
- make conversation memory work on a database that lacks `agent_runs.session_id`.

The API routes construct `APIExecutionService`, call `load_workspace_tools`, and call `get_session_history`. That wiring is outside this package.

## 15. Testing status

Application unit tests do not open PostgreSQL and do not call a live API. They use fake sessions, fake secret providers, and a fake manager factory.

| Module | What it currently asserts |
|---|---|
| `test_application_execution_service.py` | Path substitution, query and header split, unknown parameters, missing path values, numeric minimum, placeholder mismatch, API-key and bearer headers, missing `secret_ref`, unsupported `basic` and `oauth2`, queued-then-running before HTTP, raw payload on success, HTTP failure without a body, JSON null stored as text, missing auth treated as public, timeout status, header injection, connector timeout range, duplicate names, auth-header override, and a non-JSON body rejected before a session opens. |
| `test_parameter_normalization.py` | Uppercase, alias replacement, and a string left unchanged when no rule applies. |
| `test_secret_provider.py` | Process environment, `.env` fallback, process override, missing and blank secrets, blank reference, and `env_file=None`. |
| `test_agent_tools.py` | Description and schema, body separated from parameters, duplicate names, unknown data type, reserved `body`, skip when no active version, empty workspace, retryable parameter errors, and secret names removed from configuration errors. |
| `test_conversation_service.py` | No session id, full messages under the window, and older runs reduced to a text summary. |
| `test_openapi_import_service.py` | OpenAPI 3.x, Swagger 2.0, Postman v2.1 parsing, `$ref` resolution, `allOf`/`oneOf`/`anyOf` merging, URL fetching, preview filtering, and persistence. |
| `test_endpoint_rule_service.py` | Dynamic rule creation, listing, deletion, dry-run validation, unit conversion config, conditional `when_path`/`when_equals` filters, and live path discovery. |
| `test_rule_monitor_service.py` | Background polling interval gating, alert capture and clearing, and manual check execution. |

`TESTING.md` in this folder lists the command and the branches these modules do not cover.
