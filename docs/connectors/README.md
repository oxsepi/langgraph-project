# Connectors Layer

`CONNECTORS.md` in this folder is the detailed description of the current package. This file is the short usage guide. `ARCHITECTURE.md` records the design choices, and `TESTING.md` records how the layer is tested.

## Purpose

The `connectors` package is the synchronous HTTP JSON boundary for one or more external APIs. It owns configuration validation, request execution, expected-error normalization, and HTTP client lifetime.

The package does not import LangGraph, database, or application modules. Callers above this package choose the API, supply an `APIConfig`, and interpret `APIResult`.

## Scope

Supported now:

- Synchronous requests through one persistent `httpx.Client` per API.
- JSON responses that are an object, an array, or `null`.
- HTTP `204` and `205`, which succeed with `data=None`.
- Per-API base URL, timeout, headers, query defaults, one optional API key, and a response-size limit.
- `APIResult` from `APIService` for success and for `APIClientError`.
- Lazy service reuse and explicit cleanup through `APIManager` or `APIService`.

Not in this package: asynchronous requests, retries, caching, rate limits, non-JSON bodies, domain schema validation, persistence, and workspace authorization.

## Package structure

| Module | Responsibility |
|---|---|
| `config.py` | Validate one API's configuration with `APIConfig`. |
| `exceptions.py` | Define `APIClientError` and its subclasses. |
| `http_client.py` | Execute HTTP requests, enforce endpoint and response constraints, and parse JSON. |
| `models.py` | Define `APIErrorDetail` and `APIResult`. |
| `registry.py` | Store configurations in memory. Defines `APIRegistryError`. It does not create clients. |
| `service.py` | Execute one API's requests and convert `APIClientError` into `APIResult`. |
| `manager.py` | Select a registered API, lazily create and reuse its service, and close owned services. |
| `__init__.py` | Export `APIConfig`, `APIRegistry`, `APIService`, `APIManager`, `APIResult`, and `APIErrorDetail`. |

`HTTPAPIClient`, the exception classes, and `APIRegistryError` stay importable from their modules. They are not part of `__all__`.

## Request flow

1. Application code creates an `APIConfig` for each trusted API source.
2. `APIRegistry` stores those configurations under unique names.
3. `APIManager.fetch()` looks up the requested configuration.
4. An unknown name raises `APIRegistryError` and does not create a service.
5. The manager creates one `APIService` for that API on first use and reuses it later, including after a failed request.
6. `APIService` delegates the HTTP call to its persistent `HTTPAPIClient`.
7. The client validates the relative endpoint, merges headers and query parameters, sends the request, checks status and size, and parses JSON.
8. `APIService` returns an `APIResult` for success and for `APIClientError`.
9. `close()` or the context manager closes the owned services and their clients.

`APIRegistryError`, `RuntimeError` from a closed manager or service, `ExceptionGroup` from cleanup, and JSON serialization failures are not wrapped in `APIResult`. Section 8 of `CONNECTORS.md` lists each case.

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

Use a real base URL and credentials from trusted application configuration. The domain above is a placeholder.

## Configuration reference

| Field | Meaning | Default / constraint |
|---|---|---|
| `name` | Registry key. | Required, stripped, 1–100 characters. |
| `base_url` | Absolute HTTP or HTTPS URL. | Required, at most 2048 characters. Stored without surrounding whitespace or trailing slashes. No credentials, query, fragment, dot-segment path, or invalid port. |
| `timeout` | Request timeout in seconds. | `10.0`; greater than 0 and at most 120. Captured when the HTTP client is constructed. |
| `max_response_bytes` | Maximum accepted response body. | `5_000_000`; greater than 0 and at most 100 MB. |
| `default_headers` | Headers sent on every request. | Empty dictionary. Names must be HTTP tokens. Values cannot contain CR or LF. |
| `default_params` | Query parameters sent on every request. | Empty dictionary of `str`, `int`, `float`, or `bool` values. |
| `api_key` | Optional secret. | `None`. Stored as `SecretStr`. |
| `api_key_header` | Header that carries the API key. | `Authorization`. Must be a valid header name. |

