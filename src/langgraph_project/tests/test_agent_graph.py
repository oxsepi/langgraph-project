from __future__ import annotations

import json
import uuid
from typing import Any, Sequence, Callable
from unittest.mock import MagicMock

from langgraph.checkpoint.memory import MemorySaver
import pytest
from langgraph_project.graph.config import make_thread_config

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import BaseTool
from pydantic import Field

from langgraph_project.application.agent_tools import create_tool_from_endpoint
from langgraph_project.application.api_execution_service import (
    APIExecutionResult,
    APIExecutionService,
)
from langgraph_project.application.exceptions import ParameterValidationError

from langgraph_project.database.models.api_endpoint import (
    APIEndpoint,
    APIEndpointVersion,
    APIParameter,
)
from langgraph_project.graph.builder import build_agent_graph


class ScriptedChatModel(BaseChatModel):
    """Mock model simulating sequential AI responses with bind_tools support."""
    responses: list[AIMessage]
    calls: list[list[Any]] = Field(default_factory=list)
    bound_tools: list[BaseTool] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted-mock"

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
            raise RuntimeError("No remaining mock responses available.")
        next_response = self.responses.pop(0)
        return ChatResult(generations=[ChatGeneration(message=next_response)])


def test_agent_graph_completes_full_react_cycle():
    workspace_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()

    endpoint = APIEndpoint(
        id=endpoint_id,
        operation_key="get_pressure",
        name="Get Pressure",
        description="Fetch well pressure",
    )
    version = APIEndpointVersion(
        id=uuid.uuid4(),
        endpoint_id=endpoint_id,
        version_number=1,
        http_method="GET",
        path="/wells/{well_id}/pressure",
    )
    params = [
        APIParameter(
            name="well_id",
            location="path",
            data_type="string",
            is_required=True,
            description="Target well id",
        )
    ]

    mock_service = MagicMock(spec=APIExecutionService)
    mock_service.execute.return_value = APIExecutionResult(
        execution_id=uuid.uuid4(),
        status="succeeded",
        data={"pressure_psi": 3120.5},
        http_status=200,
    )

    tool = create_tool_from_endpoint(
        endpoint=endpoint,
        version=version,
        parameters=params,
        workspace_id=workspace_id,
        execution_service=mock_service,
    )

    step1_call_tool = AIMessage(
        content="",
        tool_calls=[
            {
                "name": "get_pressure",
                "args": {"well_id": "W-104"},
                "id": "call_12345",
                "type": "tool_call",
            }
        ],
    )
    step2_final_answer = AIMessage(
        content="The current pressure for well W-104 is 3120.5 PSI."
    )

    mock_model = ScriptedChatModel(
        responses=[step1_call_tool, step2_final_answer]
    )

    graph = build_agent_graph(mock_model, [tool])

    assert mock_model.bound_tools == [tool]

    initial_state = {
        "messages": [HumanMessage(content="What is the pressure of well W-104?")],
        "workspace_id": workspace_id,
    }

    final_state = graph.invoke(initial_state)

    messages = final_state["messages"]
    assert len(messages) == 4
    assert isinstance(messages[0], HumanMessage)
    assert isinstance(messages[1], AIMessage)
    assert isinstance(messages[2], ToolMessage)
    assert isinstance(messages[3], AIMessage)

    tool_output = json.loads(messages[2].content)
    assert tool_output["status"] == "success"
    assert tool_output["data"] == {"pressure_psi": 3120.5}

    assert messages[3].content == "The current pressure for well W-104 is 3120.5 PSI."

    mock_service.execute.assert_called_once_with(
        workspace_id=workspace_id,
        endpoint_id=endpoint_id,
        parameters={"well_id": "W-104"},
        json_body=None,
    )


def test_agent_graph_finishes_immediately_if_no_tool_called():
    workspace_id = uuid.uuid4()
    mock_model = ScriptedChatModel(
        responses=[AIMessage(content="Hello! How can I help you?")]
    )

    graph = build_agent_graph(mock_model, [])
    final_state = graph.invoke({
        "messages": [HumanMessage(content="Hi")],
        "workspace_id": workspace_id,
    })

    messages = final_state["messages"]
    assert len(messages) == 2
    assert messages[-1].content == "Hello! How can I help you?"





