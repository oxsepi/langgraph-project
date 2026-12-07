from __future__ import annotations

from contextlib import contextmanager
from decimal import Decimal
from types import SimpleNamespace
import uuid

import pytest
from pydantic import SecretStr
from dataclasses import replace

from langgraph_project.application.api_execution_service import (
    APIExecutionService,
    _ExecutionPlan,
    _ParameterSpec,
)
from langgraph_project.application.exceptions import (
    AuthenticationConfigurationError,
    ParameterValidationError,
    UnsupportedAuthenticationError,
)
from langgraph_project.connectors.models import APIErrorDetail, APIResult


@pytest.fixture
def plan():
    return _ExecutionPlan(
        workspace_id=uuid.uuid4(),
        source_id=uuid.uuid4(),
        source_name="sample-api",
        base_url="https://example.test/v1",
        endpoint_id=uuid.uuid4(),
        endpoint_version_id=uuid.uuid4(),
        method="GET",
        path="/wells/{well_id}/measurements",
        timeout=8.5,
        auth_type="none",
        auth_config={},
        secret_ref=None,
        parameters=(
            _ParameterSpec("well_id", "path", "string", True, None, None),
            _ParameterSpec("limit", "query", "integer", False, 10, {"minimum": 1, "maximum": 100}),
            _ParameterSpec("X-Region", "header", "string", False, "north", None),
        ),
    )


class FakeSecretProvider:
    def __init__(self, values=None):
        self.values = values or {"TOKEN": "secret-value"}
        self.requested = []

    def get_secret(self, secret_ref):
        self.requested.append(secret_ref)
        return SecretStr(self.values[secret_ref])


def test_build_request_substitutes_path_and_separates_query_and_headers(plan):
    service = APIExecutionService(secret_provider=FakeSecretProvider())

    request = service._build_request(
        plan,
        {"well_id": "well 12/3", "limit": 25},
    )

    assert request["path"] == "/wells/well%2012%2F3/measurements"
    assert request["query"] == {"limit": 25}
    assert request["headers"] == {"X-Region": "north"}
    assert request["provided_parameter_names"] == {"well_id", "limit"}


def test_build_request_rejects_unknown_parameter(plan):
    service = APIExecutionService(secret_provider=FakeSecretProvider())
    with pytest.raises(ParameterValidationError, match="Unknown endpoint parameters"):
        service._build_request(plan, {"well_id": "1", "admin": True})


def test_build_request_rejects_missing_required_path_parameter(plan):
    service = APIExecutionService(secret_provider=FakeSecretProvider())
    with pytest.raises(ParameterValidationError, match="Missing required parameter"):
        service._build_request(plan, {})


def test_build_request_enforces_numeric_validation_rules(plan):
    service = APIExecutionService(secret_provider=FakeSecretProvider())
    with pytest.raises(ParameterValidationError, match="exceeds its maximum"):
        service._build_request(plan, {"well_id": "1", "limit": 101})


def test_build_request_requires_path_placeholders_to_match_definitions(plan):
    invalid_plan = replace(plan, path="/wells/{id}")
    service = APIExecutionService(secret_provider=FakeSecretProvider())
    with pytest.raises(ParameterValidationError, match="Path placeholders"):
        service._build_request(invalid_plan, {"well_id": "1"})


def test_api_key_auth_uses_secret_provider_and_configured_header(plan):
    provider = FakeSecretProvider()
    auth_plan = replace(plan, auth_type="api_key", auth_config={"header_name": "X-Token"}, secret_ref="TOKEN")
    service = APIExecutionService(secret_provider=provider)

    config = service._build_api_config(auth_plan)

    assert config.api_key.get_secret_value() == "secret-value"
    assert config.api_key_header == "X-Token"
    assert provider.requested == ["TOKEN"]


def test_bearer_auth_sets_authorization_header(plan):
    auth_plan = replace(plan, auth_type="bearer", secret_ref="TOKEN")
    service = APIExecutionService(secret_provider=FakeSecretProvider())

    config = service._build_api_config(auth_plan)

    assert config.api_key.get_secret_value() == "Bearer secret-value"
    assert config.api_key_header == "Authorization"
    assert "secret-value" not in repr(config)


def test_auth_modes_without_secret_are_rejected(plan):
    auth_plan = replace(plan, auth_type="bearer")
    service = APIExecutionService(secret_provider=FakeSecretProvider())
    with pytest.raises(AuthenticationConfigurationError, match="requires secret_ref"):
        service._build_api_config(auth_plan)


