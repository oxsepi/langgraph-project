from __future__ import annotations

import uuid
from typing import Annotated, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict):
    """Agent graph state model based on message history and workspace identifier."""
    messages: Annotated[list[BaseMessage], add_messages]
    workspace_id: uuid.UUID