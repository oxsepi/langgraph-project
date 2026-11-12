from __future__ import annotations

import uuid
from typing import Any
from langchain_core.runnables import RunnableConfig


def make_thread_config(thread_id: str | uuid.UUID) -> RunnableConfig:
    normalized_id = str(thread_id).strip()
    if not normalized_id:
        raise ValueError("thread_id must be a non-empty string or UUID.")

    return {"configurable": {"thread_id": normalized_id}}