Unknown fields are rejected. `APIConfig` is not frozen. The registry stores the same object. Changing `default_headers` or `default_params` after registration affects the next request. Changing `timeout` does not change an HTTPX client that already exists.

## Endpoint and request rules

- `endpoint` must be a non-empty relative path.
- Absolute URLs, network-path references, query strings, fragments, backslashes, control characters, and dot segments are rejected. Percent-encoded dot segments are rejected too.
- Pass query values through `params`. Request values override `default_params` for the same key.
- Request headers override `default_headers`. The configured API key is added only when that header is still absent.
- The method is stripped and uppercased, then checked as an HTTP method token. The default is `GET`.
- `json_body` is sent as JSON. A value HTTPX cannot serialize propagates as an exception outside `APIClientError`.
- Redirect following is disabled.
- `trust_env=True`, so the process environment can supply proxy settings.
- The base URL must come from trusted application configuration.

```python
result = manager.fetch(
    "weather",
    "/forecast",
    method="GET",
    params={"city": "Ahvaz", "days": 3},
    headers={"X-Request-Source": "monitor"},
)
```

## Result contract

| Field | Meaning |
|---|---|
| `api_name` | Registered API name. |
| `endpoint` | Endpoint passed to the service. |
| `status` | `success` or `error`. |
| `data` | JSON object, array, or `None` on success. |
| `metadata` | Response details described below. |
| `error` | `APIErrorDetail` when `status` is `error`. |

Invariants: a success has no error detail; an error has an error detail and no `data`.

Success metadata contains `data_type` (`object`, `array`, or `null_or_empty`), `http_status`, and `content_type`. JSON `null` and HTTP 204/205 both use `data=None` and `data_type="null_or_empty"`. Use `http_status` to tell them apart.

An HTTP error result contains `http_status` only. Other `APIClientError` results contain `http_status` and `content_type`, which are `None` when no response was recorded.

## Error types

| Exception | Meaning |
|---|---|
| `APIClientError` | Base class for expected transport and response failures. Defined in `exceptions.py`. |
| `APIRequestError` | Invalid endpoint or method, or use of a closed `HTTPAPIClient`. |
| `APIConnectionError` | Connection failure. The message names the API and omits the HTTPX exception text. |
| `APITimeoutError` | Timeout. Subclass of `APIConnectionError`, with the same message restriction. |
| `APIHTTPError` | Non-2xx status. Exposes `status_code`. The message does not include the response body. |
| `APIResponseError` | Oversized, invalid, or unsupported response body. An invalid `Content-Length` is ignored; streamed bytes are still limited. |
| `APIRegistryError` | Duplicate or unknown API name. Defined in `registry.py`. Not an `APIClientError`. |
| `RuntimeError` | `APIManager` or `APIService` used after `close()`. |
| `ExceptionGroup` | One or more services failed inside `APIManager.close()`. |

`APIService` turns `APIClientError` into an error `APIResult` and leaves the client open. The other three rows propagate.

## Resource lifecycle

`APIManager` owns the services it creates. Each service owns one HTTP client. Do not create a new service for every request.

```python
with APIManager(registry) as manager:
    first = manager.fetch("weather", "/current")
    second = manager.fetch("weather", "/forecast")
```

Both calls reuse the same service and client. `close()` on the client, service, and manager is idempotent. A closed manager or service raises `RuntimeError` if used again. A closed HTTP client raises `APIRequestError`.

## Testing

Run the isolated connector tests from the repository root:

```powershell
uv run pytest src/langgraph_project/tests/test_http_client.py src/langgraph_project/tests/test_api_service.py src/langgraph_project/tests/test_api_registry.py src/langgraph_project/tests/test_api_manager.py -v
```

`TESTING.md` separates these unit modules from the live Open-Meteo test and the live scripts.
