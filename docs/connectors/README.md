# Connectors Layer

## Purpose

The `connectors` package provides a reusable boundary between the application and external HTTP JSON APIs. It centralizes API configuration, request execution, error handling, result normalization, and HTTP resource ownership.

The package is independent of LangGraph. Graph nodes may use the connector manager later, but the connector layer does not import or depend on graph state, nodes, or builders.

## Scope

Supported in the current implementation:

- Synchronous HTTP requests through `httpx`.
- JSON response bodies containing an object, array, or `null`.
- HTTP `204` and `205` responses, which return `None`.
- Per-API base URL, timeout, headers, query defaults, optional API key, and response-size limit.
- Standardized `APIResult` values from `APIService`.
- Persistent clients and explicit cleanup through `APIService` or `APIManager`.

Not included in the current scope: asynchronous requests, automatic retries, caching, rate-limit scheduling, non-JSON response formats, API-specific domain schema validation, or automatic discovery of undocumented APIs.

## Package structure

| Module | Responsibility |
|---|---|
| `config.py` | Validate one API's configuration with `APIConfig`. |
| `exceptions.py` | Define expected connector exceptions. |
| `http_client.py` | Execute HTTP requests, enforce endpoint and response constraints, and parse JSON. |
| `models.py` | Define `APIErrorDetail` and the standardized `APIResult` envelope. |
| `registry.py` | Store and retrieve API configurations. It does not create clients. |
| `service.py` | Execute a request for one API and convert expected connector errors into `APIResult`. |
| `manager.py` | Select a registered API, lazily create and reuse its service, and close owned services. |
| `__init__.py` | Expose the public connector API. |

## Request flow

1. Application code creates an `APIConfig` for each trusted API source.
2. `APIRegistry` stores the configurations under unique names.
3. `APIManager.fetch()` looks up the requested configuration.
4. The manager creates one `APIService` for that API on first use and reuses it on later calls.
5. `APIService` delegates the HTTP operation to its persistent `HTTPAPIClient`.
6. The HTTP client validates the relative endpoint, merges default and request-specific headers and parameters, sends the request, checks the HTTP status and response size, and parses JSON.
7. `APIService` returns a standardized `APIResult` for success or expected connector failures.
8. The manager closes all services and their clients when `close()` is called or its context manager exits.

## Quick start

```python
from langgraph_project.connectors import APIConfig, APIManager, APIRegistry

weather_config = APIConfig(
    name="weather",
    base_url="https://api.example.com/v1",
    timeout=10.0,
    default_headers={"Accept": "application/json"},
    default_params={},
)

registry = APIRegistry([weather_config])

with APIManager(registry) as manager:
    result = manager.fetch(
        "weather",
        "/current",
        params={"city": "Ahvaz"},
    )

    if result.status == "success":
        print(result.data)
    else:
        print(result.error.type, result.error.message)
```

Use real API base URLs and credentials from trusted application configuration. The example domain above is a placeholder and is not a working API endpoint.

## Configuration reference

`APIConfig` represents one API source.

| Field | Meaning | Default / constraint |
|---|---|---|
| `name` | Unique registry key for this API. | Required, non-empty, maximum 100 characters. |
| `base_url` | Trusted absolute HTTP or HTTPS base URL. | Required; no embedded credentials, query, or fragment. |
| `timeout` | HTTP request timeout in seconds. | `10.0`; greater than 0 and at most 120. |
| `max_response_bytes` | Maximum response body size accepted by the client. | `5_000_000` bytes; greater than 0 and at most 100 MB. |
| `default_headers` | Headers applied to every request for this API. | Empty dictionary. |
| `default_params` | Query parameters applied to every request. | Empty dictionary. |
| `api_key` | Optional secret value. | `None`. |
| `api_key_header` | Header name used for the API key. | `Authorization`. |

Unknown configuration fields are rejected. The API key is represented by Pydantic `SecretStr`; do not print or log its underlying value.

## Endpoint and request rules

