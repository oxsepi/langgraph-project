from __future__ import annotations

import json
from unittest.mock import MagicMock
import uuid

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from langgraph_project.api.routes.agent import _resolve_prompt_capabilities
from langgraph_project.api.schemas import AgentQueryRequest
from langgraph_project.application.agent_tools import build_propose_rule_tool
from langgraph_project.graph.nodes import create_synthesizer_node


def test_resolve_prompt_capabilities_flags_and_hashtags() -> None:
    ws_id = uuid.uuid4()

    # Default: neither enabled
    req = AgentQueryRequest(prompt="What is Brent oil price?", workspace_id=ws_id)
    cleaned, use_chart, use_rule = _resolve_prompt_capabilities(req)
    assert cleaned == "What is Brent oil price?"
    assert use_chart is False
    assert use_rule is False

    # Hashtags detected and stripped
    req2 = AgentQueryRequest(
        prompt="Alert if oil exceeds 95 #rule #chart",
        workspace_id=ws_id,
    )
    cleaned2, use_chart2, use_rule2 = _resolve_prompt_capabilities(req2)
    assert cleaned2 == "Alert if oil exceeds 95"
    assert use_chart2 is True
    assert use_rule2 is True

    # Explicit boolean flags
    req3 = AgentQueryRequest(
        prompt="Compare ETH and BTC",
        workspace_id=ws_id,
        enable_chart=True,
        enable_rule_proposal=False,
    )
    cleaned3, use_chart3, use_rule3 = _resolve_prompt_capabilities(req3)
    assert cleaned3 == "Compare ETH and BTC"
    assert use_chart3 is True
    assert use_rule3 is False


def test_build_propose_rule_tool_emits_validated_proposal() -> None:
    tool = build_propose_rule_tool(["get_current_oil_price", "panel_data_display"])
    assert tool.name == "propose_monitoring_rule"

    raw_out = tool.invoke(
        {
            "endpoint_operation_key": "get_current_oil_price",
            "source_path": "price",
            "operator": ">=",
            "threshold": 95.0,
            "severity": "critical",
            "message": "Brent oil reached $95",
            "monitor_interval_seconds": 5,  # clamped to 10
            "monitor_parameters": {"type": "brent"},
        }
    )
    parsed = json.loads(raw_out)
    assert parsed["status"] == "proposal_ready"
    prop = parsed["rule_proposal"]
    assert prop["endpoint_operation_key"] == "get_current_oil_price"
    assert prop["source_path"] == "price"
    assert prop["operator"] == ">="
    assert prop["threshold"] == 95.0
    assert prop["severity"] == "CRITICAL"
    assert prop["monitor_interval_seconds"] == 10
    assert prop["monitor_parameters"] == {"type": "brent"}


def test_synthesizer_scopes_to_current_turn_and_appends_rule_proposal() -> None:
    mock_model = MagicMock()
    mock_model.invoke.return_value = AIMessage(
        content="I have prepared a monitoring rule proposal for Brent oil."
    )

    proposal_payload = {
        "status": "proposal_ready",
        "rule_proposal": {
            "endpoint_operation_key": "get_current_oil_price",
            "name": "Brent Oil $95 Alert",
            "source_path": "price",
            "operator": ">=",
            "threshold": 95,
            "severity": "WARNING",
            "message": "Brent oil reached $95",
            "monitor_enabled": True,
            "monitor_interval_seconds": 30,
            "monitor_parameters": {"type": "brent"},
        },
    }

    state = {
        "messages": [
            # Earlier turn that MUST NOT leak into synthesizer prompt
            HumanMessage(content="What is VTI and ETH price?"),
            AIMessage(content="VTI is $356 and ETH is $1452."),
            # Current turn
            HumanMessage(content="Alert me if Brent oil reaches 95"),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "propose_monitoring_rule",
                        "args": {"endpoint_operation_key": "get_current_oil_price"},
                        "id": "tc_1",
                    }
                ],
            ),
            ToolMessage(
                content=json.dumps(proposal_payload),
                tool_call_id="tc_1",
                name="propose_monitoring_rule",
            ),
        ],
        "plan": [],
    }

    synth = create_synthesizer_node(mock_model)
    out = synth(state)

    # Verify old turn messages were NOT sent to synthesizer LLM
    sent_messages = mock_model.invoke.call_args[0][0]
    sent_text = "\n".join(str(m.content) for m in sent_messages)
    assert "VTI" not in sent_text
    assert "ETH" not in sent_text
    assert "Brent oil reaches 95" in sent_text

    # Verify rule-proposal fenced block was deterministically appended
    final_msg = out["messages"][0]
    assert "```rule-proposal" in final_msg.content
    assert '"source_path": "price"' in final_msg.content