def test_agent_graph_persists_memory_across_multiple_turns_in_same_thread():
    workspace_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()

    endpoint = APIEndpoint(
        id=endpoint_id,
        operation_key="get_temperature",
        name="Get Temperature",
        description="Fetch well temperature",
    )
    version = APIEndpointVersion(
        id=uuid.uuid4(),
        endpoint_id=endpoint_id,
        version_number=1,
        http_method="GET",
        path="/wells/{well_id}/temp",
    )
    params = [
        APIParameter(
            name="well_id",
            location="path",
            data_type="string",
            is_required=True,
        )
    ]

    mock_service = MagicMock(spec=APIExecutionService)
    mock_service.execute.return_value = APIExecutionResult(
        execution_id=uuid.uuid4(),
        status="succeeded",
        data={"temp_c": 85.0},
        http_status=200,
    )

    tool = create_tool_from_endpoint(
        endpoint=endpoint,
        version=version,
        parameters=params,
        workspace_id=workspace_id,
        execution_service=mock_service,
    )

    # First turn responses (tool call + first answer) and second turn (answer using previous memory)
    turn1_tool_call = AIMessage(
        content="",
        tool_calls=[
            {
                "name": "get_temperature",
                "args": {"well_id": "W-10"},
                "id": "call_temp_1",
                "type": "tool_call",
            }
        ],
    )
    turn1_answer = AIMessage(content="Temperature of W-10 is 85.0 C.")
    turn2_answer = AIMessage(content="Yes, 85.0 C is within the normal range for W-10.")

    mock_model = ScriptedChatModel(
        responses=[turn1_tool_call, turn1_answer, turn2_answer]
    )

    checkpointer = MemorySaver()
    graph = build_agent_graph(mock_model, [tool], checkpointer=checkpointer)
    thread_config = make_thread_config("thread-well-monitoring-1")

    # First conversation turn
    state_turn_1 = graph.invoke(
        {
            "messages": [HumanMessage(content="Check temperature of W-10")],
            "workspace_id": workspace_id,
        },
        config=thread_config,
    )
    assert len(state_turn_1["messages"]) == 4

    # Second conversation turn on the same thread_id (without re-sending prior messages)
    state_turn_2 = graph.invoke(
        {
            "messages": [HumanMessage(content="Is that temperature normal?")],
        },
        config=thread_config,
    )

    # Full history should contain 6 messages (4 from first turn + 1 user message + 1 new answer)
    assert len(state_turn_2["messages"]) == 6
    assert state_turn_2["messages"][-1].content == "Yes, 85.0 C is within the normal range for W-10."

    # Verify that during the third model call, all 5 prior messages were passed as context
    assert len(mock_model.calls[2]) == 5
    assert mock_model.calls[2][0].content == "Check temperature of W-10"
    assert mock_model.calls[2][-1].content == "Is that temperature normal?"


def test_different_threads_have_isolated_memory():
    workspace_id = uuid.uuid4()
    mock_model = ScriptedChatModel(
        responses=[
            AIMessage(content="Response for Thread A"),
            AIMessage(content="Response for Thread B"),
        ]
    )

    checkpointer = MemorySaver()
    graph = build_agent_graph(mock_model, [], checkpointer=checkpointer)

    config_a = make_thread_config("thread-A")
    config_b = make_thread_config("thread-B")

    state_a = graph.invoke(
        {"messages": [HumanMessage(content="Hello from A")], "workspace_id": workspace_id},
        config=config_a,
    )
    state_b = graph.invoke(
        {"messages": [HumanMessage(content="Hello from B")], "workspace_id": workspace_id},
        config=config_b,
    )

    assert len(state_a["messages"]) == 2
    assert len(state_b["messages"]) == 2
    # Ensure Thread A messages did not leak into Thread B context
    assert len(mock_model.calls[1]) == 1
    assert mock_model.calls[1][0].content == "Hello from B"


def test_make_thread_config_rejects_empty_id():
    with pytest.raises(ValueError, match="thread_id"):
        make_thread_config("   ")



def test_agent_graph_recovers_from_validation_error_and_retries_tool():
    workspace_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()

    endpoint = APIEndpoint(
        id=endpoint_id,
        operation_key="get_logs",
        name="Get Logs",
        description="Fetch drilling logs",
    )
    version = APIEndpointVersion(
        id=uuid.uuid4(),
        endpoint_id=endpoint_id,
        version_number=1,
        http_method="GET",
        path="/logs",
    )
    params = [
        APIParameter(
            name="limit",
            location="query",
            data_type="integer",
            is_required=True,
            validation_rules={"maximum": 100},
        )
    ]

    mock_service = MagicMock(spec=APIExecutionService)
    mock_service.execute.side_effect = [
        ParameterValidationError("Parameter 'limit' exceeds its maximum."),
        APIExecutionResult(
            execution_id=uuid.uuid4(),
            status="succeeded",
            data={"logs": ["log1", "log2"]},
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

    
    attempt_1 = AIMessage(
        content="",
        tool_calls=[
            {"name": "get_logs", "args": {"limit": 500}, "id": "call_1", "type": "tool_call"}
        ],
    )
    attempt_2 = AIMessage(
        content="",
        tool_calls=[
            {"name": "get_logs", "args": {"limit": 100}, "id": "call_2", "type": "tool_call"}
        ],
    )
    final_answer = AIMessage(content="Here are the 2 drilling logs.")

    mock_model = ScriptedChatModel(responses=[attempt_1, attempt_2, final_answer])
    graph = build_agent_graph(mock_model, [tool])

    final_state = graph.invoke({
        "messages": [HumanMessage(content="Get me the latest logs")],
        "workspace_id": workspace_id,
    })

    messages = final_state["messages"]
    assert len(messages) == 6
    first_tool_msg = json.loads(messages[2].content)
    second_tool_msg = json.loads(messages[4].content)

    assert first_tool_msg["status"] == "error"
    assert first_tool_msg["error_code"] == "PARAMETER_VALIDATION_ERROR"
    assert second_tool_msg["status"] == "success"
    assert messages[-1].content == "Here are the 2 drilling logs."
    assert mock_service.execute.call_count == 2