from __future__ import annotations

import json
import uuid
from typing import Any, Callable, Sequence
from unittest.mock import MagicMock

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import BaseTool, tool
from pydantic import Field

from langgraph_project.graph.builder import build_agent_graph
from langgraph_project.processing.rule_engine import RuleDefinition


class ScriptedChatModel(BaseChatModel):
    """Test model simulating sequential AI responses with bind_tools support."""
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


@tool
def get_sensor_telemetry(well_id: str) -> str:
    """Fetch simulated telemetry for a given well ID."""
    if well_id == "W-CRITICAL":
        return json.dumps({"well_id": "W-CRITICAL", "pressure": 4850.0, "status": "active"})
    return json.dumps({"well_id": "W-NORMAL", "pressure": 3200.0, "status": "active"})


def test_data_guard_enriches_tool_message_on_critical_violation():
    workspace_id = uuid.uuid4()
    rules = {
        "pressure": [
            RuleDefinition("spp_warn", ">", 4000.0, "WARNING", "High pressure warning."),
            RuleDefinition("spp_crit", ">", 4500.0, "CRITICAL", "Critical pressure alert!"),
        ]
    }

    step1_call_tool = AIMessage(
        content="",
        tool_calls=[
            {
                "name": "get_sensor_telemetry",
                "args": {"well_id": "W-CRITICAL"},
                "id": "call_sensor_1",
                "type": "tool_call",
            }
        ],
    )
    step2_final_answer = AIMessage(
        content="CRITICAL ALERT: Well W-CRITICAL has exceeded safe pressure limits."
    )

    mock_model = ScriptedChatModel(responses=[step1_call_tool, step2_final_answer])

    graph = build_agent_graph(
        model=mock_model,
        tools=[get_sensor_telemetry],
        rules_by_metric=rules,
    )

    initial_state = {
        "messages": [HumanMessage(content="Check telemetry for W-CRITICAL")],
        "workspace_id": workspace_id,
    }

    final_state = graph.invoke(initial_state)

    # State messages should contain:
    # 1. HumanMessage
    # 2. AIMessage (tool_call)
    # 3. ToolMessage (enriched by process_and_guard)
    # 4. AIMessage (final answer)
    messages = final_state["messages"]
    assert len(messages) == 4

    tool_msg = messages[2]
    assert isinstance(tool_msg, ToolMessage)
    payload = json.loads(tool_msg.content)

    assert "safety_guard" in payload
    assert payload["safety_guard"]["has_violation"] is True
    assert len(payload["safety_guard"]["alerts"]) == 2
    assert {a["severity"] for a in payload["safety_guard"]["alerts"]} == {"WARNING", "CRITICAL"}

    # Verify structured AgentState fields for frontend and persistence
    assert "alerts" in final_state
    assert len(final_state["alerts"]) == 2
    assert final_state["has_critical_violation"] is True

    # Verify that the model received the enriched ToolMessage in its second call
    model_second_call_context = mock_model.calls[1]
    received_tool_msg = model_second_call_context[-1]
    assert "SAFETY ALERT" in received_tool_msg.content


def test_data_guard_leaves_normal_payload_unmodified():
    workspace_id = uuid.uuid4()
    rules = {
        "pressure": [
            RuleDefinition("spp_crit", ">", 4500.0, "CRITICAL", "Critical pressure alert!"),
        ]
    }

    step1_call_tool = AIMessage(
        content="",
        tool_calls=[
            {
                "name": "get_sensor_telemetry",
                "args": {"well_id": "W-NORMAL"},
                "id": "call_sensor_2",
                "type": "tool_call",
            }
        ],
    )
    step2_final_answer = AIMessage(content="Well W-NORMAL is running nominally.")

    mock_model = ScriptedChatModel(responses=[step1_call_tool, step2_final_answer])

    graph = build_agent_graph(
        model=mock_model,
        tools=[get_sensor_telemetry],
        rules_by_metric=rules,
    )

    initial_state = {
        "messages": [HumanMessage(content="Check telemetry for W-NORMAL")],
        "workspace_id": workspace_id,
    }

    final_state = graph.invoke(initial_state)
    messages = final_state["messages"]
    assert len(messages) == 4

    tool_msg = messages[2]
    assert isinstance(tool_msg, ToolMessage)
    payload = json.loads(tool_msg.content)

    # No safety violation attached
    assert "safety_guard" not in payload
    assert payload["pressure"] == 3200.0
