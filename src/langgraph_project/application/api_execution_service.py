from __future__ import annotations

import base64
import hashlib
import json
import re
import time
import uuid
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping
from urllib.parse import quote

from pydantic import SecretStr, ValidationError
from sqlalchemy.orm import Session

from langgraph_project.application.exceptions import (
    APIConfigurationError,
    AuthenticationConfigurationError,
    ParameterValidationError,
    ResourceNotActiveError,
    ResourceNotFoundError,
    UnsupportedAuthenticationError,
)
from langgraph_project.application.oauth2_token_manager import (
    OAuth2TokenManager,
    default_oauth2_token_manager,
)
from langgraph_project.application.secrets import EnvSecretProvider, SecretProvider
from langgraph_project.connectors.config import APIConfig
from langgraph_project.connectors.manager import APIManager
from langgraph_project.connectors.models import APIResult
from langgraph_project.connectors.registry import APIRegistry
from langgraph_project.database.models.raw_payload import RawPayload
from langgraph_project.database.models.workspace import Workspace
from langgraph_project.database.repositories.api_source_repository import APISourceRepository
from langgraph_project.database.repositories.endpoint_repository import EndpointRepository
from langgraph_project.database.repositories.execution_repository import ExecutionRepository


@dataclass(frozen=True, slots=True)
class APIExecutionResult:
    execution_id: uuid.UUID
    status: str
    data: dict[str, Any] | list[Any] | None = None
    http_status: int | None = None
    error_code: str | None = None
    error_message: str | None = None
    duration_ms: int | None = None


@dataclass(frozen=True, slots=True)
class _ParameterSpec:
    name: str
    location: str
    data_type: str
    is_required: bool
    default_value: Any
    validation_rules: dict[str, Any] | None


@dataclass(frozen=True, slots=True)
class _RetryPolicy:
    max_retries: int = 0
    backoff_seconds: float = 0.5
    backoff_factor: float = 2.0
    retry_statuses: frozenset[int] = frozenset({429, 500, 502, 503, 504})
    retry_on_timeout: bool = True
    retry_on_connection_error: bool = True


_DEFAULT_RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
_MAX_ALLOWED_RETRIES = 5
_MAX_BACKOFF_SECONDS = 10.0


def _parse_retry_policy(raw: Mapping[str, Any] | None) -> _RetryPolicy:
    if not isinstance(raw, Mapping) or not raw:
        return _RetryPolicy()

    raw_max = raw.get("max_retries", 0)
    try:
        max_retries = int(raw_max)
    except (TypeError, ValueError):
        max_retries = 0
    max_retries = max(0, min(max_retries, _MAX_ALLOWED_RETRIES))

    raw_backoff = raw.get("backoff_seconds", 0.5)
    try:
        backoff_seconds = float(raw_backoff)
    except (TypeError, ValueError):
        backoff_seconds = 0.5
    backoff_seconds = max(0.0, min(backoff_seconds, _MAX_BACKOFF_SECONDS))

    raw_factor = raw.get("backoff_factor", 2.0)
    try:
        backoff_factor = float(raw_factor)
    except (TypeError, ValueError):
        backoff_factor = 2.0
    backoff_factor = max(1.0, min(backoff_factor, 4.0))

    raw_statuses = raw.get("retry_statuses")
    if isinstance(raw_statuses, (list, tuple, set)):
        parsed_statuses: set[int] = set()
        for code in raw_statuses:
            if isinstance(code, int) and not isinstance(code, bool):
                parsed_statuses.add(code)
        retry_statuses = frozenset(parsed_statuses) if parsed_statuses else _DEFAULT_RETRY_STATUSES
    else:
        retry_statuses = _DEFAULT_RETRY_STATUSES

    retry_on_timeout = bool(raw.get("retry_on_timeout", True))
    retry_on_connection_error = bool(raw.get("retry_on_connection_error", True))

    return _RetryPolicy(
        max_retries=max_retries,
        backoff_seconds=backoff_seconds,
        backoff_factor=backoff_factor,
        retry_statuses=retry_statuses,
        retry_on_timeout=retry_on_timeout,
        retry_on_connection_error=retry_on_connection_error,
    )


