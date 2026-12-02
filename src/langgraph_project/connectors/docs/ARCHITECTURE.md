# Connectors Architecture Decision Record

## Status

This record describes the connector package as it is implemented. `CONNECTORS.md` is the behavioral reference. This document does not specify database, application, graph, or processing behavior.

## Context

The project calls multiple external HTTP JSON APIs. Those APIs differ in base URL, authentication header, default parameters, and failure mode. URL construction, response limits, and transport errors need one place to live, separate from agent decisions and from stored workspace configuration.

## Decision

The connector layer splits six responsibilities:

1. `APIConfig` validates one trusted API source.
2. `APIRegistry` stores configurations by unique name and raises `APIRegistryError` for duplicates or unknown names. It does not create clients.
3. `HTTPAPIClient` performs synchronous HTTP and JSON validation for one configuration.
4. `APIService` maps `APIClientError` into `APIResult` and leaves every other exception untouched.
5. `APIManager` selects a service by API name, caches one service per name, and owns cleanup.
6. `APIResult` and `APIErrorDetail` are the success and expected-error contract.

`APIRegistryError` lives in `registry.py` and is not an `APIClientError`. Closed managers and services raise `RuntimeError`. Cleanup failures from `APIManager.close()` raise `ExceptionGroup`.

## Rationale

- Configuration and network clients have different lifetimes. The registry stores configuration only.
- One persistent client per API avoids opening a client on every call. A failed request does not close that client, so the manager can reuse the cached service.
- The service cache key is `api_name`. That key is safe when one manager and its registry represent one configuration scope.
- Endpoint checks stop a caller-supplied path from replacing the configured host or leaving the configured base path. Redirects stay disabled.
- Response-size limits bound memory for large bodies. An unparsable `Content-Length` does not disable the streamed byte limit.
- Transport error text from HTTPX can contain URLs and query values. Timeout and connection errors therefore publish only the API name and drop the original exception with `raise ... from None`. HTTP error messages omit the response body.
- `APIConfig` is not frozen and is stored by reference. Header and query edits are read on the next request. Timeout is fixed when the HTTPX client is constructed, so a configuration change does not silently rebuild a live client.
- The public package export is the caller-facing set: `APIConfig`, `APIRegistry`, `APIService`, `APIManager`, `APIResult`, and `APIErrorDetail`. The HTTP client and exception types remain module-level imports.

## Data flow

```text
APIConfig instances
       |
       v
  APIRegistry
       |
       v
   APIManager -------- owns / closes --------+
       |                                     |
       v                                     |
   APIService (one per API name)             |
       |                                     |
       v                                     |
 HTTPAPIClient ------------------------------+
       |
       v
External HTTP JSON API
       |
       v
APIResult, or a propagated exception
```

`APIResult` is the outcome for success and for `APIClientError`. Lookup failures, use after close, cleanup failures, and JSON serialization failures leave this flow as exceptions.

## Boundaries

This package does not:

- choose which API to call;
- load or save configuration in PostgreSQL;
- decide which workspace or user may use a configuration;
- build LangGraph state, nodes, or prompts;
- merge results from different APIs;
- validate domain-specific business rules;
- evaluate deterministic monitoring rules.

Those belong to the layers that call this package. The connector package does not import them.

## Security controls in scope

- Base URLs must be absolute HTTP or HTTPS URLs, without user credentials, query strings, fragments, dot-segment paths, or invalid ports.
- Stored base URLs have surrounding whitespace and trailing slashes removed.
- Endpoints must be relative paths and cannot override the host.
- Dot segments, including percent-encoded forms, plus backslashes, query strings, and fragments, are rejected in endpoints.
- Redirect following is disabled, so a 3xx status becomes `APIHTTPError`.
- Response bodies are size-limited while they are streamed.
- API keys use `SecretStr`.
- Connection and timeout messages do not include raw HTTPX exception text. HTTP error messages do not include response bodies.
- The HTTPX client is created with `trust_env=True`, so proxy variables in the process environment apply.

These controls sit inside the package. TLS verification, secret storage, outbound network policy, and dependency updates remain deployment controls.

## Lifecycle decision

`APIManager` creates one `APIService` the first time an API name is fetched and keeps it after both success and expected failure. Each service owns its HTTP client. `close()` on the client, service, and manager is idempotent. The context manager is the preferred way to own a manager. A closed manager or service raises `RuntimeError` if entered or used again.

## Alternatives deferred

- One global HTTP client for every provider: deferred because timeout, headers, and cleanup are easier to isolate per source.
- A new client per request: rejected because it allocates transport resources on every call and prevents connection reuse.
- Async transport: deferred. The current client is `httpx.Client`. A caller on an async event loop has to keep this blocking call off that loop or add an async implementation later.
- Automatic retries and caching: deferred until idempotency and freshness rules exist.
- Replacing a cached client when configuration changes: deferred. There is no update or unregister operation on the registry.

## Consequences

Callers must close the manager. They must treat `APIRegistryError`, `RuntimeError`, and `ExceptionGroup` as exceptions rather than as `APIResult`. API-specific response schemas stay outside this package. Sharing one manager across workspaces is unsafe, because the service cache and registry are keyed only by API name.