@pytest.mark.parametrize("auth_type", ["digest", "unknown_mode"])
def test_unsupported_auth_modes_fail_explicitly(plan, auth_type):
    auth_plan = replace(plan, auth_type=auth_type)
    service = APIExecutionService(secret_provider=FakeSecretProvider())
    with pytest.raises(UnsupportedAuthenticationError):
        service._build_api_config(auth_plan)


class FakeSession:
    def __init__(self, events):
        self.events = events
        self.added = []

    def add(self, value):
        self.added.append(value)
        self.events.append("raw_payload_added")


class FakeExecutionRepository:
    execution = SimpleNamespace(id=uuid.uuid4(), duration_ms=42)

    def __init__(self, session):
        self.session = session

    def create_execution(self, **kwargs):
        self.session.events.append("queued")
        return self.execution

    def mark_running(self, execution_id):
        self.session.events.append("running")

    def mark_succeeded(self, execution_id, **kwargs):
        self.session.events.append(("succeeded", kwargs))

    def mark_failed(self, execution_id, **kwargs):
        self.session.events.append(("failed", kwargs))

    def mark_timeout(self, execution_id, **kwargs):
        self.session.events.append(("timeout", kwargs))

    def get_by_id(self, execution_id):
        return self.execution


class FakeManager:
    def __init__(self, events, result):
        self.events = events
        self.result = result
        self.closed = False

    def fetch(self, *args, **kwargs):
        self.events.append("http_request")
        return self.result

    def close(self):
        self.closed = True
        self.events.append("manager_closed")


@contextmanager
def fake_session_context(events, sessions):
    session = FakeSession(events)
    sessions.append(session)
    try:
        yield session
        events.append("db_commit")
    except Exception:
        events.append("db_rollback")
        raise


def test_execute_persists_execution_before_http_and_saves_raw_payload(monkeypatch, plan):
    events = []
    sessions = []
    result = APIResult(
        api_name="sample-api",
        endpoint="/wells/1/measurements",
        status="success",
        data={"pressure": 120.5},
        metadata={"http_status": 200, "content_type": "application/json"},
    )
    manager = FakeManager(events, result)
    service = APIExecutionService(
        session_context=lambda: fake_session_context(events, sessions),
        secret_provider=FakeSecretProvider(),
        manager_factory=lambda registry: manager,
    )
    monkeypatch.setattr(service, "_load_plan", lambda workspace_id, endpoint_id: plan)
    monkeypatch.setattr(
        "langgraph_project.application.api_execution_service.ExecutionRepository",
        FakeExecutionRepository,
    )

    response = service.execute(
        plan.workspace_id,
        plan.endpoint_id,
        parameters={"well_id": "1"},
    )

    assert response.status == "succeeded"
    assert response.data == {"pressure": 120.5}
    assert response.http_status == 200
    assert response.duration_ms == 42
    assert events.index("db_commit") < events.index("http_request")
    assert events.index("http_request") < events.index(("succeeded", {"http_status": 200}))
    assert manager.closed is True
    payload = next(item for session in sessions for item in session.added)
    assert payload.payload_json == {"pressure": 120.5}
    assert payload.payload_text is None
    assert payload.checksum_sha256
    assert payload.size_bytes > 0


def test_execute_persists_http_failure_without_response_body(monkeypatch, plan):
    events = []
    sessions = []
    result = APIResult(
        api_name="sample-api",
        endpoint="/wells/1/measurements",
        status="error",
        metadata={"http_status": 503},
        error=APIErrorDetail(type="APIHTTPError", message="API returned HTTP 503"),
    )
    manager = FakeManager(events, result)
    service = APIExecutionService(
        session_context=lambda: fake_session_context(events, sessions),
        secret_provider=FakeSecretProvider(),
        manager_factory=lambda registry: manager,
    )
    monkeypatch.setattr(service, "_load_plan", lambda workspace_id, endpoint_id: plan)
    monkeypatch.setattr(
        "langgraph_project.application.api_execution_service.ExecutionRepository",
        FakeExecutionRepository,
    )

    response = service.execute(plan.workspace_id, plan.endpoint_id, parameters={"well_id": "1"})

    assert response.status == "failed"
    assert response.error_code == "APIHTTPError"
    assert response.http_status == 503
    assert not any(session.added for session in sessions)
    assert any(isinstance(event, tuple) and event[0] == "failed" for event in events)


