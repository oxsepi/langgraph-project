# Connectors Layer

## 1. Overview

The `connectors` package provides the runtime integration layer for external HTTP JSON APIs.

Its main responsibility is to isolate HTTP communication details from the rest of the application. Higher-level components can request data through a consistent interface without directly managing HTTPX clients, request headers, URL construction, response-size limits, or connector-specific exceptions.

The current implementation provides:

- Validated API configuration.
- An in-memory registry of API configurations.
- HTTP request execution through HTTPX.
- JSON response parsing and basic response validation.
- A normalized result model.
- Error translation into connector-specific exceptions and result objects.
- Lazy creation, reuse, and cleanup of API services.

The package currently acts as a runtime connector. It does not directly load API definitions from PostgreSQL, manage workspace ownership, or provide an asynchronous request interface.

## 2. Package Structure

| File | Main responsibility |
|---|---|
| `config.py` | Defines and validates `APIConfig`. |
| `exceptions.py` | Defines the connector exception hierarchy. |
| `http_client.py` | Implements HTTP communication using HTTPX. |
| `models.py` | Defines normalized API result and error-detail models. |
| `registry.py` | Stores API configurations in memory. |
| `service.py` | Executes requests and converts outcomes into `APIResult`. |
| `manager.py` | Lazily creates, caches, and closes API services. |
| `__init__.py` | Exposes the package's public interface. |

## 3. Main Components

### 3.1 `APIConfig` — `config.py`

`APIConfig` is a Pydantic model containing the configuration required to connect to one HTTP JSON API.

Fields:

| Field | Type | Default / constraints | Purpose |
|---|---|---|---|
| `name` | `str` | 1–100 characters | Identifier used by the registry and manager. |
| `base_url` | `str` | 1–2048 characters | Absolute HTTP or HTTPS base URL. |
| `timeout` | `float` | `10.0`, greater than 0 and at most 120 | Request timeout in seconds. |
| `max_response_bytes` | `int` | `5,000,000`, greater than 0 and at most 100,000,000 | Maximum response body size. |
| `default_headers` | `dict[str, str]` | Empty dictionary | Headers applied to requests by default. |
| `default_params` | `dict[str, str \| int \| float \| bool]` | Empty dictionary | Query parameters applied by default. |
| `api_key` | `SecretStr \| None` | `None` | Optional API key. |
| `api_key_header` | `str` | `Authorization` | Header used to send the API key. |

Validation behavior:

- Extra configuration fields are rejected through `extra="forbid"`.
- The API name is stripped of surrounding whitespace and cannot be empty.
- The base URL must use HTTP or HTTPS and include a hostname.
- User credentials in the base URL are rejected.
- Query strings and fragments are not allowed in the base URL.
- Dot segments in the decoded base URL path are rejected.
- Invalid URL ports are rejected.
- Header names are checked against the HTTP token format.
- Header values containing carriage returns or line feeds are rejected.
- The stored `base_url` is stripped of surrounding whitespace and of trailing slashes. The value kept on the model can differ from the string that was passed in.
- `APIConfig` is not frozen. `default_headers` and `default_params` are read from the config object on each request. `HTTPAPIClient` copies `timeout` into the HTTPX client when the client is constructed, so a later change to `timeout` does not affect an existing client.

The API key is represented by Pydantic's `SecretStr`, reducing the risk of accidental disclosure in ordinary model representations.

### 3.2 Exception hierarchy — `exceptions.py`

The package defines a common base exception, `APIClientError`, and specialized exceptions:

| Exception | Meaning |
|---|---|
| `APIClientError` | Base class for expected connector failures. |
| `APIRequestError` | Invalid endpoint or request options, or use of a closed HTTP client. |
| `APIConnectionError` | The API could not be reached or a request failed. |
| `APIHTTPError` | The API returned a non-successful HTTP status. Stores `status_code`. |
| `APIResponseError` | The response is too large, invalid, or unsupported. |
| `APITimeoutError` | A request exceeded its configured timeout. Subclass of `APIConnectionError`. |

`APIService` catches `APIClientError` and converts it into an error `APIResult`. `APIHTTPError` is handled separately so its HTTP status can be placed in result metadata.

### 3.3 `HTTPAPIClient` — `http_client.py`

`HTTPAPIClient` is the low-level HTTP implementation.

It creates a persistent synchronous `httpx.Client` for one `APIConfig`. The client is configured with:

