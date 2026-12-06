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
from langgraph_project.graph.nodes import decompose_prompt_tasks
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


def test_synthesizer_node_connected_and_runs_on_repeated_failing_call():
    """Verify synthesizer is wired into StateGraph and consolidates output when loop-breaker fires."""
    workspace_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()

    endpoint = APIEndpoint(
        id=endpoint_id,
        operation_key="get_premium_quote",
        name="Get Premium Quote",
        description="Fetch premium quote",
    )
    version = APIEndpointVersion(
        id=uuid.uuid4(),
        endpoint_id=endpoint_id,
        version_number=1,
        http_method="GET",
        path="/quote/{symbol}",
        timeout_seconds=Decimal("5.00"),
    )
    params = [
        APIParameter(
            name="symbol",
            location="path",
            data_type="string",
            is_required=True,
        )
    ]

    mock_service = MagicMock(spec=APIExecutionService)
    mock_service.execute.return_value = APIExecutionResult(
        execution_id=uuid.uuid4(),
        status="failed",
        error_code="APIHTTPError",
        error_message="Unauthorized: premium subscription required.",
        http_status=403,
    )

    tool = create_tool_from_endpoint(
        endpoint=endpoint,
        version=version,
        parameters=params,
        workspace_id=workspace_id,
        execution_service=mock_service,
    )

    repeated_call = AIMessage(
        content="",
        tool_calls=[
            {"name": "get_premium_quote", "args": {"symbol": "BTC"}, "id": "call_1", "type": "tool_call"}
        ],
    )
    second_repeated_call = AIMessage(
        content="",
        tool_calls=[
            {"name": "get_premium_quote", "args": {"symbol": "BTC"}, "id": "call_2", "type": "tool_call"}
        ],
    )
    synthesized_answer = AIMessage(
        content="Synthesized summary: get_premium_quote failed because a premium subscription is required."
    )

    mock_model = ScriptedChatModel(responses=[repeated_call, second_repeated_call, synthesized_answer])
    graph = build_agent_graph(mock_model, [tool], system_prompt="Be concise.")

    assert "synthesizer" in graph.nodes

    final_state = graph.invoke({
        "messages": [HumanMessage(content="Get BTC premium quote")],
        "workspace_id": workspace_id,
    })

    # Tool should only have been executed once before loop-breaker routed to synthesizer
    assert mock_service.execute.call_count == 1
    assert final_state["messages"][-1].content == synthesized_answer.content
    assert all(item["status"] == "completed" for item in final_state["plan"])
    # Synthesizer call must not end with a dangling AIMessage(tool_calls=...)
    synth_call_messages = mock_model.calls[-1]
    assert not (
        isinstance(synth_call_messages[-1], AIMessage)
        and getattr(synth_call_messages[-1], "tool_calls", None)
    )


def test_synthesizer_node_runs_when_agent_returns_empty_content_after_tools():
    """If the agent returns empty content after a tool execution, route to synthesizer."""
    workspace_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()

    endpoint = APIEndpoint(
        id=endpoint_id,
        operation_key="get_status",
        name="Get Status",
        description="Fetch system status",
    )
    version = APIEndpointVersion(
        id=uuid.uuid4(),
        endpoint_id=endpoint_id,
        version_number=1,
        http_method="GET",
        path="/status",
        timeout_seconds=Decimal("5.00"),
    )

    mock_service = MagicMock(spec=APIExecutionService)
    mock_service.execute.return_value = APIExecutionResult(
        execution_id=uuid.uuid4(),
        status="succeeded",
        data={"status": "ok", "uptime": 99.9},
        http_status=200,
    )

    tool = create_tool_from_endpoint(
        endpoint=endpoint,
        version=version,
        parameters=[],
        workspace_id=workspace_id,
        execution_service=mock_service,
    )

    mock_model = ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[{"name": "get_status", "args": {}, "id": "call_s1", "type": "tool_call"}],
            ),
            AIMessage(content="   "),
            AIMessage(content="System status is OK with 99.9% uptime."),
        ]
    )
    graph = build_agent_graph(mock_model, [tool])
    final_state = graph.invoke({
        "messages": [HumanMessage(content="Check system status")],
        "workspace_id": workspace_id,
    })

    assert final_state["messages"][-1].content == "System status is OK with 99.9% uptime."
    assert len(mock_model.calls) == 3


def test_decompose_prompt_tasks_handles_numbered_bullets_and_questions():
    numbered = (
        "1-What is the current ETH price?\n"
        "2-What is the current BTC price?\n"
        "3-What is the current ZK price?"
    )
    assert decompose_prompt_tasks(numbered) == [
        "What is the current ETH price?",
        "What is the current BTC price?",
        "What is the current ZK price?",
    ]

    bullets = "- Check weather in Tehran\n- Check weather in Ilam"
    assert decompose_prompt_tasks(bullets) == [
        "Check weather in Tehran",
        "Check weather in Ilam",
    ]

    questions = "What is ETH price? What is BTC price?"
    assert decompose_prompt_tasks(questions) == [
        "What is ETH price?",
        "What is BTC price?",
    ]

    assert decompose_prompt_tasks("What is the current ETH price?") == [
        "What is the current ETH price?"
    ]


