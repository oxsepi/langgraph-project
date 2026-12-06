from __future__ import annotations

from typing import Any, Literal

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.graph import END

from langgraph_project.graph.state import AgentState

MAX_TOOL_CALL_STEPS = 15


def is_repeated_failing_call(messages: list[Any], next_tool_calls: list[dict[str, Any]]) -> bool:
    """Detect if the agent is stuck in an infinite cycle repeating an identical failing tool call."""
    for tc in next_tool_calls:
        tool_name = tc.get("name")
        tool_args = tc.get("args") or {}

        identical_invocations = 0
        has_permanent_error = False

        for msg in messages:
            if isinstance(msg, AIMessage) and getattr(msg, "tool_calls", None):
                for prev_tc in msg.tool_calls:
                    if prev_tc.get("name") == tool_name and prev_tc.get("args") == tool_args:
                        identical_invocations += 1

            elif isinstance(msg, ToolMessage) and getattr(msg, "name", None) == tool_name:
                content = str(msg.content).lower()
                # Check for non-retryable subscription/auth blockers
                if "premium" in content or "subscription" in content or "unauthorized" in content:
                    has_permanent_error = True

        # If the same tool call with identical arguments has already been executed at least twice
        if identical_invocations >= 2:
            return True

        # If it was executed once and failed due to a premium/auth restriction
        if identical_invocations >= 1 and has_permanent_error:
            return True

    return False


def _has_tool_messages_in_current_turn(messages: list[Any]) -> bool:
    for msg in reversed(messages):
        if isinstance(msg, HumanMessage):
            return False
        if isinstance(msg, ToolMessage):
            return True
    return False


def route_agent_output(state: AgentState) -> Literal["tools", "synthesizer", "__end__"]:
    """Route workflow to tools, synthesizer, or finish, protecting against infinite tool loops."""
    messages = state.get("messages")
    if not messages:
        return END

    last_message = messages[-1]
    if isinstance(last_message, AIMessage) and getattr(last_message, "tool_calls", None):
        tool_calls = last_message.tool_calls

        # 1. Break infinite cycles for repeated identical or non-retryable failing calls
        if is_repeated_failing_call(messages[:-1], tool_calls):
            return "synthesizer"

        # 2. Safety upper bound on total tool steps in a single mission
        ai_tool_messages_count = sum(
            1 for m in messages if isinstance(m, AIMessage) and getattr(m, "tool_calls", None)
        )
        if ai_tool_messages_count >= MAX_TOOL_CALL_STEPS:
            return "synthesizer"

        return "tools"

    # 3. If the agent returned an empty message after tool calls, let synthesizer produce the final summary
    if isinstance(last_message, AIMessage):
        content_text = str(last_message.content or "").strip()
        if not content_text and _has_tool_messages_in_current_turn(messages):
            return "synthesizer"

    return END
