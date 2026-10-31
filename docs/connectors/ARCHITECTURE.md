# Connectors Architecture Decision Record

## Status

Implemented for the current connector layer. This document describes the existing responsibility split; it does not authorize changes to the LangGraph layer.

## Context

The project needs a reusable way to obtain data from multiple external APIs. API providers can have different base URLs, authentication headers, default parameters, response structures, and failure modes. API-specific parsing and domain calculations must not be mixed into the low-level HTTP transport.

## Decision

The connector layer uses six main responsibilities:

1. `APIConfig` describes and validates one trusted API source.
2. `APIRegistry` stores API configurations by unique name.
3. `HTTPAPIClient` performs HTTP transport and JSON response validation for one configured source.
4. `APIService` exposes request execution and maps expected connector exceptions into a consistent result model.
5. `APIManager` selects the service by API name, caches one service per source, and owns service cleanup.
6. `APIResult` and `APIErrorDetail` define the result contract returned to callers.

## Rationale

- Configuration and runtime resources have different lifecycles. The registry therefore stores configurations only.
- HTTP transport is isolated from result normalization and from LangGraph.
- One persistent client per API avoids creating and closing a network client for every request.
- The manager centralizes service selection and cleanup.
- A standardized result envelope allows higher layers to handle multiple API sources without depending on provider-specific transport exceptions.
- Endpoint validation prevents a caller-supplied endpoint from replacing the configured host or escaping the configured base path.
- Response-size limits bound memory use for unexpectedly large responses.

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
   APIService (one per API)                  |
       |                                     |
       v                                     |
 HTTPAPIClient ------------------------------+
       |
       v
External HTTP JSON API
       |
       v
APIResult (success or expected error)
```

## Boundaries

The connector package is not responsible for:

- deciding which API should be called based on agent reasoning;
- constructing LangGraph state or nodes;
- merging data from different APIs;
- validating domain-specific business rules;
- deciding drilling thresholds or safety limits;
- controlling physical equipment.

These responsibilities belong to later application, graph, or domain-specific layers and require their own requirements and tests.

## Security controls in scope

- Base URLs must be absolute HTTP or HTTPS URLs.
- Base URLs cannot contain user credentials, query strings, or fragments.
- Endpoint values must be relative paths and cannot override the host.
- Dot segments, backslashes, query strings, and fragments are rejected in endpoint values.
- Redirect following is disabled.
- Response bodies are size-limited.
- API keys use `SecretStr` and are not included in normal error messages.
- Raw HTTP request exception strings are not exposed in connection error messages.

These controls reduce specific risks. They do not replace deployment-level controls such as TLS verification, secret storage, outbound network policy, host allowlists, logging review, and dependency updates.

## Lifecycle decision

`APIManager` lazily creates one `APIService` for each registered API on first use. The manager owns these services. Each service owns its HTTP client. The manager closes every created service when it is closed. A context manager is the preferred usage pattern.

## Alternatives deferred

- A single global HTTP client for all providers: deferred because API-specific timeout, headers, and lifecycle settings are easier to isolate per source.
- A new client per request: rejected because it repeatedly allocates transport resources and prevents connection reuse.
- Async transport: deferred until concurrency requirements justify the additional lifecycle and testing complexity.
- Automatic retries and caching: deferred until API semantics, idempotency, and freshness requirements are defined.

## Consequences

The current implementation is intentionally synchronous and JSON-focused. Callers must close the manager. API-specific response schemas remain the responsibility of higher layers until concrete provider contracts are available.
