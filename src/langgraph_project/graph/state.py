from __future__ import annotations

import uuid
from typing import Annotated, Any, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


def add_alerts(
    existing: list[dict[str, Any]] | None,
    new: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Reducer that appends newly detected rule alerts to the existing state history."""
    return (existing or []) + (new or [])


class AgentState(TypedDict, total=False):
    """Agent graph state model based on message history, workspace, and structured safety alerts."""
    messages: Annotated[list[BaseMessage], add_messages]
    workspace_id: uuid.UUID
    alerts: Annotated[list[dict[str, Any]], add_alerts]
    has_critical_violation: bool
    plan: list[dict[str, Any]]
    task_results: list[dict[str, Any]]
    current_task: str | None
    current_task_msg_index: int