def test_null_json_payload_uses_text_column(monkeypatch, plan):
    events = []
    sessions = []
    result = APIResult(
        api_name="sample-api", endpoint="/wells/1/measurements", status="success", data=None,
        metadata={"http_status": 204},
    )
    manager = FakeManager(events, result)
    service = APIExecutionService(
        session_context=lambda: fake_session_context(events, sessions),
        secret_provider=FakeSecretProvider(),
        manager_factory=lambda registry: manager,
    )
    monkeypatch.setattr(service, "_load_plan", lambda workspace_id, endpoint_id: plan)
    monkeypatch.setattr(
        "langgraph_project.application.api_execution_service.ExecutionRepository",
        FakeExecutionRepository,
    )

    response = service.execute(plan.workspace_id, plan.endpoint_id, parameters={"well_id": "1"})

    payload = next(item for session in sessions for item in session.added)
    assert response.status == "succeeded"
    assert payload.payload_json is None
    assert payload.payload_text == "null"


def test_missing_auth_row_is_treated_as_public_api(monkeypatch, plan):
    from langgraph_project.application import api_execution_service as app_module

    workspace = SimpleNamespace(status="active")
    endpoint = SimpleNamespace(
        id=plan.endpoint_id,
        api_source_id=plan.source_id,
        is_enabled=True,
    )
    source = SimpleNamespace(
        id=plan.source_id,
        workspace_id=plan.workspace_id,
        name=plan.source_name,
        base_url=plan.base_url,
        status="active",
    )
    version = SimpleNamespace(
        id=plan.endpoint_version_id,
        http_method="GET",
        path="/public",
        timeout_seconds=Decimal("5.0"),
    )

    class Session:
        def get(self, model, identity):
            return workspace

    class SourceRepo:
        def __init__(self, session):
            pass

        def get_by_id(self, source_id, *, workspace_id=None):
            return source

        def get_auth_config(self, source_id, *, active_only=True):
            return None

    class EndpointRepo:
        def __init__(self, session):
            pass

        def get_by_id(self, endpoint_id):
            return endpoint

        def get_active_version(self, endpoint_id):
            return version

        def list_parameters(self, version_id):
            return []

    @contextmanager
    def context():
        yield Session()

    monkeypatch.setattr(app_module, "APISourceRepository", SourceRepo)
    monkeypatch.setattr(app_module, "EndpointRepository", EndpointRepo)
    service = APIExecutionService(session_context=context, secret_provider=FakeSecretProvider())

    loaded = service._load_plan(plan.workspace_id, plan.endpoint_id)

    assert loaded.auth_type == "none"
    assert loaded.secret_ref is None
    assert loaded.auth_config == {}


def test_timeout_result_is_persisted_as_timeout(monkeypatch, plan):
    events = []
    sessions = []
    result = APIResult(
        api_name="sample-api",
        endpoint="/wells/1/measurements",
        status="error",
        error=APIErrorDetail(
            type="APITimeoutError",
            message="Request timed out for API 'sample-api'",
        ),
    )
    manager = FakeManager(events, result)
    service = APIExecutionService(
        session_context=lambda: fake_session_context(events, sessions),
        secret_provider=FakeSecretProvider(),
        manager_factory=lambda registry: manager,
    )
    monkeypatch.setattr(service, "_load_plan", lambda workspace_id, endpoint_id: plan)
    monkeypatch.setattr(
        "langgraph_project.application.api_execution_service.ExecutionRepository",
        FakeExecutionRepository,
    )

    response = service.execute(plan.workspace_id, plan.endpoint_id, parameters={"well_id": "1"})

    assert response.status == "timeout"
    assert response.error_code == "TIMEOUT"
    assert any(isinstance(event, tuple) and event[0] == "timeout" for event in events)


def test_build_request_rejects_header_injection(plan):
    unsafe_plan = replace(
        plan,
        parameters=(
            plan.parameters[0],
            plan.parameters[1],
            _ParameterSpec("X-Region", "header", "string", False, None, None),
        ),
    )
    service = APIExecutionService(secret_provider=FakeSecretProvider())
    with pytest.raises(ParameterValidationError, match="invalid HTTP header"):
        service._build_request(
            unsafe_plan,
            {"well_id": "1", "X-Region": "north\r\nInjected: yes"},
        )


