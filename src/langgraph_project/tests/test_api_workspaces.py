from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock, patch
import uuid

import pytest

from langgraph_project.api.app import app
from langgraph_project.api.routes.workspaces import (
    create_source_endpoint,
    create_workspace_rule,
    create_workspace_source,
    delete_api_source,
    list_safety_rules,
    list_workspace_endpoints,
    list_workspace_sources,
    list_workspaces,
)
from langgraph_project.api.schemas import (
    AuthConfigInput,
    CreateAPISourceRequest,
    CreateEndpointRequest,
    EndpointInput,
    ParameterInput,
    RuleInput,
)
from langgraph_project.database.models.api_endpoint import (
    APIEndpoint,
    APIEndpointVersion,
)
from langgraph_project.database.models.api_source import APIAuthConfig, APISource
from langgraph_project.database.models.metric_definition import MetricDefinition
from langgraph_project.database.models.workspace import Workspace
from langgraph_project.processing.rule_engine import RuleDefinition


def test_workspaces_openapi_spec():
    """Verify that workspaces and rules routes are registered in OpenAPI specification."""
    schema = app.openapi()
    paths = schema["paths"]
    assert "/api/workspaces" in paths
    assert "get" in paths["/api/workspaces"]
    assert "/api/workspaces/{workspace_id}/endpoints" in paths
    assert "get" in paths["/api/workspaces/{workspace_id}/endpoints"]
    assert "/api/rules" in paths
    assert "get" in paths["/api/rules"]


def test_list_workspaces():
    """Verify retrieving list of active workspaces."""
    mock_session = MagicMock()
    ws1 = Workspace(
        id=uuid.uuid4(),
        name="Rig 104 Platform",
        slug="rig-104",
        description="Offshore drilling telemetry workspace",
        status="active",
    )
    mock_session.scalars.return_value.all.return_value = [ws1]

    results = list_workspaces(session=mock_session)
    assert len(results) == 1
    assert results[0].id == ws1.id
    assert results[0].name == "Rig 104 Platform"
    assert results[0].slug == "rig-104"
    assert results[0].status == "active"


def test_list_workspace_endpoints():
    """Verify listing available endpoints with their active version details."""
    workspace_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()
    endpoint = APIEndpoint(
        id=endpoint_id,
        operation_key="get_well_pressure",
        name="Get Well Downhole Pressure",
        description="Telemetry stream",
        is_enabled=True,
    )
    version = APIEndpointVersion(
        id=uuid.uuid4(),
        endpoint_id=endpoint_id,
        version_number=1,
        http_method="GET",
        path="/wells/{well_id}/pressure",
        timeout_seconds=Decimal("10.0"),
    )

    mock_session = MagicMock()
    with patch("langgraph_project.api.routes.workspaces.EndpointRepository") as mock_repo_cls:
        mock_repo = mock_repo_cls.return_value
        mock_repo.list_available_by_workspace.return_value = [endpoint]
        mock_repo.get_active_version.return_value = version

        results = list_workspace_endpoints(workspace_id=workspace_id, session=mock_session)
        assert len(results) == 1
        assert results[0].operation_key == "get_well_pressure"
        assert results[0].http_method == "GET"
        assert results[0].path == "/wells/{well_id}/pressure"
        assert results[0].is_enabled is True


def test_list_safety_rules():
    """Verify formatting declarative safety rules list."""
    rules_dict = {
        "pressure_psi": [
            RuleDefinition(
                rule_id="p_crit",
                operator=">",
                threshold=4000.0,
                severity="CRITICAL",
                message="Critical pressure alert",
            )
        ]
    }

    results = list_safety_rules(safety_rules=rules_dict)
    assert len(results) == 1
    assert results[0].rule_id == "p_crit"
    assert results[0].metric == "pressure_psi"
    assert results[0].threshold == 4000.0
    assert results[0].severity == "CRITICAL"


def test_list_workspace_sources():
    """Verify retrieving list of API sources with authentication details."""
    mock_session = MagicMock()
    ws_id = uuid.uuid4()
    source_id = uuid.uuid4()
    source = APISource(
        id=source_id,
        workspace_id=ws_id,
        name="OpenWeatherMap Service",
        base_url="https://api.openweathermap.org",
        version="v2.5",
        status="active",
        description="Live meteorology stream",
    )
    auth = APIAuthConfig(
        id=uuid.uuid4(),
        api_source_id=source_id,
        auth_type="api_key",
        config={"header_name": "X-API-Key", "placement": "header"},
        secret_ref="OPENWEATHER_API_KEY",
        is_active=True,
    )

    mock_session.scalars.return_value.all.return_value = [source]
    mock_session.scalars.return_value.first.return_value = auth
    mock_session.scalars.return_value.one.return_value = 2

    results = list_workspace_sources(workspace_id=ws_id, session=mock_session)
    assert len(results) == 1
    assert results[0].name == "OpenWeatherMap Service"
    assert results[0].base_url == "https://api.openweathermap.org"
    assert results[0].auth_type == "api_key"
    assert results[0].auth_header == "X-API-Key"
    assert results[0].endpoints_count == 2