- The timeout from `APIConfig`.
- Redirect following disabled.
- Environment configuration enabled through `trust_env=True`.

It also tracks the most recent response status and content type through `last_status_code` and `last_content_type`.

#### URL construction: `_build_url()`

This method accepts a relative endpoint and combines it with the configured base URL.

It rejects:

- Empty or non-string endpoints.
- Absolute URLs and network-path references.
- Query strings and fragments in the endpoint.
- Backslashes and control characters.
- Dot segments such as `.` and `..`, including percent-encoded forms.

Query parameters must be passed through the `params` argument instead of being embedded in the endpoint string.

#### Header construction: `_build_headers()`

Header precedence is:

1. Start with `APIConfig.default_headers`.
2. Apply request-specific headers, overriding matching defaults.
3. Add the configured API key header only if that header is not already present.

The API key therefore does not overwrite a header explicitly supplied through the default or request-specific headers.

#### Request execution: `request_json()`

Signature:

```python
request_json(
    endpoint: str = "",
    method: str = "GET",
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    json_body: Any = None,
) -> dict[str, Any] | list[Any] | None
```

Execution sequence:

1. Reject use after the client has been closed.
2. Reset the last-response metadata.
3. Build and validate the request URL.
4. Uppercase and strip the HTTP method, then validate it as an HTTP method token. A non-string method is rejected.
5. Merge query parameters. Request-specific values override `default_params` entries that use the same key.
6. Build request headers.
7. Send the request using HTTPX streaming.
8. Record the response status and content type.
9. Reject non-2xx responses with `APIHTTPError`.
10. Return `None` for HTTP 204 or 205.
11. Check the declared content length when available.
12. Read the response incrementally and enforce `max_response_bytes`.
13. Parse the body as JSON.
14. Accept only JSON objects, arrays, or `null`.

The method returns parsed JSON data. It does not return the raw HTTP response.

An invalid `Content-Length` header is ignored. The streamed body is still capped at `max_response_bytes`.

Timeout and connection failures replace the HTTPX exception. The public message names the API only, and the original exception is not chained (`raise ... from None`). URLs or query values that may appear in HTTPX error text are not exposed. `APIHTTPError` messages contain the status code and do not include the response body.

A `json_body` that HTTPX cannot serialize is not an `APIClientError`. That failure propagates to the caller.

#### Resource lifecycle

`close()` closes the underlying HTTPX client and is safe to call more than once.

`HTTPAPIClient` also implements the context manager protocol, allowing deterministic cleanup with a `with` statement.

### 3.4 `APIResult` and `APIErrorDetail` — `models.py`

`APIResult` is the normalized result envelope returned by `APIService`.

Fields:

| Field | Type | Purpose |
|---|---|---|
| `api_name` | `str` | Name of the API configuration used. |
| `endpoint` | `str` | Requested endpoint. |
| `status` | `Literal["success", "error"]` | Operation outcome. |
| `data` | `dict \| list \| None` | Parsed response data on success. |
| `metadata` | `dict[str, Any]` | Additional response metadata. |
| `error` | `APIErrorDetail \| None` | Structured error information. |

`APIErrorDetail` contains:

- `type`: exception class name.
- `message`: human-readable error message.

Both models reject unexpected fields.

A model-level validator enforces the result contract:

- A successful result cannot contain error details.
- An error result must contain error details.
- An error result cannot contain response data.

### 3.5 `APIRegistry` — `registry.py`

`APIRegistry` is an in-memory store for `APIConfig` instances.

It does not create HTTP clients or execute requests.

Methods and properties:

| Member | Behavior |
|---|---|
| `__init__(configs=())` | Initializes the registry and registers supplied configurations. |
| `register(config)` | Adds a configuration; duplicate names raise `APIRegistryError`. |
| `get(name)` | Returns a configuration; unknown names raise `APIRegistryError`. |
| `contains(name)` | Checks whether a name is registered. |
| `names` | Returns registered names as a tuple. |

`APIRegistryError` is defined in `registry.py`. It is not a subclass of `APIClientError`, so `APIService` does not convert it into an `APIResult`.

The registry currently has no update, unregister, persistence, or workspace-aware lookup operation. The registered `APIConfig` object is stored by reference. Mutating that object after registration changes what later lookups return. An HTTP client that has already been constructed keeps the timeout it captured at construction time.

### 3.6 `APIService` — `service.py`

`APIService` combines an `APIConfig` with an `HTTPAPIClient` and exposes a higher-level `fetch()` method.