def test_build_api_config_rejects_connector_timeout_out_of_range(plan):
    from langgraph_project.application.exceptions import APIConfigurationError

    invalid_plan = replace(plan, timeout=121)
    service = APIExecutionService(secret_provider=FakeSecretProvider())
    with pytest.raises(APIConfigurationError, match="configuration is invalid"):
        service._build_api_config(invalid_plan)


def test_build_request_rejects_duplicate_names_across_locations(plan):
    duplicate_plan = replace(
        plan,
        parameters=(
            _ParameterSpec("id", "path", "string", True, None, None),
            _ParameterSpec("id", "query", "string", False, None, None),
        ),
        path="/wells/{id}",
    )
    service = APIExecutionService(secret_provider=FakeSecretProvider())
    with pytest.raises(ParameterValidationError, match="unique across parameter locations"):
        service._build_request(duplicate_plan, {"id": "1"})


def test_build_request_prevents_runtime_header_overriding_bearer_auth(plan):
    protected_plan = replace(
        plan,
        auth_type="bearer",
        parameters=(
            plan.parameters[0],
            plan.parameters[1],
            _ParameterSpec("Authorization", "header", "string", False, None, None),
        ),
    )
    service = APIExecutionService(secret_provider=FakeSecretProvider())
    with pytest.raises(ParameterValidationError, match="conflicts with the configured authentication header"):
        service._build_request(protected_plan, {"well_id": "1", "Authorization": "attacker"})


def test_execute_rejects_non_json_serializable_body_before_database_access(plan):
    service = APIExecutionService(secret_provider=FakeSecretProvider())
    with pytest.raises(ParameterValidationError, match="JSON serializable"):
        service.execute(plan.workspace_id, plan.endpoint_id, json_body={"bad": object()})


def test_execute_retries_transient_503_and_timeout_with_exponential_backoff(monkeypatch, plan):
    events = []
    sessions = []
    sleeps: list[float] = []
    responses = [
        APIResult(
            api_name="sample-api",
            endpoint="/wells/1/measurements",
            status="error",
            metadata={"http_status": 503},
            error=APIErrorDetail(type="APIHTTPError", message="Service unavailable"),
        ),
        APIResult(
            api_name="sample-api",
            endpoint="/wells/1/measurements",
            status="error",
            metadata={},
            error=APIErrorDetail(type="APITimeoutError", message="Timed out"),
        ),
        APIResult(
            api_name="sample-api",
            endpoint="/wells/1/measurements",
            status="success",
            data={"ok": True},
            metadata={"http_status": 200},
        ),
    ]

    class SequenceManager:
        def __init__(self) -> None:
            self.calls = 0

        def fetch(self, *args, **kwargs):
            self.calls += 1
            return responses.pop(0)

        def close(self) -> None:
            pass

    manager = SequenceManager()
    retry_plan = replace(
        plan,
        retry_config={"max_retries": 3, "backoff_seconds": 0.25, "backoff_factor": 2.0},
    )
    service = APIExecutionService(
        session_context=lambda: fake_session_context(events, sessions),
        secret_provider=FakeSecretProvider(),
        manager_factory=lambda registry: manager,
        sleep_fn=sleeps.append,
    )
    monkeypatch.setattr(service, "_load_plan", lambda workspace_id, endpoint_id: retry_plan)
    monkeypatch.setattr(
        "langgraph_project.application.api_execution_service.ExecutionRepository",
        FakeExecutionRepository,
    )

    result = service.execute(plan.workspace_id, plan.endpoint_id, parameters={"well_id": "1"})

    assert result.status == "succeeded"
    assert result.data == {"ok": True}
    assert manager.calls == 3
    assert sleeps == [0.25, 0.5]


def test_execute_does_not_retry_non_retryable_400_error(monkeypatch, plan):
    events = []
    sessions = []
    sleeps: list[float] = []

    class CountingManager:
        def __init__(self) -> None:
            self.calls = 0

        def fetch(self, *args, **kwargs):
            self.calls += 1
            return APIResult(
                api_name="sample-api",
                endpoint="/wells/1/measurements",
                status="error",
                metadata={"http_status": 400},
                error=APIErrorDetail(type="APIHTTPError", message="Bad request"),
            )

        def close(self) -> None:
            pass

    manager = CountingManager()
    retry_plan = replace(plan, retry_config={"max_retries": 3, "backoff_seconds": 0.5})
    service = APIExecutionService(
        session_context=lambda: fake_session_context(events, sessions),
        secret_provider=FakeSecretProvider(),
        manager_factory=lambda registry: manager,
        sleep_fn=sleeps.append,
    )
    monkeypatch.setattr(service, "_load_plan", lambda workspace_id, endpoint_id: retry_plan)
    monkeypatch.setattr(
        "langgraph_project.application.api_execution_service.ExecutionRepository",
        FakeExecutionRepository,
    )

    result = service.execute(plan.workspace_id, plan.endpoint_id, parameters={"well_id": "1"})

    assert result.status == "failed"
    assert result.http_status == 400
    assert manager.calls == 1
    assert sleeps == []


