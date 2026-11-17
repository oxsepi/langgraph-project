from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock, patch
import uuid

import pytest

from langgraph_project.api.app import app
from langgraph_project.api.routes.workspaces import (
    list_safety_rules,
    list_workspace_endpoints,
    list_workspaces,
)
from langgraph_project.database.models.api_endpoint import (
    APIEndpoint,
    APIEndpointVersion,
)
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
