# Application Test Strategy

`APPLICATION.md` describes the use cases. This file describes which tests protect them and which command to run.

## Isolation rules

Application unit tests must not require PostgreSQL, `DATABASE_URL`, a live HTTP API, or a real secret in the process environment.

Execution tests supply `session_context` and `manager_factory`. Secret tests supply `environ` or a temporary `.env`. Tool tests pass a `MagicMock` execution service. Conversation tests pass a mock session whose `scalars()` returns in-memory `AgentRun` objects.

A test that opens `session_scope` or calls `APIManager` against a network is not part of this unit command.

## Unit modules

Run these from the repository root:

```powershell
uv run pytest src/langgraph_project/tests/test_application_execution_service.py src/langgraph_project/tests/test_parameter_normalization.py src/langgraph_project/tests/test_secret_provider.py src/langgraph_project/tests/test_agent_tools.py src/langgraph_project/tests/test_conversation_service.py -v
```

| Module | What it currently asserts |
|---|---|
| `src/langgraph_project/tests/test_application_execution_service.py` | Path, query, and header construction. Unknown parameters, missing required path values, numeric minimum, and placeholder mismatch. API-key header name, bearer `Authorization`, missing `secret_ref`, and rejection of `basic` and `oauth2`. The queued insert and `mark_running` happen before `fetch`. Success writes a raw payload. HTTP errors do not store a response body. JSON null uses `payload_text`. No auth row becomes a public API. Timeout is stored as `timeout`. Header CR/LF is rejected. A timeout above the connector maximum becomes `APIConfigurationError`. Duplicate names across locations are rejected. A runtime header cannot replace bearer auth. A non-JSON body raises `ParameterValidationError` before a session is opened. |
| `src/langgraph_project/tests/test_parameter_normalization.py` | `uppercase` rewrites a string. An alias map rewrites a case-insensitive key. A string without those rules is returned unchanged. |
| `src/langgraph_project/tests/test_secret_provider.py` | Process environment is read. It overrides `.env`. `.env` is used when the process value is absent. Missing and blank values raise `SecretNotFoundError`. A blank reference raises `ValueError`. `env_file=None` does not read a file. |
| `src/langgraph_project/tests/test_agent_tools.py` | The tool description and args schema include parameter rules. A POST tool sends `body` separately from parameters. Duplicate names, an unknown `data_type`, and a parameter named `body` raise `ToolSchemaBuildError`. Loading skips an endpoint with no active version and returns an empty list when the workspace has no endpoints. `ParameterValidationError` becomes retryable JSON. `SecretNotFoundError` becomes `CONFIGURATION_ERROR` and the variable name is absent from the JSON. |
| `src/langgraph_project/tests/test_conversation_service.py` | `session_id=None` returns no messages and no summary. Two completed runs under the window become four messages. Seven runs with `max_recent_turns=5` keep the last five as messages and put the first two in the summary text. |

Graph and API tests that mock `APIExecutionService` or `load_workspace_tools` are not part of this command.

## Behaviors these modules do not cover

The implementation includes the following. The unit modules above do not yet assert them:

- The disabled-endpoint check running before the workspace ownership check.
- `draft` and `disabled` sources, and an inactive auth row.
- `mark_running` or the result write failing after the queued row was committed, including a row left at `running`.
- `INTERNAL_CONNECTOR_ERROR` when `fetch` raises.
- Checksum and byte size of a successful payload.
- Enum, `min_length`, and `max_length` rules.
- Query objects encoded as JSON strings.
- `agent_run_id` remaining null. No test looks for a write of that column, and the service does not set it.
- Conversation history against PostgreSQL, where `session_id` is missing from the current Alembic head.
- A completed run with a null `final_response`.
- The `tool_executing` stream event.

Add those cases with fakes or a migrated database before describing them as covered by this command.
