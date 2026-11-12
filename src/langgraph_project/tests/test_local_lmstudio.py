from __future__ import annotations

import json
import uuid
from langchain_core.messages import HumanMessage
from langchain_core.tools import tool
import pytest

from langgraph_project.graph.builder import build_agent_graph
from langgraph_project.graph.llm import get_local_chat_model


@tool
def get_drilling_well_pressure(well_id: str) -> str:
    """Fetch downhole pressure telemetry for a specified well ID."""
    simulated_data = {
        "W-104": {"pressure_psi": 3120.5, "status": "nominal", "temperature_c": 87.4},
        "W-205": {"pressure_psi": 4450.0, "status": "critical_high", "temperature_c": 112.0},
    }
    data = simulated_data.get(well_id, {"pressure_psi": 2800.0, "status": "unknown"})
    return json.dumps({"well_id": well_id, **data}, ensure_ascii=False)


def run_graph_with_lmstudio(query: str = "What is the pressure of well W-104 and is it nominal?"):
    """Execute complete graph using local LM Studio model and display step-by-step ReAct trace."""
    workspace_id = uuid.uuid4()
    model = get_local_chat_model()
    tools = [get_drilling_well_pressure]

    graph = build_agent_graph(model, tools)

    initial_state = {
        "messages": [HumanMessage(content=query)],
        "workspace_id": workspace_id,
    }

    print("\n" + "=" * 60)
    print("🚀 [Graph execution started with local LM Studio model]")
    print(f"📥 User prompt: {query}")
    print("=" * 60)

    try:
        final_state = graph.invoke(initial_state)
    except Exception as exc:
        print(f"\n⚠️ LM Studio connection status: {exc}")
        print("💡 Hint: Please launch LM Studio, load Qwen2.5-Coder model, and click 'Start Server' on port 1234.")
        return None

    print("\n📋 [Graph reasoning steps and messages trace]:")
    for i, msg in enumerate(final_state["messages"], start=1):
        msg_type = msg.__class__.__name__
        print(f"\n--- Step {i} ({msg_type}) ---")
        if hasattr(msg, "tool_calls") and msg.tool_calls:
            print("🔧 Tool invocation requested:")
            for tc in msg.tool_calls:
                print(f"   - Tool name: {tc['name']}")
                print(f"   - Arguments: {tc['args']}")
        elif msg_type == "ToolMessage":
            print(f"📦 Tool response received: {msg.content}")
        else:
            print(f"💬 Agent final response: {msg.content}")

    return final_state


def test_lmstudio_graph_connection():
    """Automated pytest test verifying graph compilation with local model."""
    model = get_local_chat_model()
    tools = [get_drilling_well_pressure]
    graph = build_agent_graph(model, tools)
    assert graph is not None

    try:
        response = model.invoke([HumanMessage(content="ping")])
        assert response is not None
    except Exception as exc:
        pytest.skip(f"LM Studio server is not running on port 1234: {exc}")


if __name__ == "__main__":
    run_graph_with_lmstudio()