The client can be injected through the optional `client` argument. If no client is supplied, the service creates an `HTTPAPIClient` from its configuration.

`fetch()` forwards request options to `HTTPAPIClient.request_json()` and converts the outcome into an `APIResult`.

On success, metadata includes:

- `data_type`: `object`, `array`, or `null_or_empty`.
- `http_status`: last recorded HTTP status.
- `content_type`: last recorded content type, or `None` when the response has no `Content-Type` header.

On `APIHTTPError`, result metadata contains `http_status` only. The client still records `last_content_type`, but that value is not copied into the result.

On other `APIClientError` exceptions, metadata always includes `http_status` and `content_type`. Either value is `None` when the client has not recorded a response.

JSON `null` and HTTP 204 or 205 both produce `data=None` and `data_type="null_or_empty"`. Callers tell them apart with `metadata["http_status"]`.

The service does not catch exceptions outside the connector exception hierarchy. A `RuntimeError` from programming errors, and a `RuntimeError` raised because the service itself is already closed, both propagate. The closed-service error is raised before a request is sent and is not converted into an `APIResult`.

A failed request does not close the client. A manager that has cached the service keeps that service for the next call to the same API name.

`close()` closes the underlying client and is idempotent. The service also supports context-manager use. Entering a closed service as a context manager raises `RuntimeError`.

### 3.7 `APIManager` — `manager.py`

`APIManager` coordinates the registry and API services.

Its main responsibilities are lazy service creation, service reuse, and cleanup.

`_get_service(api_name)`:

1. Rejects use after the manager has been closed.
2. Retrieves the API configuration from the registry.
3. Checks whether a service for that API name already exists.
4. Creates and caches a service when one does not exist.
5. Returns the cached or newly created service.

`fetch()` obtains the service and delegates the request to `APIService.fetch()`.

`fetch()` for an unknown API name raises `APIRegistryError` from the registry. That exception is not converted into an `APIResult`, and no service is created.

`close()` attempts to close every cached service. It continues closing the remaining services if one close operation fails, clears the cache, and raises an `ExceptionGroup` containing the collected cleanup errors. `close()` is idempotent.

The manager accepts a `service_factory`, which makes service construction replaceable and easier to isolate in tests. An exception raised by the factory propagates from `fetch()`.

The manager also supports context-manager use. Calling `fetch()` on a closed manager, or entering a closed manager as a context manager, raises `RuntimeError`.

### 3.8 Public package interface — `__init__.py`

The package exports:

- `APIConfig`
- `APIManager`
- `APIErrorDetail`
- `APIResult`
- `APIRegistry`
- `APIService`

`HTTPAPIClient`, the exception classes, and `APIRegistryError` are not included in `__all__`. They remain importable from their defining modules, but they are not part of the package's declared public export list.

## 4. Component Relationships

The main runtime relationship is:

```text
APIManager
  ├── APIRegistry
  │     └── APIConfig
  │
  └── APIService (one cached service per API name)
        ├── APIConfig
        └── HTTPAPIClient
              ├── httpx.Client
              └── connector exceptions

APIService
  └── APIResult
        └── APIErrorDetail
```

Important design details:

- The registry owns configuration lookup, not HTTP client lifecycle.
- The manager owns the service cache and closes the services it created.
- Each service owns or receives one HTTP client.
- The HTTP client owns the persistent `httpx.Client`.
- The service translates expected connector exceptions into the normalized result model.
- The manager does not interpret response data; it delegates that responsibility to the service.

## 5. Request Data Flow

A typical request through `APIManager` follows this path:

```text
Caller
  |
  | fetch(api_name, endpoint, ...)
  v
APIManager
  |
  | registry.get(api_name)
  v
APIRegistry
  |
  | APIConfig
  v
APIManager
  |
  | create or reuse APIService
  v
APIService
  |
  | request_json(endpoint, method, params, headers, json_body)
  v
HTTPAPIClient
  |
  | HTTP request
  v
External API
  |
  | HTTP response
  v
HTTPAPIClient
  |
  | status checks, size limit, JSON parsing
  v
APIService
  |
  | normalize success or connector error
  v
APIResult
  |
  v
Caller
```

The caller receives an `APIResult` for successful requests and for `APIClientError` failures handled by `APIService`. These failures stay exceptions instead:

- `APIRegistryError` for a duplicate or unknown API name.
- `RuntimeError` when `APIManager` or `APIService` is used after `close()`.
- `ExceptionGroup` when one or more cached services fail during `APIManager.close()`.
- Serialization failures for `json_body`, and any other exception outside `APIClientError`.

