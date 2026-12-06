from __future__ import annotations

import json
from typing import Any, Callable, Sequence

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.config import get_stream_writer
from langgraph.prebuilt import ToolNode

from langgraph_project.database.models.api_field_mapping import APIFieldMapping
from langgraph_project.database.models.metric_definition import MetricDefinition
from langgraph_project.graph.state import AgentState
from langgraph_project.processing.guard_pipeline import DataGuardPipeline
from langgraph_project.processing.rule_engine import RuleDefinition


def _emit_stream_event(payload: dict[str, Any]) -> None:
    """Safely emit a custom LangGraph streaming event if running inside a stream context."""
    try:
        writer = get_stream_writer()
        writer(payload)
    except Exception:
        pass


def _current_turn_round(messages: list[Any]) -> int:
    """Count agent reasoning rounds since the latest HumanMessage."""
    rounds = 1
    for msg in reversed(messages):
        if isinstance(msg, HumanMessage):
            break
        if isinstance(msg, AIMessage):
            rounds += 1
    return rounds


def create_agent_node(
    model: BaseChatModel,
    tools: list[BaseTool],
    system_prompt: str | None = None,
) -> Callable[[AgentState], dict[str, Any]]:
    model_with_tools = model.bind_tools(tools) if tools else model

    def agent_node(state: AgentState) -> dict[str, Any]:
        messages = list(state.get("messages", []))
        plan = state.get("plan") or []

        # Determine whether this pass occurs after tool results in the current turn
        has_tool_results = False
        for m in reversed(messages):
            if isinstance(m, HumanMessage):
                break
            if isinstance(m, ToolMessage):
                has_tool_results = True
                break

        round_num = _current_turn_round(messages)
        _emit_stream_event({
            "event": "node_started",
            "node": "agent",
            "round": round_num,
            "stage": "synthesis" if has_tool_results else "planning",
            "title": (
                f"Agent Synthesis (Round {round_num})"
                if has_tool_results
                else f"Agent Reasoning (Round {round_num})"
            ),
            "detail": (
                "Analyzing tool outputs and synthesizing response..."
                if has_tool_results
                else f"Evaluating prompt against {len(tools)} mounted tool(s)..."
            ),
        })

        if system_prompt and system_prompt.strip():
            if not messages or not isinstance(messages[0], SystemMessage):
                messages = [SystemMessage(content=system_prompt.strip())] + messages

        # The first pass of a turn must call a tool when tools are mounted.
        # Otherwise the model answers from memory and the graph never records
        # a tool call or a returned payload.
        active_model = model_with_tools
        if tools and not has_tool_results:
            try:
                active_model = model.bind_tools(tools, tool_choice="required")
            except TypeError:
                active_model = model_with_tools

        try:
            response = active_model.invoke(messages)
        except Exception:
            if active_model is model_with_tools:
                raise
            response = model_with_tools.invoke(messages)

        tool_calls = getattr(response, "tool_calls", None) or []
        updated_plan = list(plan)
        if tool_calls:
            for idx, tc in enumerate(tool_calls, start=len(updated_plan) + 1):
                updated_plan.append({
                    "id": idx,
                    "tool": tc.get("name"),
                    "args": tc.get("args") or {},
                    "status": "executing",
                })
        elif not tool_calls and updated_plan:
            updated_plan = [{**item, "status": "completed"} for item in updated_plan]

        result: dict[str, Any] = {"messages": [response]}
        if updated_plan:
            result["plan"] = updated_plan
        return result

    return agent_node


def create_tools_node(tools: list[BaseTool]) -> Callable[[AgentState], dict[str, Any]]:
    """Wrap LangGraph ToolNode to emit live start notifications before executing tools."""
    tool_node = ToolNode(tools)

    def tools_node(state: AgentState) -> dict[str, Any]:
        messages = state.get("messages", [])
        tool_calls: list[dict[str, Any]] = []
        if messages and isinstance(messages[-1], AIMessage):
            tool_calls = getattr(messages[-1], "tool_calls", None) or []

        _emit_stream_event({
            "event": "node_started",
            "node": "tools",
            "stage": "tools",
            "title": f"Executing {len(tool_calls)} Tool(s)",
            "tools": [tc.get("name") for tc in tool_calls],
        })
        return tool_node.invoke(state)

    return tools_node