def test_api_key_query_placement_sets_default_params_and_blocks_conflict(plan):
    query_auth_plan = replace(
        plan,
        auth_type="api_key",
        auth_config={"placement": "query", "param_name": "appid"},
        secret_ref="OPENWEATHER_KEY",
        parameters=(
            plan.parameters[0],
            _ParameterSpec("appid", "query", "string", False, None, None),
        ),
    )
    service = APIExecutionService(secret_provider=FakeSecretProvider({"OPENWEATHER_KEY": "secret-owm-123"}))
    config = service._build_api_config(query_auth_plan)
    assert config.api_key is None
    assert config.default_params == {"appid": "secret-owm-123"}

    with pytest.raises(ParameterValidationError, match="conflicts with the configured authentication parameter"):
        service._build_request(query_auth_plan, {"well_id": "1", "appid": "override-attempt"})


def test_basic_auth_builds_base64_authorization_header(plan):
    import base64

    basic_plan = replace(
        plan,
        auth_type="basic",
        auth_config={"username": "svc_user"},
        secret_ref="SVC_PASS",
    )
    service = APIExecutionService(secret_provider=FakeSecretProvider({"SVC_PASS": "s3cr3t!"}))
    config = service._build_api_config(basic_plan)
    expected = base64.b64encode(b"svc_user:s3cr3t!").decode("ascii")
    assert config.api_key_header == "Authorization"
    assert config.api_key is not None
    assert config.api_key.get_secret_value() == f"Basic {expected}"

    missing_user_plan = replace(basic_plan, auth_config={})
    with pytest.raises(AuthenticationConfigurationError, match="requires username"):
        service._build_api_config(missing_user_plan)


def test_oauth2_client_credentials_fetches_caches_and_refreshes_token(plan):
    import httpx
    from langgraph_project.application.oauth2_token_manager import OAuth2TokenManager

    now = [1000.0]
    token_calls: list[dict] = []

    def fake_post(url, *, data=None, headers=None, timeout=None):
        token_calls.append({"url": url, "data": data})
        idx = len(token_calls)
        return httpx.Response(
            200,
            json={"access_token": f"tok_{idx}", "expires_in": 300},
            request=httpx.Request("POST", url),
        )

    token_manager = OAuth2TokenManager(
        http_post=fake_post,
        clock=lambda: now[0],
        refresh_margin_seconds=60.0,
    )
    oauth_plan = replace(
        plan,
        auth_type="oauth2",
        auth_config={
            "token_url": "https://auth.example.com/oauth/token",
            "client_id": "client-123",
            "scope": "read:all",
        },
        secret_ref="OAUTH_SECRET",
    )
    service = APIExecutionService(
        secret_provider=FakeSecretProvider({"OAUTH_SECRET": "top-secret"}),
        oauth2_token_manager=token_manager,
    )

    # First call fetches tok_1
    cfg1 = service._build_api_config(oauth_plan)
    assert cfg1.api_key_header == "Authorization"
    assert cfg1.api_key is not None
    assert cfg1.api_key.get_secret_value() == "Bearer tok_1"
    assert len(token_calls) == 1
    assert token_calls[0]["data"]["grant_type"] == "client_credentials"
    assert token_calls[0]["data"]["scope"] == "read:all"

    # Second call within validity window uses cache (no extra HTTP call)
    now[0] = 1100.0
    cfg2 = service._build_api_config(oauth_plan)
    assert cfg2.api_key is not None
    assert cfg2.api_key.get_secret_value() == "Bearer tok_1"
    assert len(token_calls) == 1

    # Call within 60s refresh margin automatically refreshes to tok_2
    now[0] = 1250.0
    cfg3 = service._build_api_config(oauth_plan)
    assert cfg3.api_key is not None
    assert cfg3.api_key.get_secret_value() == "Bearer tok_2"
    assert len(token_calls) == 2
