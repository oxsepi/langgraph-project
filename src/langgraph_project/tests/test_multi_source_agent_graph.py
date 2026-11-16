from __future__ import annotations

import json
import uuid
from typing import Any, Callable, Sequence

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import BaseTool, tool
from pydantic import Field
import pytest

from langgraph_project.graph.builder import build_agent_graph
from langgraph_project.graph.llm import get_local_chat_model
from langgraph_project.processing.rule_engine import RuleDefinition
from langgraph_project.tests.fixtures.warehouse_catalog import query_simulated_inventory


@tool
def query_rig_inventory(
    category: str = "all",
    min_pressure_psi: float | None = None,
    available_only: bool = True,
) -> str:
    """Query rig base warehouse inventory for equipment, drill bits, and high-pressure seals."""
    res = query_simulated_inventory(
        category=category,
        min_pressure_psi=min_pressure_psi,
        available_only=available_only,
    )
    return json.dumps(res, ensure_ascii=False)


# Mock chat model for automated regression tests
class ScriptedChatModel(BaseChatModel):
    """Test model simulating sequential multi-step AI responses with bind_tools."""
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
def get_drilling_well_pressure(well_id: str) -> str:
    """Fetch real-time downhole pressure telemetry for a specific well ID."""
    simulated_wells = {
        "W-104": {"well_id": "W-104", "pressure_psi": 4450.0, "status": "critical_high", "temperature_c": 112.0},
        "W-102": {"well_id": "W-102", "pressure_psi": 3120.0, "status": "nominal", "temperature_c": 84.0},
    }
    data = simulated_wells.get(well_id, {"well_id": well_id, "pressure_psi": 2800.0, "status": "nominal"})
    return json.dumps(data, ensure_ascii=False)


def test_multi_source_cross_api_reasoning():
    """Verify that the graph correctly handles multi-step tool calls across telemetry and inventory."""
    workspace_id = uuid.uuid4()
    rules = {
        "pressure_psi": [
            RuleDefinition("p_crit", ">", 4000.0, "CRITICAL", "Downhole pressure exceeded safe 4000 PSI limit!"),
        ]
    }

    # Turn 1: Agent decides to check well pressure first
    step1_check_well = AIMessage(
        content="",
        tool_calls=[{
            "name": "get_drilling_well_pressure",
            "args": {"well_id": "W-104"},
            "id": "call_well_1",
            "type": "tool_call",
        }],
    )

    # Turn 2: Agent reads critical pressure and decides to check warehouse for heavy-duty drill bits
    step2_check_inventory = AIMessage(
        content="",
        tool_calls=[{
            "name": "query_rig_inventory",
            "args": {"category": "drill_bit", "min_pressure_psi": 4450.0},
            "id": "call_inv_2",
            "type": "tool_call",
        }],
    )

    # Turn 3: Agent synthesizes both data sources into a final recommendation
    step3_final_report = AIMessage(
        content=(
            "ALERT: Well W-104 has a critical downhole pressure of 4450 PSI. "
            "Inventory check confirmed 2 heavy-duty drill bits available capable of handling this pressure "
            "(8.5 inch PDC Bit 6000 PSI in Rack B-12 and 8.5 inch UHP Bit 10000 PSI in Vault C-01)."
        )
    )

    mock_model = ScriptedChatModel(
        responses=[step1_check_well, step2_check_inventory, step3_final_report]
    )

    graph = build_agent_graph(
        model=mock_model,
        tools=[get_drilling_well_pressure, query_rig_inventory],
        rules_by_metric=rules,
    )

    initial_state = {
        "messages": [HumanMessage(content="Check pressure of well W-104, and if critical, find compatible drill bits in warehouse.")],
        "workspace_id": workspace_id,
    }

    final_state = graph.invoke(initial_state)
    messages = final_state["messages"]

    # Total messages:
    # 1. HumanMessage
    # 2. AIMessage (call well)
    # 3. ToolMessage (well telemetry + Data Guard CRITICAL alert)
    # 4. AIMessage (call inventory)
    # 5. ToolMessage (warehouse response)
    # 6. AIMessage (final synthesis report)
    assert len(messages) == 6

    # Verify Data Guard tagged the first tool response
    well_tool_msg = messages[2]
    assert isinstance(well_tool_msg, ToolMessage)
    well_payload = json.loads(well_tool_msg.content)
    assert well_payload["safety_guard"]["has_violation"] is True
    assert well_payload["safety_guard"]["alerts"][0]["severity"] == "CRITICAL"

    # Verify inventory returned matches
    inv_tool_msg = messages[4]
    assert isinstance(inv_tool_msg, ToolMessage)
    inv_payload = json.loads(inv_tool_msg.content)
    assert inv_payload["matched_count"] == 2

    # Verify final answer
    assert "critical downhole pressure" in messages[5].content.lower()


def run_multi_source_live_demo(
    prompt: str = "Please check the pressure of well W-104. If it is critical, check if we have any drill bits in the warehouse that can handle this pressure.",
):
    """Run interactive multi-source cross-API query with local LM Studio model."""
    workspace_id = uuid.uuid4()
    model = get_local_chat_model()
    tools = [get_drilling_well_pressure, query_rig_inventory]
    rules = {
        "pressure_psi": [
            RuleDefinition("p_crit", ">", 4000.0, "CRITICAL", "Downhole pressure exceeded safe 4000 PSI threshold!"),
        ]
    }

    graph = build_agent_graph(model=model, tools=tools, rules_by_metric=rules)

    initial_state = {
        "messages": [HumanMessage(content=prompt)],
        "workspace_id": workspace_id,
    }

    print("\n" + "=" * 70)
    print("🚀 [Multi-Source Agentic AI Demo: Drilling Telemetry + Rig Warehouse]")
    print(f"📥 User Prompt: {prompt}")
    print("=" * 70)

    try:
        final_state = graph.invoke(initial_state)
    except Exception as exc:
        print(f"\n⚠️ LM Studio Connection Error: {exc}")
        print("💡 Hint: Please launch LM Studio, load Qwen2.5-Coder, and click 'Start Server' on port 1234.")
        return None

    print("\n📋 [Multi-Step Reasoning Trace]:")
    for i, msg in enumerate(final_state["messages"], start=1):
        msg_type = msg.__class__.__name__
        print(f"\n--- Step {i} ({msg_type}) ---")
        if hasattr(msg, "tool_calls") and msg.tool_calls:
            print("🔧 Agent decided to invoke tool(s):")
            for tc in msg.tool_calls:
                print(f"   - Tool: {tc['name']}")
                print(f"   - Arguments: {tc['args']}")
        elif msg_type == "ToolMessage":
            print(f"📦 Tool Output received:\n   {msg.content}")
        else:
            print(f"💬 Agent Response:\n   {msg.content}")

    return final_state


if __name__ == "__main__":
    run_multi_source_live_demo()
