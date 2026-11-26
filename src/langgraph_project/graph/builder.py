from __future__ import annotations

from typing import Sequence

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from langgraph_project.graph.nodes import (
    create_agent_node,
    create_data_guard_node,
    create_synthesizer_node,
)
from langgraph_project.graph.routing import route_agent_output
from langgraph_project.graph.state import AgentState
from langgraph_project.processing.rule_engine import RuleDefinition


def build_agent_graph(
    model: BaseChatModel,
    tools: list[BaseTool],
    *,
    system_prompt: str | None = None,
    rules_by_metric: dict[str, Sequence[RuleDefinition]] | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
):
    builder = StateGraph(AgentState)

    builder.add_node("agent", create_agent_node(model, tools, system_prompt=system_prompt))
    builder.add_node("tools", ToolNode(tools))
    builder.add_node("process_and_guard", create_data_guard_node(rules_by_metric))

    builder.add_edge(START, "agent")
    builder.add_conditional_edges(
        "agent",
        route_agent_output,
        {
            "tools": "tools",
            END: END,
        },
    )
    builder.add_edge("tools", "process_and_guard")
    builder.add_edge("process_and_guard", "agent")

    return builder.compile(checkpointer=checkpointer)