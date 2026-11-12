from __future__ import annotations

import os
from langchain_openai import ChatOpenAI


def get_local_chat_model(
    *,
    base_url: str | None = None,
    model_name: str | None = None,
    temperature: float = 0.0,
) -> ChatOpenAI:
    """Create and configure a local chat model instance connected to LM Studio (OpenAI-compatible)."""
    resolved_base_url = (
        base_url
        or os.getenv("LOCAL_LLM_BASE_URL")
        or "http://127.0.0.1:1234/v1"
    )
    resolved_model_name = (
        model_name
        or os.getenv("LOCAL_LLM_MODEL")
        or "qwen2.5-coder-7b-instruct"
    )

    return ChatOpenAI(
        base_url=resolved_base_url,
        api_key="lm-studio",  # Local server does not require a real API key
        model=resolved_model_name,
        temperature=temperature,
    )
