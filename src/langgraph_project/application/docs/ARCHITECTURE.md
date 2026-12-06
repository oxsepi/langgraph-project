# Application Architecture Decision Record

## Status

This record describes the application package as it is implemented. `APPLICATION.md` is the behavioral reference. This document does not specify graph nodes, HTTP transport, or database DDL.

## Context

Endpoint method, path, parameters, and credentials live in PostgreSQL. The connector can call one configured HTTP API, but it does not know workspaces or parameter contracts. The agent needs those endpoints as tools, and a later turn needs the previous completed prompts without sending the entire history.

A remote call can be slow. The execution row has to exist before that call, and the database transaction should not stay open while the socket waits.

## Decision

`APIExecutionService` is the use case. It loads a plan, validates parameters, resolves one secret, builds one `APIConfig`, and calls `APIManager`. Each database phase uses its own `session_scope`. The HTTP call sits between the committed `running` update and the result update.

Failures that mean the call should not start are exceptions. They leave no execution row. Failures from the connector after the row exists are stored as `succeeded`, `failed`, or `timeout` and returned as `APIExecutionResult`.

Secrets are variable names in `secret_ref`. `EnvSecretProvider` resolves them to `SecretStr`. Only `none`, `api_key`, and `bearer` are implemented. `basic` and `oauth2` remain valid database values and raise `UnsupportedAuthenticationError`.

`load_workspace_tools` is a projection of the same endpoint data into LangChain tools. The tool calls the same execution service. It catches use-case errors and returns JSON so the model sees a tool result instead of a traceback. Secret failures are replaced with a fixed configuration message.

`ConversationMemoryService` is a read model over completed `agent_runs`. Older turns are truncated text, not a second model call.

## Rationale

- The connector stays free of workspace and parameter rules. This layer is the place that knows both the stored contract and the connector's `APIConfig`.
- Separate sessions keep the pool free during network time. The queued row is already committed if the process stops mid-call. The cost is that a later persist failure can leave the row at `running`.
- Raising before insert keeps validation and auth mistakes out of the execution history. The tool layer can still turn those raises into a retryable or final JSON error.
- `SecretStr` plus a fixed configuration message keeps the secret value, and at the tool boundary the variable name, out of the model-visible payload.
- Bearer is implemented as an API key whose value is already `Bearer <secret>`, because the connector has one header-shaped credential, not an auth-scheme object.
- Path values are fully percent-encoded so a parameter cannot add path segments.
- Header names that match the auth header are rejected so a model-supplied parameter cannot replace the credential.
- Request metadata records parameter names, not values. Error text stored on the row is chosen from the error code, not from the connector exception, because that text can contain URLs.
- Tool schemas are built from stored parameters so a new endpoint does not require a Python function. Endpoints without an active version are skipped. A broken parameter definition stops the whole load rather than publishing a partial schema.
- Conversation history uses completed runs only. A rolling LLM summary is not part of this package. Truncation at 120 and 140 characters keeps the older block bounded.

## Call flow

```text
workspace_id + endpoint_id + parameters
        |
        v
APIExecutionService
        |
        +-- session: workspace, source, version, parameters
        |
        +-- validate parameters and resolve secret
        |
        +-- session: insert queued execution
        +-- session: mark running
        |
        +-- APIRegistry -> APIManager.fetch
        |
        +-- session: succeeded / failed / timeout
        |            and raw payload on success
        v
APIExecutionResult
```

Tool loading is a separate read of the same tables:

```text
EndpointRepository.list_available_by_workspace
        |
        +-- skip when no active version
        +-- StructuredTool(name=operation_key)
        |
        v
tool call -> APIExecutionService.execute -> JSON string
```

## Boundaries

This package does not:

- select a tool or append graph messages;
- link the execution to an `agent_run`;
- map response fields into measurements;
- run retries from `retry_config`;
- authenticate the user who invoked the use case;
- create `agent_runs.session_id` in PostgreSQL.

The disabled-endpoint check currently happens before the source is matched to the workspace. Ownership is still enforced before any HTTP call. A disabled foreign endpoint is reported as disabled rather than as not found.

## Security controls in scope

- Secrets are loaded through `SecretStr`. Tool JSON for secret and configuration failures does not include the provider message.
- Execution metadata omits parameter values, bodies, and URLs.
- Persisted connector errors use a fixed sentence per error type.
- Unexpected connector exceptions are stored as `INTERNAL_CONNECTOR_ERROR` without the exception text.
- Path parameters are percent-encoded with `safe=""`.
- Header values cannot contain CR or LF, and they cannot reuse the auth header name.
- `none` cannot carry a `secret_ref`. `api_key` and `bearer` cannot omit one.
- A source that is not in the workspace cannot be called.

These controls do not replace workspace membership checks in the API layer. `execute` trusts the `workspace_id` it is given.

## Alternatives deferred

- One session around the HTTP call: rejected. It would hold a connection for the remote timeout.
- Implementing `basic` and `oauth2` inside the connector call: deferred. The service fails those modes explicitly.
- Writing `agent_run_id` from this service: not implemented. The column stays null unless another caller sets it.
- LLM summarization of old turns: deferred. The current summary is string truncation.
- Hiding disabled endpoints that belong to another workspace: not the current order. The ownership check still blocks execution.
- A repository for conversation runs: not added. This service queries `AgentRun` directly.

## Consequences

Callers must treat exceptions and `APIExecutionResult` as different outcomes. Only the second one has an `execution_id`.

Direct callers of `execute` see `SecretNotFoundError` and `ApplicationServiceError`. Tool callers see JSON. The two boundaries are intentional.

Conversation history depends on `session_id` existing in the database. Until a migration adds that column, `get_session_history` cannot run against a head-migrated PostgreSQL schema.

`running` rows can outlive a failed result write. Callers that list executions need to understand that state is not only a finished call.