def _is_retryable_result(result: APIResult, policy: _RetryPolicy) -> bool:
    if result.status == "success" or result.error is None:
        return False
    error_type = result.error.type
    if error_type == "APITimeoutError":
        return policy.retry_on_timeout
    if error_type == "APIConnectionError":
        return policy.retry_on_connection_error
    if error_type == "APIHTTPError":
        status_code = None
        if isinstance(result.metadata, Mapping):
            status_code = result.metadata.get("http_status") or result.metadata.get("status_code")
        elif result.metadata is not None:
            status_code = getattr(result.metadata, "http_status", None) or getattr(
                result.metadata, "status_code", None
            )
        return status_code in policy.retry_statuses
    return False


@dataclass(frozen=True, slots=True)
class _ExecutionPlan:
    workspace_id: uuid.UUID
    source_id: uuid.UUID
    source_name: str
    base_url: str
    endpoint_id: uuid.UUID
    endpoint_version_id: uuid.UUID
    method: str
    path: str
    timeout: float
    auth_type: str
    auth_config: dict[str, Any]
    secret_ref: str | None
    parameters: tuple[_ParameterSpec, ...]
    operation_key: str = ""
    retry_config: dict[str, Any] = field(default_factory=dict)


SessionContextFactory = Callable[[], AbstractContextManager[Session]]


def _default_session_context() -> AbstractContextManager[Session]:
    # Delay engine/settings initialization until a real execution is requested.
    from langgraph_project.database.connection import session_scope

    return session_scope()


_PATH_TOKEN = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
_HEADER_NAME = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")


