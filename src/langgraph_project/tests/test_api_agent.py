from __future__ import annotations

from decimal import Decimal
import json
from typing import Any, Callable, Sequence
from unittest.mock import MagicMock
import uuid

from fastapi import HTTPException
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import BaseTool
from pydantic import Field
import pytest

from langgraph_project.api.app import app
from langgraph_project.api.routes.agent import execute_agent_query
from langgraph_project.api.schemas import AgentQueryRequest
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
from langgraph_project.processing.rule_engine import RuleDefinition


class ScriptedChatModel(BaseChatModel):
    """Deterministic chat model for API endpoint testing."""
    responses: list[AIMessage]
    calls: list[list[Any]] = Field(default_factory=list)
    bound_tools: list[BaseTool] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted-api-test"

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        **kwargs: Any,
    ) -> ScriptedChatModel:
        self.bound_tools = list(tools)
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls.append(messages)
        if not self.responses:
            raise RuntimeError("No remaining mock responses.")
        next_response = self.responses.pop(0)
        return ChatResult(generations=[ChatGeneration(message=next_response)])


def test_agent_query_openapi_spec():
    """Verify that POST /api/agent/query is present in OpenAPI documentation."""
    schema = app.openapi()
    assert "/api/agent/query" in schema["paths"]
    assert "post" in schema["paths"]["/api/agent/query"]


def test_execute_agent_query_end_to_end():
    """Verify executing agent query endpoint returning structured steps, answer, and safety alerts."""
    workspace_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()
    version_id = uuid.uuid4()

    endpoint = APIEndpoint(
        id=endpoint_id,
        operation_key="get_drilling_well_pressure",
        name="Get Well Downhole Pressure",
        description="Fetch downhole pressure telemetry",
    )
    version = APIEndpointVersion(
        id=version_id,
        endpoint_id=endpoint_id,
        version_number=1,
        http_method="GET",
        path="/wells/{well_id}/pressure",
        timeout_seconds=Decimal("10.0"),
    )
    param = APIParameter(
        name="well_id",
        location="path",
        data_type="string",
        is_required=True,
    )

    mock_session = MagicMock()
    mock_repo = MagicMock(spec=EndpointRepository)
    mock_repo.list_available_by_workspace.return_value = [endpoint]
    mock_repo.get_active_version.return_value = version
    mock_repo.list_parameters.return_value = [param]

    mock_execution_service = MagicMock(spec=APIExecutionService)
    mock_execution_service.execute.return_value = APIExecutionResult(
        execution_id=uuid.uuid4(),
        status="succeeded",
        data={"well_id": "W-104", "pressure_psi": 4450.0, "status": "critical_high"},
    )

    mock_model = ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[{
                    "name": "get_drilling_well_pressure",
                    "args": {"well_id": "W-104"},
                    "id": "call_123",
                }],
            ),
            AIMessage(content="Well W-104 pressure is 4450 PSI, which is critical!"),
        ]
    )

    safety_rules = {
        "pressure_psi": [
            RuleDefinition(
                rule_id="p_crit",
                operator=">",
                threshold=4000.0,
                severity="CRITICAL",
                message="Downhole pressure exceeded safe 4000 PSI threshold!",
            )
        ]
    }

    # 5. Dynamically generate workspace tools
    from langgraph_project.application.agent_tools import load_workspace_tools
    dynamic_tools = load_workspace_tools(
        session=mock_session,
        workspace_id=workspace_id,
        execution_service=mock_execution_service,
        endpoint_repository_factory=lambda _: mock_repo,
    )

    request = AgentQueryRequest(
        prompt="Check pressure of well W-104",
        workspace_id=workspace_id,
    )

    from unittest.mock import patch
    with patch("langgraph_project.api.routes.agent.load_workspace_tools", return_value=dynamic_tools):
        response = execute_agent_query(
            request=request,
            session=mock_session,
            execution_service=mock_execution_service,
            chat_model=mock_model,
            safety_rules=safety_rules,
        )

    assert response.workspace_id == workspace_id
    assert "4450 PSI" in response.answer
    assert response.has_critical_violation is True
    assert len(response.alerts) == 1
    assert response.alerts[0].rule_id == "p_crit"
    assert response.alerts[0].severity == "CRITICAL"

    # Verify execution trace steps
    step_types = [s.step_type for s in response.steps]
    assert "human" in step_types
    assert "tool_call" in step_types
    assert "tool_result" in step_types
    assert "ai_thought" in step_types


def test_execute_agent_query_raises_500_on_failure():
    """Verify endpoint translates unhandled graph exceptions into HTTP 500 error."""
    request = AgentQueryRequest(
        prompt="Check well W-104",
        workspace_id=uuid.uuid4(),
    )
    broken_session = MagicMock()
    broken_session.execute.side_effect = RuntimeError("Fatal DB failure")

    broken_service = MagicMock(spec=APIExecutionService)

    with pytest.raises(HTTPException) as exc_info:
        execute_agent_query(
            request=request,
            session=broken_session,
            execution_service=broken_service,
            chat_model=MagicMock(),
            safety_rules={},
        )

    assert exc_info.value.status_code == 500
    assert "Agent graph execution failed" in exc_info.value.detail
