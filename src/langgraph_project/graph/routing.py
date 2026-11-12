from __future__ import annotations

from typing import Literal

from langchain_core.messages import AIMessage
from langgraph.graph import END

from langgraph_project.graph.state import AgentState


def route_agent_output(state: AgentState) -> Literal["tools", "__end__"]:
    """Route workflow either to tools or to finish the reasoning cycle."""
    messages = state.get("messages")
    if not messages:
        return END

    last_message = messages[-1]
    if isinstance(last_message, AIMessage) and getattr(last_message, "tool_calls", None):
        return "tools"

    return END