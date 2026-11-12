from __future__ import annotations

from typing import Any, Callable

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.tools import BaseTool

from langgraph_project.graph.state import AgentState


def create_agent_node(
    model: BaseChatModel,
    tools: list[BaseTool],
) -> Callable[[AgentState], dict[str, Any]]:
    model_with_tools = model.bind_tools(tools) if tools else model

    def agent_node(state: AgentState) -> dict[str, Any]:
        messages = state["messages"]
        response = model_with_tools.invoke(messages)
        return {"messages": [response]}

    return agent_node