## 6. Usage

### 6.1 Define an API configuration

```python
from langgraph_project.connectors import APIConfig

config = APIConfig(
    name="jsonplaceholder",
    base_url="https://jsonplaceholder.typicode.com",
    timeout=10,
    default_headers={
        "Accept": "application/json",
    },
)
```

### 6.2 Register the configuration and create a manager

```python
from langgraph_project.connectors import APIManager, APIRegistry

registry = APIRegistry([config])

with APIManager(registry) as manager:
    result = manager.fetch(
        api_name="jsonplaceholder",
        endpoint="/posts/1",
        method="GET",
    )

    if result.status == "success":
        print(result.data)
    else:
        print(result.error.type, result.error.message)
```

The manager creates the service on the first request for an API name and reuses it for later requests during the manager's lifetime.

### 6.3 Use `APIService` directly

For callers that do not need a manager or registry:

```python
from langgraph_project.connectors import APIConfig, APIService

config = APIConfig(
    name="jsonplaceholder",
    base_url="https://jsonplaceholder.typicode.com",
)

with APIService(config) as service:
    result = service.fetch("/posts/1")
```

### 6.4 Use `HTTPAPIClient` directly

Direct use is available when lower-level HTTP behavior is required:

```python
from langgraph_project.connectors.config import APIConfig
from langgraph_project.connectors.http_client import HTTPAPIClient

config = APIConfig(
    name="example",
    base_url="https://api.example.com",
)

with HTTPAPIClient(config) as client:
    data = client.request_json(
        endpoint="/records",
        method="GET",
        params={"limit": 10},
    )
```

Direct use bypasses `APIService` result normalization.

## 7. Technologies and Libraries

| Technology | Usage in this layer |
|---|---|
| Python | Package implementation and type annotations. |
| HTTPX | Synchronous HTTP client and streamed response handling. |
| Pydantic | Configuration validation, secret handling, and result models. |
| `urllib.parse` | URL parsing and percent-decoding during URL validation. |
| `json` | Parsing JSON response bodies. |
| `re` | Validation of HTTP method and header-name tokens. |
| `collections.abc` | Iterable type for registry initialization. |

## 8. Error Handling

The HTTP client raises connector-specific exceptions for expected failures:

- Invalid endpoint or method: `APIRequestError`.
- Timeout: `APITimeoutError`.
- Other HTTP request failures: `APIConnectionError`.
- Non-2xx HTTP status: `APIHTTPError`.
- Oversized or invalid JSON response: `APIResponseError`.

`APIService` converts these expected failures into `APIResult(status="error")`. A failed request does not close the client.

`APIHTTPError` metadata contains `http_status` only. The public message is `API returned HTTP {status_code}` and does not include the response body. Other `APIClientError` results always include `http_status` and `content_type` in metadata; the values are `None` when no response was recorded.

Timeout and connection messages name the API only. The HTTPX exception is discarded with `raise ... from None`.

The following are not converted into `APIResult`:

| Failure | Raised as | Where |
|---|---|---|
| Duplicate or unknown API name | `APIRegistryError` | `APIRegistry.register()` and `APIRegistry.get()`, including `APIManager.fetch()` for an unknown name |
| Use of a closed `APIManager` or `APIService` | `RuntimeError` | `fetch()` and `__enter__()` |
| Use of a closed `HTTPAPIClient` | `APIRequestError` | `request_json()` and `__enter__()`. `APIService` converts this one into an `APIResult` when the service itself is still open |
| Cleanup of one or more cached services fails | `ExceptionGroup` | `APIManager.close()` |
| `json_body` cannot be serialized | Exception from HTTPX, outside `APIClientError` | `HTTPAPIClient.request_json()` |

`APIManager.close()` is separate from request error handling. It still tries to close every cached service after one close operation fails.

## 9. Current Capabilities and Boundaries

### Implemented in the inspected code

- Synchronous HTTP requests.
- Configurable base URL, timeout, headers, query parameters, and API key.
- GET and other syntactically valid HTTP method tokens.
- JSON request bodies.
- Relative endpoint validation.
- Default and per-request header and parameter merging.
- Response-size limits.
- JSON object, array, and null response support.
- Standardized success and error results.
- In-memory API configuration registry.
- Lazy service creation and reuse.
- Explicit resource cleanup and context-manager support.
- Injectable service factory and injectable HTTP client.

