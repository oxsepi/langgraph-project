from __future__ import annotations

from decimal import Decimal
import json
from typing import Any, Callable, Sequence
from unittest.mock import MagicMock
import uuid

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import BaseTool
from pydantic import Field
import pytest

from langgraph_project.application.agent_tools import load_workspace_tools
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
from langgraph_project.graph.builder import build_agent_graph
from langgraph_project.processing.rule_engine import RuleDefinition
from langgraph_project.tests.fixtures.warehouse_catalog import query_simulated_inventory


class ScriptedChatModel(BaseChatModel):
    """Deterministic chat model for multi-step agent trajectory testing."""
    responses: list[AIMessage]
    calls: list[list[Any]] = Field(default_factory=list)
    bound_tools: list[BaseTool] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted-dynamic-test"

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
            raise RuntimeError("No remaining scripted responses available.")
        next_response = self.responses.pop(0)
        return ChatResult(generations=[ChatGeneration(message=next_response)])


def test_dynamic_workspace_agent_end_to_end_multi_source():
    """Verify that multi-source tools synthesize dynamically from database models and run in LangGraph."""
    workspace_id = uuid.uuid4()

    # 1. Database model definition for Telemetry Endpoint
    telemetry_ep_id = uuid.uuid4()
    telemetry_version_id = uuid.uuid4()
    telemetry_endpoint = APIEndpoint(
        id=telemetry_ep_id,
        operation_key="get_drilling_well_pressure",
        name="Get Well Downhole Pressure",
        description="Retrieve downhole pressure and temperature telemetry for a well ID.",
    )
    telemetry_version = APIEndpointVersion(
        id=telemetry_version_id,
        endpoint_id=telemetry_ep_id,
        version_number=1,
        http_method="GET",
        path="/telemetry/wells/{well_id}/pressure",
        timeout_seconds=Decimal("10.0"),
    )
    telemetry_params = [
        APIParameter(
            name="well_id",
            location="path",
            data_type="string",
            is_required=True,
            description="Unique well identifier (e.g. W-104)",
        )
    ]

    # 2. Database model definition for Warehouse Endpoint
    warehouse_ep_id = uuid.uuid4()
    warehouse_version_id = uuid.uuid4()
    warehouse_endpoint = APIEndpoint(
        id=warehouse_ep_id,
        operation_key="query_rig_inventory",
        name="Query Rig Warehouse Inventory",
        description="Query equipment inventory, drill bits, and pressure ratings in the rig warehouse.",
    )
    warehouse_version = APIEndpointVersion(
        id=warehouse_version_id,
        endpoint_id=warehouse_ep_id,
        version_number=1,
        http_method="GET",
        path="/warehouse/inventory",
        timeout_seconds=Decimal("10.0"),
    )
    warehouse_params = [
        APIParameter(
            name="category",
            location="query",
            data_type="string",
            is_required=False,
            default_value="all",
            description="Item category filter (e.g. drill_bit, bop_seal)",
        ),
        APIParameter(
            name="min_pressure_psi",
            location="query",
            data_type="number",
            is_required=False,
            default_value=None,
            description="Minimum pressure rating in PSI",
        ),
        APIParameter(
            name="available_only",
            location="query",
            data_type="boolean",
            is_required=False,
            default_value=True,
            description="Filter only items currently in stock",
        ),
    ]

    # 3. Setup Mock Repository to return database endpoint models
    mock_session = MagicMock()
    mock_repo = MagicMock(spec=EndpointRepository)
    mock_repo.list_available_by_workspace.return_value = [
        telemetry_endpoint,
        warehouse_endpoint,
    ]

    def _get_active_version(ep_id: uuid.UUID):
        if ep_id == telemetry_ep_id:
            return telemetry_version
        if ep_id == warehouse_ep_id:
            return warehouse_version
        return None

    def _list_parameters(version_id: uuid.UUID):
        if version_id == telemetry_version_id:
            return telemetry_params
        if version_id == warehouse_version_id:
            return warehouse_params
        return []

    mock_repo.get_active_version.side_effect = _get_active_version
    mock_repo.list_parameters.side_effect = _list_parameters

    # 4. Setup Mock Execution Service returning structured APIExecutionResult
    mock_execution_service = MagicMock(spec=APIExecutionService)

    def _mock_execute(workspace_id, endpoint_id, parameters=None, json_body=None):
        parameters = parameters or {}
        if endpoint_id == telemetry_ep_id:
            well_id = parameters.get("well_id", "W-104")
            return APIExecutionResult(
                execution_id=uuid.uuid4(),
                status="succeeded",
                data={
                    "well_id": well_id,
                    "pressure_psi": 4450.0,
                    "status": "critical_high",
                    "temperature_c": 112.0,
                },
            )
        if endpoint_id == warehouse_ep_id:
            category = parameters.get("category", "all")
            min_p = parameters.get("min_pressure_psi")
            avail = parameters.get("available_only", True)
            inv_data = query_simulated_inventory(
                category=category,
                min_pressure_psi=min_p,
                available_only=avail,
            )
            return APIExecutionResult(
                execution_id=uuid.uuid4(),
                status="succeeded",
                data=inv_data,
            )
        raise ValueError(f"Unknown endpoint_id: {endpoint_id}")

    mock_execution_service.execute.side_effect = _mock_execute

    # 5. Dynamically load workspace tools from database metadata
    dynamic_tools = load_workspace_tools(
        session=mock_session,
        workspace_id=workspace_id,
        execution_service=mock_execution_service,
        endpoint_repository_factory=lambda _: mock_repo,
    )

    assert len(dynamic_tools) == 2
    tool_names = {t.name for t in dynamic_tools}
    assert "get_drilling_well_pressure" in tool_names
    assert "query_rig_inventory" in tool_names

    # 6. Wire tools with LangGraph agent and declarative safety rules
    safety_rule = RuleDefinition(
        rule_id="p_crit",
        operator=">",
        threshold=4000.0,
        severity="CRITICAL",
        message="Downhole pressure exceeded safe 4000 PSI threshold!",
    )

    step1_tool_call = AIMessage(
        content="",
        tool_calls=[{
            "name": "get_drilling_well_pressure",
            "args": {"well_id": "W-104"},
            "id": "call_telemetry_001",
        }],
    )
    step2_tool_call = AIMessage(
        content="",
        tool_calls=[{
            "name": "query_rig_inventory",
            "args": {"category": "drill_bit", "min_pressure_psi": 4500.0, "available_only": True},
            "id": "call_warehouse_002",
        }],
    )
    step3_final_answer = AIMessage(
        content="Well W-104 pressure is 4450 PSI (Critical). Warehouse has 2 matching bits (BIT-PDC-850-HD and BIT-PDC-850-UHP) available."
    )

    scripted_model = ScriptedChatModel(
        responses=[step1_tool_call, step2_tool_call, step3_final_answer]
    )

    graph = build_agent_graph(
        model=scripted_model,
        tools=dynamic_tools,
        rules_by_metric={"pressure_psi": [safety_rule]},
    )

    # 7. Execute Multi-Source Agent Query
    initial_prompt = "Check pressure of well W-104. If critical, check warehouse for high-pressure drill bits."
    final_state = graph.invoke({
        "messages": [HumanMessage(content=initial_prompt)],
        "workspace_id": workspace_id,
    })

    # 8. Assertions on Execution Flow and State
    messages = final_state["messages"]
    assert len(messages) == 6

    # Step 1: User prompt
    assert isinstance(messages[0], HumanMessage)
    assert messages[0].content == initial_prompt

    # Step 2: Agent calls telemetry tool
    assert isinstance(messages[1], AIMessage)
    assert messages[1].tool_calls[0]["name"] == "get_drilling_well_pressure"

    # Step 3: Tool response enriched with Safety Guard
    assert isinstance(messages[2], ToolMessage)
    telemetry_payload = json.loads(messages[2].content)
    assert telemetry_payload["status"] == "success"
    assert telemetry_payload["data"]["pressure_psi"] == 4450.0
    assert "safety_guard" in telemetry_payload
    assert telemetry_payload["safety_guard"]["has_violation"] is True

    # Step 4: Agent calls warehouse tool based on critical pressure
    assert isinstance(messages[3], AIMessage)
    assert messages[3].tool_calls[0]["name"] == "query_rig_inventory"
    assert messages[3].tool_calls[0]["args"]["min_pressure_psi"] == 4500.0

    # Step 5: Warehouse inventory Tool response
    assert isinstance(messages[4], ToolMessage)
    warehouse_payload = json.loads(messages[4].content)
    assert warehouse_payload["status"] == "success"
    assert warehouse_payload["data"]["matched_count"] == 2

    # Step 6: Final agent synthesis
    assert isinstance(messages[5], AIMessage)
    assert "W-104" in messages[5].content
    assert "BIT-PDC-850-HD" in messages[5].content

    # State level safety tracking
    assert final_state["has_critical_violation"] is True
    assert len(final_state["alerts"]) == 1
    assert final_state["alerts"][0]["rule_id"] == "p_crit"
    assert final_state["alerts"][0]["severity"] == "CRITICAL"
