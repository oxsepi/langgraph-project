from __future__ import annotations

import json
from typing import Any, Callable, Sequence

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import SystemMessage, ToolMessage
from langchain_core.tools import BaseTool

from langgraph_project.graph.state import AgentState
from langgraph_project.processing.rule_engine import RuleDefinition, RuleEvaluator

def create_agent_node(
    model: BaseChatModel,
    tools: list[BaseTool],
    system_prompt: str | None = None,
) -> Callable[[AgentState], dict[str, Any]]:
    model_with_tools = model.bind_tools(tools) if tools else model

    def agent_node(state: AgentState) -> dict[str, Any]:
        messages = list(state.get("messages", []))
        if system_prompt and system_prompt.strip():
            if not messages or not isinstance(messages[0], SystemMessage):
                messages = [SystemMessage(content=system_prompt.strip())] + messages
        response = model_with_tools.invoke(messages)
        return {"messages": [response]}

    return agent_node


def create_data_guard_node(
    rules_by_metric: dict[str, Sequence[RuleDefinition]] | None = None,
) -> Callable[[AgentState], dict[str, Any]]:
    """Node that intercepts ToolMessages, evaluates declarative rules, and enriches payloads with safety alerts."""
    rules = rules_by_metric or {}

    def data_guard_node(state: AgentState) -> dict[str, Any]:
        messages = state.get("messages", [])
        if not messages or not rules:
            return {"messages": []}

        enriched_tool_messages = []
        all_triggered_alerts: list[dict[str, Any]] = []

        # Find trailing ToolMessages
        for msg in reversed(messages):
            if not isinstance(msg, ToolMessage):
                break

            raw_content = msg.content
            payload = None
            if isinstance(raw_content, str):
                try:
                    payload = json.loads(raw_content)
                except Exception:
                    payload = None
            elif isinstance(raw_content, dict):
                payload = dict(raw_content)

            if isinstance(payload, dict):
                alerts = []
                data_layer = payload.get("data") if isinstance(payload.get("data"), dict) else {}
                for metric_key, metric_rules in rules.items():
                    val = None
                    if metric_key in payload:
                        val = payload[metric_key]
                    elif metric_key in data_layer:
                        val = data_layer[metric_key]

                    if val is not None:
                        eval_res = RuleEvaluator.evaluate(metric_key, val, metric_rules)
                        for alert in eval_res.alerts:
                            alerts.append({
                                "rule_id": alert.rule_id,
                                "metric": alert.metric_key,
                                "observed_value": alert.observed_value,
                                "threshold": alert.threshold,
                                "severity": alert.severity,
                                "message": alert.message,
                            })

                if alerts:
                    all_triggered_alerts.extend(alerts)
                    safety_info = {
                        "has_violation": True,
                        "alerts": alerts,
                        "summary": f"SAFETY ALERT: {len(alerts)} threshold violation(s) detected.",
                    }
                    payload["safety_guard"] = safety_info
                    if isinstance(payload.get("data"), dict):
                        payload["data"]["safety_guard"] = safety_info

                    enriched_tool_messages.append(
                        ToolMessage(
                            content=json.dumps(payload, ensure_ascii=False),
                            tool_call_id=msg.tool_call_id,
                            id=msg.id,
                            name=getattr(msg, "name", None),
                        )
                    )

        if enriched_tool_messages:
            enriched_tool_messages.reverse()
            has_crit = any(a["severity"] == "CRITICAL" for a in all_triggered_alerts)
            return {
                "messages": enriched_tool_messages,
                "alerts": all_triggered_alerts,
                "has_critical_violation": has_crit,
            }

        return {"messages": []}

    return data_guard_node