### Not implemented in this package

- Loading or saving API configurations in PostgreSQL.
- Workspace ownership or workspace-scoped authorization.
- Registry update and removal operations.
- Asynchronous HTTP requests.
- Automatic retries or retry policies.
- Pagination handling.
- Non-JSON response processing.
- Streaming data delivery to callers.
- API-specific response schema validation beyond JSON type checks.
- Scheduling or periodic monitoring.
- Deterministic rule evaluation.
- Agent graph or LLM integration.

These capabilities may exist in other project layers, but they are not implemented by the files inspected in this package.

## 10. Design Considerations and Review Notes

The following points are observations from the current source code, not claims that the package is unusable.

### 10.1 Registry and persistence boundary

`APIRegistry` is currently in-memory and has no database integration. A higher-level component must load workspace-specific API configurations and construct the appropriate registry.

The workspace boundary must be enforced before a configuration is made available to a manager. The connector package itself does not know which user or workspace is making a request.

### 10.2 Service cache identity

`APIManager` caches services by `api_name`. This is suitable when one manager and its registry represent one isolated configuration scope.

If a manager is ever shared across workspaces, API names alone may not be a sufficient cache identity. The application must ensure that configurations from different workspaces cannot collide or be reused across tenants.

### 10.3 Configuration changes

The registry currently supports registration and lookup only. There is no update or unregister operation, and the manager does not replace a cached service when configuration changes.

`APIConfig` is stored by reference and is not frozen. Later edits to `default_headers` or `default_params` are visible on the next request. Those edits do not rebuild the HTTPX client, so `timeout` remains the value captured when the client was created.

A future configuration-update design should define how cached HTTP clients are replaced and closed.

### 10.4 Synchronous execution

The current implementation uses `httpx.Client`, not `httpx.AsyncClient`. This is a synchronous connector interface.

If it is called directly from an asynchronous FastAPI request handler, the blocking request can occupy the event-loop thread. The integration layer should decide whether to run it in a worker thread or introduce an asynchronous implementation.

### 10.5 Response handling

The implementation accepts JSON objects, arrays, and `null`. It does not validate the response `Content-Type` header.

HTTP 204 and 205 are treated as empty successful responses. Other empty response bodies are passed to JSON parsing and will result in `APIResponseError`.

Redirects are disabled, so 3xx responses are treated as non-successful HTTP responses.

### 10.6 Authentication scope

The current configuration supports one optional API key sent through a configurable header. It does not implement OAuth flows, token refresh, request signing, or multiple authentication schemes.

### 10.7 Retry and resilience policy

No retry, backoff, circuit breaker, or rate-limit handling is implemented in this package. These policies would need to be added here or provided by a higher-level component.

### 10.8 Testing status

Connector unit tests live under `src/langgraph_project/tests/`:

- `test_http_client.py` covers a successful JSON object, HTTP errors, invalid JSON, unsupported JSON scalars, and connection failures. HTTP behavior uses `httpx.MockTransport`.
- `test_api_service.py` covers result normalization, HTTP status metadata, request-option forwarding, timeout and invalid-JSON mapping, preservation of unexpected exceptions, and the rule that a failed request does not close the client.
- `test_api_registry.py` covers registration, lookup, duplicate names, and unknown names.
- `test_api_manager.py` covers service selection, request forwarding, unchanged `APIResult` values, and `APIRegistryError` for an unknown API.

`test_multiple_apis.py` calls the live Open-Meteo API and skips only when the result is a connection or timeout error. `test_http.py` and `test_live_llm_api.py` are live scripts. They are not part of the isolated connector unit suite.

The descriptions in this document come from the current source. The unit modules above do not yet cover every branch, including endpoint rejection, response-size limits, API-key header precedence, sanitized error text, and idempotent close. `TESTING.md` in this folder records the commands and that split.

## 11. Integration with Other Layers

Based on the inspected code, the package can be integrated by a higher-level application component that:

1. Retrieves API configuration for the current workspace.
2. Validates the user's access to that workspace and API.
3. Creates an `APIRegistry` from the available `APIConfig` objects.
4. Creates and manages an `APIManager`.
5. Calls `fetch()` for the selected API and endpoint.
6. Passes the resulting `APIResult` to the next processing component.

The exact integration points with the project's Database, Application, Processing, Graph, and Backend layers must be documented after inspecting those layers. They are not established by the `connectors` package alone.
