# Connectors Test Strategy

`CONNECTORS.md` describes the runtime behavior. This file describes which tests protect that behavior and which commands to run.

## Isolation rules

Unit tests must not require internet access, live credentials, or a third-party API.

HTTP behavior goes through `httpx.MockTransport` on the real `httpx.Client`. A double that only stubs `Client.request()` does not exercise `HTTPAPIClient`, because the implementation sends the request with `Client.stream()`.

A test that reaches a real host is a live test, not a unit test. Do not treat `https://example.com` inside `APIConfig` as a network call when the client uses `MockTransport`. That host string is only configuration.

## Unit modules

Run these from the repository root:

```powershell
uv run pytest src/langgraph_project/tests/test_http_client.py src/langgraph_project/tests/test_api_service.py src/langgraph_project/tests/test_api_registry.py src/langgraph_project/tests/test_api_manager.py -v
```

| Module | What it currently asserts |
|---|---|
| `src/langgraph_project/tests/test_http_client.py` | JSON object success, HTTP 500 as `APIHTTPError` with `status_code`, invalid JSON, a JSON scalar rejected as `APIResponseError`, and `httpx.ConnectError` mapped to `APIConnectionError`. Uses `MockTransport`. |
| `src/langgraph_project/tests/test_api_service.py` | Success for a JSON object and array, `APIClientError` mapped to `APIResult`, HTTP status preserved on `APIHTTPError`, request options forwarded to the client, client left open after a failed request, unexpected `RuntimeError` not swallowed, timeout and invalid JSON mapped through the real HTTP client, client closed when the service closes, and success metadata containing `http_status` and `content_type`. |
| `src/langgraph_project/tests/test_api_registry.py` | Register, get, several APIs, duplicate names on `register()` and in the constructor, unknown names, `contains()`, and an empty registry. |
| `src/langgraph_project/tests/test_api_manager.py` | The service factory receives the selected `APIConfig`, request options are forwarded, the requested API is selected, an unknown name raises `APIRegistryError` before a service is created, and the service's `APIResult` is returned unchanged. |

There is no `test/test_connectors_unit.py` module.

## Live calls

These are outside the unit command above:

| File | Behavior |
|---|---|
| `src/langgraph_project/tests/test_multiple_apis.py` | `test_open_meteo_weather_api` calls `https://api.open-meteo.com`. It skips only when the connector result is `APIConnectionError` or `APITimeoutError`. Pytest collects this test as part of the full suite. |
| `src/langgraph_project/tests/test_http.py` | Manual script for JSONPlaceholder. It runs under `if __name__ == "__main__"` and is not a unit test. |
| `src/langgraph_project/tests/test_live_llm_api.py` | Manual live script. It is not part of the connector unit suite. |

## Behaviors the unit modules do not cover yet

The implementation includes the following. The four unit modules do not yet assert them:

- Rejected endpoints: absolute URLs, dot segments, query strings, fragments, and backslashes.
- `APIConfig` validation for names, URLs, timeouts, response-size bounds, and header values.
- Response-size enforcement and an invalid `Content-Length`.
- HTTP 204 and 205.
- API-key header precedence.
- Sanitized timeout and connection messages, including the dropped HTTPX exception.
- Idempotent `close()`, and `RuntimeError` after closing a manager or service.
- `ExceptionGroup` when one cached service fails to close.

Add coverage for those paths in the unit modules, still with `MockTransport` or direct model checks, before describing them as tested.
