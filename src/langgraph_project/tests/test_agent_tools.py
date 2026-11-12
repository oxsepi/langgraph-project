from __future__ import annotations

import json
import uuid
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from langgraph_project.application.agent_tools import (
    ToolSchemaBuildError,
    create_tool_from_endpoint,
    load_workspace_tools,
)
from langgraph_project.application.api_execution_service import (
    APIExecutionResult,
    APIExecutionService,
)
from langgraph_project.database.models.api_endpoint import (
    APIEndpoint,
    APIEndpointVersion,
    APIParameter,
)
from langgraph_project.database.repositories.endpoint_repository import EndpointRepository

from langgraph_project.application.exceptions import (
    ParameterValidationError,
    ResourceNotActiveError,
)
from langgraph_project.application.secrets import SecretNotFoundError

@pytest.fixture
def workspace_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def get_endpoint() -> tuple[APIEndpoint, APIEndpointVersion]:
    endpoint_id = uuid.uuid4()
    endpoint = APIEndpoint(
        id=endpoint_id,
        operation_key="get_well_pressure",
        name="Get Well Pressure",
        description="Fetch pressure reading for a specific well",
    )
    version = APIEndpointVersion(
        id=uuid.uuid4(),
        endpoint_id=endpoint_id,
        version_number=1,
        http_method="GET",
        path="/wells/{well_id}/pressure",
        timeout_seconds=Decimal("10.00"),
    )
    return endpoint, version


@pytest.fixture
def post_endpoint() -> tuple[APIEndpoint, APIEndpointVersion]:
    endpoint_id = uuid.uuid4()
    endpoint = APIEndpoint(
        id=endpoint_id,
        operation_key="run_simulation",
        name="Run Simulation",
        description="Trigger simulation job",
    )
    version = APIEndpointVersion(
        id=uuid.uuid4(),
        endpoint_id=endpoint_id,
        version_number=1,
        http_method="POST",
        path="/simulations/run",
        timeout_seconds=Decimal("15.00"),
        request_body_schema={"type": "object"},
    )
    return endpoint, version


def test_create_tool_generates_comprehensive_description_and_schema(
    workspace_id, get_endpoint
):
    endpoint, version = get_endpoint
    parameters = [
        APIParameter(
            name="well_id",
            location="path",
            data_type="string",
            is_required=True,
            description="Unique well identifier",
        ),
        APIParameter(
            name="limit",
            location="query",
            data_type="integer",
            is_required=False,
            default_value=10,
            description="Max items",
        ),
    ]

    mock_service = MagicMock(spec=APIExecutionService)
    tool = create_tool_from_endpoint(
        endpoint=endpoint,
        version=version,
        parameters=parameters,
        workspace_id=workspace_id,
        execution_service=mock_service,
    )

    assert tool.name == "get_well_pressure"
    assert "HTTP Method: GET" in tool.description
    assert "Path: /wells/{well_id}/pressure" in tool.description
    assert "well_id (path, string, required)" in tool.description
    assert "limit (query, integer, optional, default=10)" in tool.description
    assert "well_id" in tool.args_schema.model_fields
    assert "limit" in tool.args_schema.model_fields
    assert "body" not in tool.args_schema.model_fields


def test_post_tool_separates_body_from_parameters_during_execution(
    workspace_id, post_endpoint
):
    endpoint, version = post_endpoint
    parameters = [
        APIParameter(
            name="profile",
            location="query",
            data_type="string",
            is_required=False,
            default_value="default",
            description="Profile name",
        ),
    ]

    mock_service = MagicMock(spec=APIExecutionService)
    mock_service.execute.return_value = APIExecutionResult(
        execution_id=uuid.uuid4(),
        status="succeeded",
        data={"job_id": 999},
        http_status=201,
    )

    tool = create_tool_from_endpoint(
        endpoint=endpoint,
        version=version,
        parameters=parameters,
        workspace_id=workspace_id,
        execution_service=mock_service,
    )

    assert "body" in tool.args_schema.model_fields
    assert "Request Body: Accepts a 'body' JSON object" in tool.description

    payload = {"depth": 3500, "pressure": 4200}
    raw_response = tool.invoke({"profile": "high_precision", "body": payload})
    response_data = json.loads(raw_response)

    assert response_data["status"] == "success"
    assert response_data["data"] == {"job_id": 999}

    mock_service.execute.assert_called_once_with(
        workspace_id=workspace_id,
        endpoint_id=endpoint.id,
        parameters={"profile": "high_precision"},
        json_body=payload,
    )


def test_duplicate_parameter_names_raise_tool_schema_error(
    workspace_id, get_endpoint
):
    endpoint, version = get_endpoint
    parameters = [
        APIParameter(
            name="id",
            location="path",
            data_type="string",
            is_required=True,
        ),
        APIParameter(
            name="id",
            location="query",
            data_type="string",
            is_required=False,
        ),
    ]

    mock_service = MagicMock(spec=APIExecutionService)
    with pytest.raises(ToolSchemaBuildError, match="Duplicate parameter name 'id'"):
        create_tool_from_endpoint(
            endpoint=endpoint,
            version=version,
            parameters=parameters,
            workspace_id=workspace_id,
            execution_service=mock_service,
        )