- `endpoint` must be a relative path belonging to the configured API.
- Absolute URLs and authority overrides are rejected.
- Query strings and fragments are not accepted in `endpoint`; pass query values through `params`.
- Dot-segment path traversal and backslashes are rejected.
- Redirect following is disabled in the HTTP client.
- Request-specific headers and parameters are merged over the configured defaults.
- A caller-provided value for the API-key header takes precedence over the configured key.
- The configured base URL must come from trusted application configuration. Do not let an LLM or untrusted API response choose or replace it.

Example:

```python
result = manager.fetch(
    "weather",
    "/forecast",
    params={"city": "Ahvaz", "days": 3},
    headers={"X-Request-Source": "monitor"},
)
```

## Result contract

`APIService.fetch()` returns an `APIResult`.

| Field | Meaning |
|---|---|
| `api_name` | Registered API name. |
| `endpoint` | Relative endpoint passed to the service. |
| `status` | `success` or `error`. |
| `data` | JSON object, array, or `null` on success. |
| `metadata` | Additional metadata, including response data type and HTTP status where available. |
| `error` | `APIErrorDetail` on an expected failure. |

The model enforces these invariants:

- A successful result cannot contain error details.
- An error result must contain error details.
- An error result cannot contain response data.

The service converts expected connector exceptions to error results. Unexpected programming errors are not silently converted and should remain visible to tests and developers.

## Error types

| Exception | Meaning |
|---|---|
| `APIClientError` | Base class for expected connector failures. |
| `APIRequestError` | Invalid endpoint, method, or use of a closed client. |
| `APIConnectionError` | Connection failure or timeout. |
| `APIHTTPError` | Non-2xx HTTP status; exposes `status_code`. |
| `APIResponseError` | Oversized, invalid, or unsupported response body. |
| `APIRegistryError` | Duplicate or unknown API configuration name. |

HTTP errors do not include response bodies in their public messages. Connection errors avoid including raw request exception text, because URLs can contain sensitive values.

## Resource lifecycle

`APIManager` owns the services it creates. Each service owns one persistent HTTP client. Do not create a new service for every request and do not close the client after each request.

Preferred pattern:

```python
with APIManager(registry) as manager:
    first = manager.fetch("weather", "/current")
    second = manager.fetch("weather", "/forecast")
```

The same service and HTTP client are reused for both requests to `weather`. Leaving the context closes the owned services. Explicit cleanup is also supported:

```python
manager = APIManager(registry)
try:
    result = manager.fetch("weather", "/current")
finally:
    manager.close()
```

`close()` is idempotent. A closed manager or service must not be reused.

## Integration boundary

The connector layer is intended to be called by higher-level application code or, in a later integration stage, by LangGraph nodes. The intended dependency direction is:

`Graph / application layer -> APIManager -> APIService -> HTTPAPIClient`

`APIRegistry` supplies configuration to the manager. The connector package must not import graph modules. Keep graph state, node policy, agent reasoning, data transformations, and domain-specific calculations outside this package.

## Testing

Run the complete project test suite from the repository root:

```powershell
uv run pytest
```

Run focused connector tests when needed:

```powershell
uv run pytest test/test_connectors_unit.py -v
```

Adjust the focused test path to match the repository's actual test directory. The tests should use `httpx.MockTransport` or equivalent isolated fakes. Unit tests must not depend on live third-party APIs or the availability of the internet.

The current project test run reported by the developer was `37 passed in 4.30s` on 2026-10-31. This is a recorded run, not a guarantee that future code changes remain green. Re-run the suite before every commit that changes code or tests.

## Known limitations and future work

The current connector is a synchronous JSON-over-HTTP layer. Consider the following only when project requirements justify them:

- asynchronous client support;
- bounded retry and backoff policy for selected transient failures;
- rate-limit handling;
- caching;
- API-specific response schema validation;
- non-JSON formats;
- observability and structured request metrics.

Do not add these features speculatively. In particular, retry behavior must be designed with HTTP method semantics and API idempotency in mind.
