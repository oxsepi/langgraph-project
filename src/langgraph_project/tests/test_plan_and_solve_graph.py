from __future__ import annotations

import json
import uuid
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.language_models.chat_models import BaseChatModel

from langgraph_project.application.agent_tools import create_tool_from_endpoint
from langgraph_project.application.api_execution_service import APIExecutionResult, APIExecutionService
from langgraph_project.database.models.api_endpoint import APIEndpoint, APIEndpointVersion, APIParameter
from langgraph_project.graph.builder import build_agent_graph
from langgraph_project.tests.test_agent_graph import ScriptedChatModel


def test_plan_and_solve_tracks_multi_task_plan():
    workspace_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()

    endpoint = APIEndpoint(
        id=endpoint_id,
        operation_key="get_metric",
        name="Get Metric",
        description="Fetch machine metric reading",
    )
    version = APIEndpointVersion(
        id=uuid.uuid4(),
        endpoint_id=endpoint_id,
        version_number=1,
        http_method="GET",
        path="/metrics/{code}",
        timeout_seconds=Decimal("5.00"),
    )
    params = [
        APIParameter(
            name="code",
            location="path",
            data_type="string",
            is_required=True,
            validation_rules={"auto_uppercase": True},
        )
    ]

    mock_service = MagicMock(spec=APIExecutionService)
    mock_service.execute.side_effect = [
        APIExecutionResult(
            execution_id=uuid.uuid4(),
            status="succeeded",
            data={"value": 120.5},
            http_status=200,
        ),
        APIExecutionResult(
            execution_id=uuid.uuid4(),
            status="succeeded",
            data={"value": 85.0},
            http_status=200,
        ),
    ]

    tool = create_tool_from_endpoint(
        endpoint=endpoint,
        version=version,
        parameters=params,
        workspace_id=workspace_id,
        execution_service=mock_service,
    )

    # Planner decomposes user query into 2 tool calls
    planner_response = AIMessage(
        content="Plan: Fetching metrics for P1 and T2.",
        tool_calls=[
            {"name": "get_metric", "args": {"code": "P1"}, "id": "call_1", "type": "tool_call"},
            {"name": "get_metric", "args": {"code": "T2"}, "id": "call_2", "type": "tool_call"},
        ],
    )
    # Synthesizer produces final consolidated response
    synthesis_response = AIMessage(
        content="Here are the results:\n- P1: 120.5\n- T2: 85.0"
    )

    mock_model = ScriptedChatModel(responses=[planner_response, synthesis_response])
    graph = build_agent_graph(mock_model, [tool])

    final_state = graph.invoke({
        "messages": [HumanMessage(content="Check metrics P1 and T2")],
        "workspace_id": workspace_id,
    })

    assert "plan" in final_state
    plan = final_state["plan"]
    assert len(plan) == 2
    assert plan[0]["tool"] == "get_metric"
    assert plan[0]["args"] == {"code": "P1"}
    assert plan[0]["status"] == "completed"
    assert plan[1]["tool"] == "get_metric"
    assert plan[1]["args"] == {"code": "T2"}
    assert plan[1]["status"] == "completed"

    messages = final_state["messages"]
    assert len(messages) == 5
    assert messages[-1].content == "Here are the results:\n- P1: 120.5\n- T2: 85.0"