def test_unsupported_data_type_raises_tool_schema_error(
    workspace_id, get_endpoint
):
    endpoint, version = get_endpoint
    parameters = [
        APIParameter(
            name="custom_param",
            location="query",
            data_type="unknown_binary_type",
            is_required=False,
        ),
    ]

    mock_service = MagicMock(spec=APIExecutionService)
    with pytest.raises(ToolSchemaBuildError, match="Unsupported data_type"):
        create_tool_from_endpoint(
            endpoint=endpoint,
            version=version,
            parameters=parameters,
            workspace_id=workspace_id,
            execution_service=mock_service,
        )


def test_reserved_body_parameter_name_raises_tool_schema_error(
    workspace_id, post_endpoint
):
    endpoint, version = post_endpoint
    parameters = [
        APIParameter(
            name="body",
            location="query",
            data_type="string",
            is_required=False,
        ),
    ]

    mock_service = MagicMock(spec=APIExecutionService)
    with pytest.raises(ToolSchemaBuildError, match="conflicts with the reserved payload field"):
        create_tool_from_endpoint(
            endpoint=endpoint,
            version=version,
            parameters=parameters,
            workspace_id=workspace_id,
            execution_service=mock_service,
        )


def test_load_workspace_tools_skips_endpoints_without_active_version(workspace_id):
    mock_session = MagicMock()
    mock_service = MagicMock(spec=APIExecutionService)
    mock_repo = MagicMock(spec=EndpointRepository)

    endpoint_with_version = APIEndpoint(
        id=uuid.uuid4(),
        operation_key="valid_op",
        name="Valid",
        description="Has active version",
    )
    endpoint_without_version = APIEndpoint(
        id=uuid.uuid4(),
        operation_key="inactive_op",
        name="Inactive",
        description="Has no active version",
    )

    version = APIEndpointVersion(
        id=uuid.uuid4(),
        endpoint_id=endpoint_with_version.id,
        version_number=1,
        http_method="GET",
        path="/valid",
        timeout_seconds=Decimal("5.0"),
    )

    mock_repo.list_available_by_workspace.return_value = [
        endpoint_with_version,
        endpoint_without_version,
    ]
    mock_repo.get_active_version.side_effect = lambda ep_id: (
        version if ep_id == endpoint_with_version.id else None
    )
    mock_repo.list_parameters.return_value = []

    tools = load_workspace_tools(
        session=mock_session,
        workspace_id=workspace_id,
        execution_service=mock_service,
        endpoint_repository_factory=lambda session: mock_repo,
    )

    assert len(tools) == 1
    assert tools[0].name == "valid_op"
    mock_repo.list_available_by_workspace.assert_called_once_with(workspace_id)


def test_load_workspace_tools_empty_when_no_endpoints(workspace_id):
    mock_session = MagicMock()
    mock_service = MagicMock(spec=APIExecutionService)
    mock_repo = MagicMock(spec=EndpointRepository)
    mock_repo.list_available_by_workspace.return_value = []

    tools = load_workspace_tools(
        session=mock_session,
        workspace_id=workspace_id,
        execution_service=mock_service,
        endpoint_repository_factory=lambda session: mock_repo,
    )

    assert tools == []
    mock_repo.get_active_version.assert_not_called()




def test_tool_catches_parameter_validation_error_and_marks_retryable(
    workspace_id, get_endpoint
):
    endpoint, version = get_endpoint
    parameters = [
        APIParameter(
            name="well_id",
            location="path",
            data_type="string",
            is_required=True,
        ),
        APIParameter(
            name="limit",
            location="query",
            data_type="integer",
            is_required=False,
            default_value=10,
            validation_rules={"maximum": 100},
        ),
    ]

    mock_service = MagicMock(spec=APIExecutionService)
    mock_service.execute.side_effect = ParameterValidationError(
        "Parameter 'limit' exceeds its maximum."
    )

    tool = create_tool_from_endpoint(
        endpoint=endpoint,
        version=version,
        parameters=parameters,
        workspace_id=workspace_id,
        execution_service=mock_service,
    )

    raw_response = tool.invoke({"well_id": "W-1", "limit": 500})
    payload = json.loads(raw_response)

    assert payload["status"] == "error"
    assert payload["error_code"] == "PARAMETER_VALIDATION_ERROR"
    assert "exceeds its maximum" in payload["error_message"]
    assert payload["retryable"] is True


def test_tool_sanitizes_secret_not_found_error(workspace_id, get_endpoint):
    endpoint, version = get_endpoint
    mock_service = MagicMock(spec=APIExecutionService)
    mock_service.execute.side_effect = SecretNotFoundError(
        "Secret referenced by environment variable 'SUPER_SECRET_DRILLING_KEY' was not found"
    )

    tool = create_tool_from_endpoint(
        endpoint=endpoint,
        version=version,
        parameters=[],
        workspace_id=workspace_id,
        execution_service=mock_service,
    )

    raw_response = tool.invoke({})
    payload = json.loads(raw_response)

    assert payload["status"] == "error"
    assert payload["error_code"] == "CONFIGURATION_ERROR"
    assert payload["retryable"] is False
    assert "SUPER_SECRET_DRILLING_KEY" not in raw_response