class APIExecutionService:
    """Execute a database-defined API endpoint and persist its execution lifecycle.

    Each database phase uses its own short session. The HTTP request is performed
    after the running state has been committed, so no database transaction is held
    open while waiting for a remote server.
    """

    def __init__(
        self,
        *,
        session_context: SessionContextFactory | None = None,
        secret_provider: SecretProvider | None = None,
        manager_factory: Callable[[APIRegistry], APIManager] = APIManager,
        sleep_fn: Callable[[float], None] = time.sleep,
        oauth2_token_manager: OAuth2TokenManager | None = None,
    ) -> None:
        self._session_context = session_context or _default_session_context
        self._secret_provider = secret_provider or EnvSecretProvider()
        self._manager_factory = manager_factory
        self._sleep_fn = sleep_fn
        self._oauth2_token_manager = oauth2_token_manager or default_oauth2_token_manager

    def execute(
        self,
        workspace_id: uuid.UUID,
        endpoint_id: uuid.UUID,
        *,
        parameters: Mapping[str, Any] | None = None,
        json_body: Any = None,
        attempt_number: int = 1,
    ) -> APIExecutionResult:
        if attempt_number < 1:
            raise ValueError("attempt_number must be at least 1")
        if parameters is not None and not isinstance(parameters, Mapping):
            raise TypeError("parameters must be a mapping")
        if json_body is not None:
            try:
                json.dumps(json_body)
            except (TypeError, ValueError):
                raise ParameterValidationError("json_body must be JSON serializable.") from None

        plan = self._load_plan(workspace_id, endpoint_id)
        request = self._build_request(plan, parameters or {})
        config = self._build_api_config(plan)

        # Persist queued state and get a stable execution ID before network I/O.
        with self._session_context() as session:
            execution = ExecutionRepository(session).create_execution(
                workspace_id=workspace_id,
                endpoint_version_id=plan.endpoint_version_id,
                attempt_number=attempt_number,
                request_metadata={
                    "api_source_id": str(plan.source_id),
                    "endpoint_id": str(plan.endpoint_id),
                    "endpoint_version_id": str(plan.endpoint_version_id),
                    "http_method": plan.method,
                    "parameter_names": sorted(request["provided_parameter_names"]),
                    "has_json_body": json_body is not None,
                },
            )
            execution_id = execution.id

        with self._session_context() as session:
            ExecutionRepository(session).mark_running(execution_id)

        retry_policy = _parse_retry_policy(plan.retry_config)
        manager: APIManager | None = None
        try:
            registry = APIRegistry([config])
            manager = self._manager_factory(registry)
            api_result: APIResult | None = None
            for retry_idx in range(retry_policy.max_retries + 1):
                api_result = manager.fetch(
                    config.name,
                    request["path"],
                    method=plan.method,
                    params=request["query"],
                    headers=request["headers"],
                    json_body=json_body,
                )
                if retry_idx >= retry_policy.max_retries or not _is_retryable_result(
                    api_result, retry_policy
                ):
                    break
                delay = retry_policy.backoff_seconds * (retry_policy.backoff_factor ** retry_idx)
                if delay > 0:
                    self._sleep_fn(delay)
            assert api_result is not None
        except Exception:
            # Never persist exception text here: third-party exceptions can contain
            # URLs, query values, or credentials. The connector sanitizes its own errors.
            self._finish_unexpected_failure(execution_id)
            return self._read_result(
                execution_id,
                status="failed",
                error_code="INTERNAL_CONNECTOR_ERROR",
                error_message="An unexpected connector error occurred.",
            )
        finally:
            if manager is not None:
                try:
                    manager.close()
                except Exception:
                    # The request outcome must still be persisted if cleanup fails.
                    pass

        persisted = self._persist_connector_result(execution_id, api_result)
        if persisted.status == "succeeded" and persisted.data is not None:
            self._record_mapped_measurements(
                plan=plan,
                execution_id=execution_id,
                data=persisted.data,
                runtime_parameters=parameters or {},
            )
        return persisted

    def _load_plan(self, workspace_id: uuid.UUID, endpoint_id: uuid.UUID) -> _ExecutionPlan:
        with self._session_context() as session:
            workspace = session.get(Workspace, workspace_id)
            if workspace is None:
                raise ResourceNotFoundError("Workspace was not found.")
            if workspace.status != "active":
                raise ResourceNotActiveError("Workspace is not active.")

            endpoint_repository = EndpointRepository(session)
            endpoint = endpoint_repository.get_by_id(endpoint_id)
            if endpoint is None:
                raise ResourceNotFoundError("Endpoint was not found.")
            if not endpoint.is_enabled:
                raise ResourceNotActiveError("Endpoint is disabled.")

            source_repository = APISourceRepository(session)
            source = source_repository.get_by_id(
                endpoint.api_source_id,
                workspace_id=workspace_id,
            )
            if source is None:
                # This also prevents using an endpoint from another workspace.
                raise ResourceNotFoundError("API source was not found in this workspace.")
            if source.status != "active":
                raise ResourceNotActiveError("API source is not active.")

            auth = source_repository.get_auth_config(source.id)
            if auth is None:
                inactive_auth = source_repository.get_auth_config(
                    source.id, active_only=False
                )
                if inactive_auth is not None:
                    raise ResourceNotActiveError(
                        "The API authentication configuration is inactive."
                    )
                # A missing auth row means a public API, not a broken source.
                auth_type, auth_config, secret_ref = "none", {}, None
            else:
                auth_type = auth.auth_type
                auth_config = dict(auth.config or {})
                secret_ref = auth.secret_ref

            version = endpoint_repository.get_active_version(endpoint.id)
            if version is None:
                raise ResourceNotFoundError("Endpoint has no active version.")

            parameter_rows = endpoint_repository.list_parameters(version.id)
            parameters = tuple(
                _ParameterSpec(
                    name=row.name,
                    location=row.location,
                    data_type=row.data_type,
                    is_required=row.is_required,
                    default_value=row.default_value,
                    validation_rules=dict(row.validation_rules or {}),
                )
                for row in parameter_rows
            )

            return _ExecutionPlan(
                workspace_id=workspace_id,
                source_id=source.id,
                source_name=source.name,
                base_url=source.base_url,
                endpoint_id=endpoint.id,
                endpoint_version_id=version.id,
                method=version.http_method,
                path=version.path,
                timeout=float(version.timeout_seconds),
                auth_type=auth_type,
                auth_config=auth_config,
                secret_ref=secret_ref,
                parameters=parameters,
                operation_key=getattr(endpoint, "operation_key", "") or "",
                retry_config=dict(getattr(version, "retry_config", None) or {}),
            )

    def _build_api_config(self, plan: _ExecutionPlan) -> APIConfig:
        headers: dict[str, str] = {}
        default_params: dict[str, str | int | float | bool] = {}
        api_key: SecretStr | None = None
        api_key_header = "Authorization"

        if plan.auth_type == "none":
            if plan.secret_ref:
                raise AuthenticationConfigurationError(
                    "auth_type='none' must not define secret_ref."
                )
        elif plan.auth_type in {"api_key", "bearer"}:
            if not plan.secret_ref:
                raise AuthenticationConfigurationError(
                    f"auth_type='{plan.auth_type}' requires secret_ref."
                )
            secret = self._secret_provider.get_secret(plan.secret_ref)
            if plan.auth_type == "api_key":
                placement = str(plan.auth_config.get("placement") or "header").strip().lower()
                if placement == "query":
                    param_name = str(plan.auth_config.get("param_name") or "").strip() or "api_key"
                    default_params[param_name] = secret.get_secret_value()
                else:
                    api_key_header = str(plan.auth_config.get("header_name") or "X-API-Key")
                    api_key = secret
            else:
                # Keep the credential wrapped in SecretStr even though the HTTP
                # client will eventually materialize it into an Authorization header.
                api_key_header = "Authorization"
                api_key = SecretStr(f"Bearer {secret.get_secret_value()}")
        elif plan.auth_type == "basic":
            if not plan.secret_ref:
                raise AuthenticationConfigurationError(
                    "auth_type='basic' requires secret_ref."
                )
            username = str(plan.auth_config.get("username") or "").strip()
            if not username:
                raise AuthenticationConfigurationError(
                    "auth_type='basic' requires username in auth_config."
                )
            password = self._secret_provider.get_secret(plan.secret_ref).get_secret_value()
            encoded = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
            api_key_header = "Authorization"
            api_key = SecretStr(f"Basic {encoded}")
        elif plan.auth_type == "oauth2":
            if not plan.secret_ref:
                raise AuthenticationConfigurationError(
                    "auth_type='oauth2' requires secret_ref."
                )
            token_url = str(plan.auth_config.get("token_url") or "").strip()
            client_id = str(plan.auth_config.get("client_id") or "").strip()
            scope = plan.auth_config.get("scope")
            if not token_url or not client_id:
                raise AuthenticationConfigurationError(
                    "auth_type='oauth2' requires token_url and client_id in auth_config."
                )
            client_secret = self._secret_provider.get_secret(plan.secret_ref)
            token = self._oauth2_token_manager.get_token(
                source_id=plan.source_id,
                token_url=token_url,
                client_id=client_id,
                client_secret=client_secret,
                scope=str(scope).strip() if scope else None,
                timeout=min(plan.timeout, 15.0),
            )
            api_key_header = "Authorization"
            api_key = SecretStr(f"Bearer {token.get_secret_value()}")
        else:
            raise UnsupportedAuthenticationError("Unknown authentication mode.")

        try:
            return APIConfig(
                name=plan.source_name[:100],
                base_url=plan.base_url,
                timeout=plan.timeout,
                default_headers=headers,
                default_params=default_params,
                api_key=api_key,
                api_key_header=api_key_header,
            )
        except ValidationError:
            raise APIConfigurationError(
                "Stored API source or endpoint configuration is invalid for the connector."
            ) from None

    def _build_request(
        self,
        plan: _ExecutionPlan,
        runtime_parameters: Mapping[str, Any],
    ) -> dict[str, Any]:
        names = [parameter.name for parameter in plan.parameters]
        if len(names) != len(set(names)):
            raise ParameterValidationError(
                "Endpoint parameter names must be unique across parameter locations."
            )
        definitions = {parameter.name: parameter for parameter in plan.parameters}
        unknown = set(runtime_parameters) - set(definitions)
        if unknown:
            raise ParameterValidationError(
                f"Unknown endpoint parameters: {', '.join(sorted(unknown))}"
            )

        values: dict[str, Any] = {}
        provided_names: set[str] = set()
        for name, definition in definitions.items():
            if name in runtime_parameters:
                value = runtime_parameters[name]
                provided_names.add(name)
            else:
                value = definition.default_value
            if value is None:
                if definition.is_required:
                    raise ParameterValidationError(f"Missing required parameter: {name}")
                continue
            normalized_value = self._normalize_and_validate_parameter_value(definition, value)
            values[name] = normalized_value

        path_tokens = _PATH_TOKEN.findall(plan.path)
        path_parameter_names = {
            name for name, definition in definitions.items() if definition.location == "path"
        }
        if set(path_tokens) != path_parameter_names:
            raise ParameterValidationError(
                "Path placeholders must exactly match parameters defined with location='path'."
            )

        path = plan.path
        for name in path_tokens:
            if name not in values:
                raise ParameterValidationError(f"Missing path parameter: {name}")
            value = values[name]
            if isinstance(value, (dict, list)):
                raise ParameterValidationError(
                    f"Path parameter '{name}' must be a scalar value."
                )
            path = path.replace("{" + name + "}", quote(str(value), safe=""))
        if "{" in path or "}" in path:
            raise ParameterValidationError("Endpoint path contains an invalid placeholder.")

        query = {}
        protected_auth_query_param = None
        if (
            plan.auth_type == "api_key"
            and str(plan.auth_config.get("placement") or "header").strip().lower() == "query"
        ):
            protected_auth_query_param = str(plan.auth_config.get("param_name") or "").strip() or "api_key"
        for name, definition in definitions.items():
            if definition.location != "query" or name not in values:
                continue
            if protected_auth_query_param and name == protected_auth_query_param:
                raise ParameterValidationError(
                    f"Query parameter '{name}' conflicts with the configured authentication parameter."
                )
            value = values[name]
            query[name] = (
                json.dumps(value, ensure_ascii=False, separators=(",", ":"))
                if isinstance(value, dict) else value
            )
        headers = {}
        for name, definition in definitions.items():
            if definition.location != "header" or name not in values:
                continue
            raw_header_value = values[name]
            if isinstance(raw_header_value, (dict, list)):
                raise ParameterValidationError(
                    f"Header parameter '{name}' must be a scalar value."
                )
            header_value = str(raw_header_value)
            if not _HEADER_NAME.fullmatch(name) or "\r" in header_value or "\n" in header_value:
                raise ParameterValidationError(
                    f"Header parameter '{name}' contains an invalid HTTP header name or value."
                )
            protected_auth_header = None
            if plan.auth_type in {"bearer", "basic", "oauth2"}:
                protected_auth_header = "Authorization"
            elif (
                plan.auth_type == "api_key"
                and str(plan.auth_config.get("placement") or "header").strip().lower() != "query"
            ):
                protected_auth_header = plan.auth_config.get("header_name", "X-API-Key")
            if protected_auth_header and name.casefold() == protected_auth_header.casefold():
                raise ParameterValidationError(
                    f"Header parameter '{name}' conflicts with the configured authentication header."
                )
            headers[name] = header_value
        return {
            "path": path,
            "query": query,
            "headers": headers,
            "provided_parameter_names": provided_names,
        }

    @staticmethod
    def _validate_parameter_value(parameter: _ParameterSpec, value: Any) -> None:
        APIExecutionService._normalize_and_validate_parameter_value(parameter, value)

    @staticmethod
    def _normalize_and_validate_parameter_value(parameter: _ParameterSpec, value: Any) -> Any:
        rules = parameter.validation_rules or {}
        if not isinstance(rules, dict):
            raise ParameterValidationError(
                f"Validation rules for '{parameter.name}' must be an object."
            )

        if isinstance(value, str):
            value = value.strip()
            # 1. Declarative alias / mapping translation
            aliases = rules.get("aliases") or rules.get("alias_map") or rules.get("mappings") or {}
            if isinstance(aliases, dict):
                norm_lookup = {str(k).strip().casefold(): str(v).strip() for k, v in aliases.items()}
                if value.casefold() in norm_lookup:
                    value = norm_lookup[value.casefold()]

            # 2. Uppercase conversion if declaratively configured
            if rules.get("auto_uppercase") or rules.get("uppercase"):
                value = value.upper()

        kind = parameter.data_type
        valid = (
            isinstance(value, str) if kind == "string" else
            isinstance(value, int) and not isinstance(value, bool) if kind == "integer" else
            isinstance(value, (int, float)) and not isinstance(value, bool) if kind == "number" else
            isinstance(value, bool) if kind == "boolean" else
            isinstance(value, list) if kind == "array" else
            isinstance(value, dict) if kind == "object" else False
        )
        if not valid:
            raise ParameterValidationError(
                f"Parameter '{parameter.name}' must have data_type '{kind}'."
            )

        if "enum" in rules and value not in rules["enum"]:
            raise ParameterValidationError(f"Parameter '{parameter.name}' is not an allowed value.")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if "minimum" in rules and value < rules["minimum"]:
                raise ParameterValidationError(f"Parameter '{parameter.name}' is below its minimum.")
            if "maximum" in rules and value > rules["maximum"]:
                raise ParameterValidationError(f"Parameter '{parameter.name}' exceeds its maximum.")
        if isinstance(value, str):
            if "min_length" in rules and len(value) < rules["min_length"]:
                raise ParameterValidationError(f"Parameter '{parameter.name}' is too short.")
            if "max_length" in rules and len(value) > rules["max_length"]:
                raise ParameterValidationError(f"Parameter '{parameter.name}' is too long.")

        return value

    def _persist_connector_result(
        self,
        execution_id: uuid.UUID,
        result: APIResult,
    ) -> APIExecutionResult:
        metadata = result.metadata or {}
        http_status = metadata.get("http_status")
        if result.status == "success":
            with self._session_context() as session:
                repository = ExecutionRepository(session)
                repository.mark_succeeded(execution_id, http_status=http_status)
                self._save_raw_payload(session, execution_id, result.data, metadata)
            return self._read_result(
                execution_id,
                status="succeeded",
                data=result.data,
                http_status=http_status,
            )

        error = result.error
        error_code = error.type if error else "API_ERROR"
        http_status = metadata.get("http_status")
        error_message = self._safe_error_message(error_code, http_status)
        if error_code == "APITimeoutError":
            with self._session_context() as session:
                ExecutionRepository(session).mark_timeout(
                    execution_id, error_message="The external API request timed out."
                )
            return self._read_result(
                execution_id, status="timeout", error_code="TIMEOUT",
                error_message="The external API request timed out.",
            )

        with self._session_context() as session:
            ExecutionRepository(session).mark_failed(
                execution_id,
                error_code=error_code[:100],
                error_message=error_message[:2000],
                http_status=http_status,
            )
        return self._read_result(
            execution_id,
            status="failed",
            http_status=http_status,
            error_code=error_code,
            error_message=error_message,
        )

    @staticmethod
    def _safe_error_message(error_code: str, http_status: int | None) -> str:
        """Return a safe public message instead of persisting arbitrary exception text."""
        if error_code == "APIHTTPError":
            return (
                f"External API returned HTTP {http_status}."
                if http_status is not None else "External API returned an HTTP error."
            )
        if error_code == "APITimeoutError":
            return "The external API request timed out."
        if error_code == "APIConnectionError":
            return "Could not connect to the external API."
        if error_code == "APIResponseError":
            return "The external API returned an invalid or unsupported response."
        if error_code == "APIRequestError":
            return "The configured API request is invalid."
        return "The external API request failed."

    @staticmethod
    def _save_raw_payload(
        session: Session,
        execution_id: uuid.UUID,
        data: dict[str, Any] | list[Any] | None,
        metadata: Mapping[str, Any],
    ) -> None:
        if data is None:
            payload_json = None
            payload_text = "null"
            serialized = "null"
        else:
            payload_json = data
            payload_text = None
            serialized = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        session.add(
            RawPayload(
                api_execution_id=execution_id,
                payload_json=payload_json,
                payload_text=payload_text,
                content_type=metadata.get("content_type"),
                size_bytes=len(serialized.encode("utf-8")),
                checksum_sha256=hashlib.sha256(serialized.encode("utf-8")).hexdigest(),
            )
        )

    def _record_mapped_measurements(
        self,
        *,
        plan: _ExecutionPlan,
        execution_id: uuid.UUID,
        data: dict[str, Any] | list[Any],
        runtime_parameters: Mapping[str, Any],
    ) -> None:
        """Best-effort persistence of mapped metrics into the measurements time-series table."""
        try:
            from langgraph_project.database.repositories.field_mapping_repository import (
                FieldMappingRepository,
            )
            from langgraph_project.database.repositories.measurement_repository import (
                MeasurementRepository,
            )
            from langgraph_project.processing.field_mapping import FieldMappingService

            with self._session_context() as session:
                if not hasattr(session, "execute") or not hasattr(session, "scalars"):
                    return
                pairs = FieldMappingRepository(session).list_active_by_endpoint_version(
                    plan.endpoint_version_id
                )
                if not pairs:
                    return

                mapped_values = FieldMappingService.map_payload(data, pairs)
                if not mapped_values:
                    return

                entity_type = plan.operation_key or plan.source_name
                entity_key = entity_type
                for _, v in sorted(runtime_parameters.items()):
                    if v is not None and not isinstance(v, (dict, list)):
                        entity_key = str(v)
                        break

                meas_repo = MeasurementRepository(session)
                for mv in mapped_values:
                    if mv.extracted_value is None:
                        continue
                    meas_repo.record_measurement(
                        workspace_id=plan.workspace_id,
                        entity_type=entity_type,
                        entity_key=entity_key,
                        metric_definition_id=mv.metric_id,
                        api_execution_id=execution_id,
                        value=mv.extracted_value,
                    )
        except Exception:
            # Measurement persistence must never break API execution.
            pass

    def _finish_unexpected_failure(self, execution_id: uuid.UUID) -> None:
        with self._session_context() as session:
            ExecutionRepository(session).mark_failed(
                execution_id,
                error_code="INTERNAL_CONNECTOR_ERROR",
                error_message="An unexpected connector error occurred.",
            )

    def _read_result(
        self,
        execution_id: uuid.UUID,
        *,
        status: str,
        data: dict[str, Any] | list[Any] | None = None,
        http_status: int | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> APIExecutionResult:
        with self._session_context() as session:
            execution = ExecutionRepository(session).get_by_id(execution_id)
            if execution is None:
                raise ResourceNotFoundError("Execution record disappeared after execution.")
            return APIExecutionResult(
                execution_id=execution_id,
                status=status,
                data=data,
                http_status=http_status,
                error_code=error_code,
                error_message=error_message,
                duration_ms=execution.duration_ms,
            )