def test_create_workspace_source():
    """Verify creating a new API source with API key and initial endpoint."""
    mock_session = MagicMock()
    ws_id = uuid.uuid4()
    user_id = uuid.uuid4()
    ws = Workspace(id=ws_id, name="Test WS", slug="test-ws", created_by=user_id)
    mock_session.scalars.return_value.first.side_effect = [ws, None]

    payload = CreateAPISourceRequest(
        name="Custom SCADA",
        base_url="https://scada.local",
        version="v1",
        description="Industrial telemetry hub",
        auth=AuthConfigInput(
            auth_type="bearer",
            secret_ref="CUSTOM_SCADA_TOKEN",
            secret_value="dummy_token_123",
        ),
        initial_endpoints=[
            EndpointInput(
                operation_key="read_pressure",
                name="Read Rig Pressure",
                http_method="GET",
                path="/pressure",
                description="Read hydraulic pressure",
                parameters=[
                    ParameterInput(
                        name="sensor_id",
                        location="query",
                        data_type="string",
                        is_required=True,
                    )
                ],
            )
        ],
        initial_rules=[
            RuleInput(
                metric_key="pressure_psi",
                name="High Pressure",
                operator=">",
                threshold=4000.0,
                severity="CRITICAL",
                message="Overpressure hazard",
            )
        ],
    )

    resp = create_workspace_source(
        workspace_id=ws_id, payload=payload, session=mock_session
    )
    assert resp.name == "Custom SCADA"
    assert resp.auth_type == "bearer"
    assert resp.endpoints_count == 1
    assert mock_session.add.called
    assert mock_session.commit.called


def test_create_workspace_rule():
    """Verify creating or appending a safety rule to a workspace metric."""
    mock_session = MagicMock()
    ws_id = uuid.uuid4()
    ws = Workspace(id=ws_id, name="Test WS", slug="test-ws", created_by=uuid.uuid4())
    mock_session.scalars.return_value.first.side_effect = [ws, None]

    payload = RuleInput(
        metric_key="temp_c",
        name="Temperature Guard",
        operator=">",
        threshold=85.0,
        severity="WARNING",
        message="Temperature elevated",
        unit="C",
    )

    resp = create_workspace_rule(
        workspace_id=ws_id, payload=payload, session=mock_session
    )
    assert resp.metric == "temp_c"
    assert resp.threshold == 85.0
    assert resp.severity == "WARNING"
    assert mock_session.commit.called


def test_create_source_endpoint():
    """Verify creating an endpoint directly attached to an API source."""
    mock_session = MagicMock()
    source_id = uuid.uuid4()
    source = APISource(id=source_id, workspace_id=uuid.uuid4(), name="API Ninjas", base_url="https://api.api-ninjas.com")
    mock_session.scalars.return_value.first.return_value = source

    payload = CreateEndpointRequest(
        operation_key="get_inflation_rate",
        name="Inflation Rate",
        http_method="GET",
        path="/v1/inflation",
        parameters=[ParameterInput(name="country", location="query", data_type="string", is_required=True)],
    )

    resp = create_source_endpoint(source_id=source_id, payload=payload, session=mock_session)
    assert resp.operation_key == "get_inflation_rate"
    assert resp.api_source_id == source_id
    assert resp.path == "/v1/inflation"
    assert mock_session.commit.called


def test_delete_api_source():
    """Verify deleting an API source and cascading to its related items."""
    mock_session = MagicMock()
    source_id = uuid.uuid4()
    source = APISource(id=source_id, workspace_id=uuid.uuid4(), name="API Ninjas", base_url="https://api.api-ninjas.com")
    mock_session.scalars.return_value.first.return_value = source
    mock_session.scalars.return_value.all.return_value = []

    res = delete_api_source(source_id=source_id, session=mock_session)
    assert res["status"] == "deleted"
    assert res["name"] == "API Ninjas"
    assert mock_session.execute.called
    assert mock_session.commit.called