def test_plan_and_solve_executes_all_three_subtasks_and_synthesizes():
    """Verify a 3-part numbered prompt is decomposed, executed sequentially, and synthesized."""
    workspace_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()

    endpoint = APIEndpoint(
        id=endpoint_id,
        operation_key="get_crypto_price",
        name="Get Crypto Price",
        description="Fetch live crypto price",
    )
    version = APIEndpointVersion(
        id=uuid.uuid4(),
        endpoint_id=endpoint_id,
        version_number=1,
        http_method="GET",
        path="/v1/cryptoprice",
        timeout_seconds=Decimal("5.00"),
    )
    params = [
        APIParameter(
            name="symbol",
            location="query",
            data_type="string",
            is_required=True,
        )
    ]

    mock_service = MagicMock(spec=APIExecutionService)
    mock_service.execute.side_effect = [
        APIExecutionResult(
            execution_id=uuid.uuid4(),
            status="succeeded",
            data={"symbol": "ETHUSDT", "price": "1440.77"},
            http_status=200,
        ),
        APIExecutionResult(
            execution_id=uuid.uuid4(),
            status="succeeded",
            data={"symbol": "BTCUSDT", "price": "46750.00"},
            http_status=200,
        ),
        APIExecutionResult(
            execution_id=uuid.uuid4(),
            status="succeeded",
            data={"symbol": "ZKUSDT", "price": "0.145"},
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

    mock_model = ScriptedChatModel(
        responses=[
            # Task 1: ETH
            AIMessage(content="", tool_calls=[{"name": "get_crypto_price", "args": {"symbol": "ETHUSDT"}, "id": "c1", "type": "tool_call"}]),
            AIMessage(content="ETH is 1440.77"),
            # Task 2: BTC
            AIMessage(content="", tool_calls=[{"name": "get_crypto_price", "args": {"symbol": "BTCUSDT"}, "id": "c2", "type": "tool_call"}]),
            AIMessage(content="BTC is 46750.00"),
            # Task 3: ZK
            AIMessage(content="", tool_calls=[{"name": "get_crypto_price", "args": {"symbol": "ZKUSDT"}, "id": "c3", "type": "tool_call"}]),
            AIMessage(content="ZK is 0.145"),
            # Final Synthesizer pass
            AIMessage(content="- ETH: $1440.77\n- BTC: $46750.00\n- ZK: $0.145"),
        ]
    )

    graph = build_agent_graph(mock_model, [tool])
    assert "planner" in graph.nodes
    assert "advance_plan" in graph.nodes
    assert "synthesizer" in graph.nodes

    final_state = graph.invoke(
        {
            "messages": [
                HumanMessage(
                    content=(
                        "1-What is the current ETH price?\n"
                        "2-What is the current BTC price?\n"
                        "3-What is the current ZK price?"
                    )
                )
            ],
            "workspace_id": workspace_id,
        },
        config={"recursion_limit": 40},
    )

    assert mock_service.execute.call_count == 3
    plan = final_state["plan"]
    assert len(plan) == 3
    assert all(item["status"] == "completed" for item in plan)
    assert final_state["messages"][-1].content == "- ETH: $1440.77\n- BTC: $46750.00\n- ZK: $0.145"


def test_llm_planner_decomposes_single_line_multi_entity_prompt():
    """When enable_llm_planner=True, a single-line multi-entity prompt is decomposed via LLM."""
    workspace_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()

    endpoint = APIEndpoint(
        id=endpoint_id,
        operation_key="get_crypto_price",
        name="Get Crypto Price",
        description="Fetch live crypto price",
    )
    version = APIEndpointVersion(
        id=uuid.uuid4(),
        endpoint_id=endpoint_id,
        version_number=1,
        http_method="GET",
        path="/v1/cryptoprice",
        timeout_seconds=Decimal("5.00"),
    )
    params = [APIParameter(name="symbol", location="query", data_type="string", is_required=True)]

    mock_service = MagicMock(spec=APIExecutionService)
    mock_service.execute.side_effect = [
        APIExecutionResult(execution_id=uuid.uuid4(), status="succeeded", data={"symbol": "ETHUSDT", "price": "1440"}, http_status=200),
        APIExecutionResult(execution_id=uuid.uuid4(), status="succeeded", data={"symbol": "BTCUSDT", "price": "46750"}, http_status=200),
    ]
    tool = create_tool_from_endpoint(
        endpoint=endpoint,
        version=version,
        parameters=params,
        workspace_id=workspace_id,
        execution_service=mock_service,
    )

    mock_model = ScriptedChatModel(
        responses=[
            # LLM planner output
            AIMessage(content='["Get current ETH price", "Get current BTC price"]'),
            # Task 1
            AIMessage(content="", tool_calls=[{"name": "get_crypto_price", "args": {"symbol": "ETHUSDT"}, "id": "c1", "type": "tool_call"}]),
            AIMessage(content="ETH fetched"),
            # Task 2
            AIMessage(content="", tool_calls=[{"name": "get_crypto_price", "args": {"symbol": "BTCUSDT"}, "id": "c2", "type": "tool_call"}]),
            AIMessage(content="BTC fetched"),
            # Final synthesizer
            AIMessage(content="ETH: $1440, BTC: $46750"),
        ]
    )

    graph = build_agent_graph(mock_model, [tool], enable_llm_planner=True)
    final_state = graph.invoke(
        {
            "messages": [HumanMessage(content="Compare prices for ETH and BTC")],
            "workspace_id": workspace_id,
        },
        config={"recursion_limit": 40},
    )

    assert mock_service.execute.call_count == 2
    assert len(final_state["plan"]) == 2
    assert all(item["status"] == "completed" for item in final_state["plan"])
    assert final_state["messages"][-1].content == "ETH: $1440, BTC: $46750"
