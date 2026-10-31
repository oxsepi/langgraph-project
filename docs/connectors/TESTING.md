# Connectors Test Strategy

## Goals

Tests must verify connector behavior without requiring internet access, live credentials, or third-party API uptime.

## Test categories

- Configuration validation: names, URLs, timeouts, response-size limits, headers, and unsupported fields.
- Endpoint safety: host override attempts, base-path escape attempts, dot segments, query strings, fragments, and invalid characters.
- Request construction: default and per-request headers, parameters, API-key header behavior, and HTTP methods.
- Response handling: JSON object, array, and null; HTTP 204/205; invalid JSON; unsupported scalar JSON; non-2xx status; and response-size enforcement.
- Error handling: connection and timeout failures, sanitized messages, and expected versus unexpected exceptions.
- Result model: valid success/error payloads and rejection of contradictory states.
- Registry and manager: duplicate and unknown names, service caching, service selection, and cleanup.
- Service lifecycle: persistent client reuse, close behavior, and rejection of use after close.

## Isolation rules

Use `httpx.MockTransport` for HTTP behavior. Avoid mocks that do not implement the exact transport interface used by the production client. In particular, if the implementation uses `Client.stream()`, a test double that only configures `Client.request()` does not simulate the real code path.

Do not use `https://example.com` as a live test dependency. A test that unexpectedly attempts a real request is a test isolation defect.

## Commands

```powershell
# Full suite
uv run pytest

# Verbose output
uv run pytest -v

# Focused connector tests
uv run pytest test/test_connectors_unit.py -v
```

Use the actual test directory and module name from the repository. The project may use `test/` or `tests/`.

## Recorded verification

The user reported this full-suite result on 2026-10-31:

```text
37 passed in 4.30s
```

This result should be updated whenever the suite is rerun after subsequent changes.