def create_synthesizer_node(
    model: BaseChatModel,
    system_prompt: str | None = None,
) -> Callable[[AgentState], dict[str, Any]]:
    """Node that consolidates all executed tool outputs into a comprehensive, multi-item synthesized response."""

    def synthesizer_node(state: AgentState) -> dict[str, Any]:
        _emit_stream_event({
            "event": "node_started",
            "node": "synthesizer",
            "stage": "synthesis",
            "title": "Response Synthesizer",
            "detail": "Consolidating collected tool outputs into a final response...",
        })

        messages = list(state.get("messages", []))
        plan = state.get("plan", [])

        # Remove trailing unresolved AIMessage with tool_calls (e.g. from loop/limit cutoff)
        # so OpenAI-compatible chat models do not reject dangling tool_calls without ToolMessages.
        while (
            messages
            and isinstance(messages[-1], AIMessage)
            and getattr(messages[-1], "tool_calls", None)
        ):
            messages.pop()

        synthesis_directive = (
            "You are an operational intelligence synthesizer. "
            "All required tool invocations and telemetry for this mission have finished executing.\n\n"
            "SYNTHESIS GUIDELINES:\n"
            "1. Multi-Item Coverage: Synthesize and explicitly present the collected findings for EVERY requested item and entity. "
            "Never drop earlier tool results; synthesize all gathered telemetry into one complete response.\n"
            "2. Structured Presentation: Format your response clearly using bullet points, bold key values, or markdown tables.\n"
            "3. Factuality: Accurately report observed values from the tool results. If any tool returned a restriction or error, explain it clearly.\n"
            "4. Safety Violations: If any safety alerts or critical violations are present, highlight them prominently."
        )
        if system_prompt and system_prompt.strip():
            full_directive = f"{system_prompt.strip()}\n\n{synthesis_directive}"
        else:
            full_directive = synthesis_directive

        if messages and isinstance(messages[0], SystemMessage):
            synthesis_messages = [SystemMessage(content=full_directive)] + messages[1:]
        else:
            synthesis_messages = [SystemMessage(content=full_directive)] + messages

        response = model.invoke(synthesis_messages)

        updated_plan = [
            {**item, "status": "completed"}
            for item in plan
        ] if plan else []

        result: dict[str, Any] = {"messages": [response]}
        if updated_plan:
            result["plan"] = updated_plan
        return result

    return synthesizer_node


def create_data_guard_node(
    rules_by_metric: dict[str, Sequence[RuleDefinition]] | None = None,
    mappings_by_operation: dict[str, Sequence[tuple[APIFieldMapping, MetricDefinition]]] | None = None,
) -> Callable[[AgentState], dict[str, Any]]:
    """Node that intercepts ToolMessages, runs field mapping + unit conversion + rules, and enriches payloads."""
    rules = rules_by_metric or {}
    mappings = mappings_by_operation or {}

    def data_guard_node(state: AgentState) -> dict[str, Any]:
        total_configured = len(rules) + sum(len(v) for v in mappings.values())
        _emit_stream_event({
            "event": "node_started",
            "node": "process_and_guard",
            "stage": "guard",
            "title": "Safety & Data Guard",
            "detail": f"Evaluating outputs against {total_configured} rule/mapping group(s)...",
        })
        messages = state.get("messages", [])
        if not messages or (not rules and not mappings):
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
                guard_out = DataGuardPipeline.evaluate_payload(
                    payload,
                    tool_name=getattr(msg, "name", None),
                    rules_by_metric=rules,
                    mappings_by_operation=mappings,
                )

                if guard_out.alerts:
                    all_triggered_alerts.extend(guard_out.alerts)
                    safety_info = {
                        "has_violation": True,
                        "alerts": guard_out.alerts,
                        "mapped_metrics": guard_out.mapped_metrics,
                        "summary": f"SAFETY ALERT: {len(guard_out.alerts)} threshold violation(s) detected.",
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