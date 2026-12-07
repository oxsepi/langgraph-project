from __future__ import annotations

import os
from typing import Any, Mapping

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_openai import ChatOpenAI

from langgraph_project.application.secrets import EnvSecretProvider, SecretProvider

PROVIDER_PRESETS: dict[str, dict[str, Any]] = {
    "lm_studio": {
        "label": "LM Studio (Local)",
        "base_url": "http://127.0.0.1:1234/v1",
        "default_model": "qwen2.5-coder-7b-instruct",
        "requires_api_key": False,
        "default_secret_ref": None,
    },
    "ollama": {
        "label": "Ollama (Local)",
        "base_url": "http://127.0.0.1:11434/v1",
        "default_model": "qwen2.5:7b",
        "requires_api_key": False,
        "default_secret_ref": None,
    },
    "gemini": {
        "label": "Google Gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "default_model": "gemini-2.5-flash",
        "requires_api_key": True,
        "default_secret_ref": "GEMINI_API_KEY",
    },
    "groq": {
        "label": "Groq Cloud",
        "base_url": "https://api.groq.com/openai/v1",
        "default_model": "llama-3.3-70b-versatile",
        "requires_api_key": True,
        "default_secret_ref": "GROQ_API_KEY",
    },
    "openrouter": {
        "label": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "google/gemini-2.5-flash",
        "requires_api_key": True,
        "default_secret_ref": "OPENROUTER_API_KEY",
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
        "requires_api_key": True,
        "default_secret_ref": "OPENAI_API_KEY",
    },
    "custom": {
        "label": "Custom OpenAI-Compatible",
        "base_url": "http://127.0.0.1:1234/v1",
        "default_model": "gpt-4o-mini",
        "requires_api_key": False,
        "default_secret_ref": "CUSTOM_LLM_API_KEY",
    },
}


def normalize_llm_config(raw: Mapping[str, Any] | None) -> dict[str, Any]:
    """Normalize a workspace llm_config dict into canonical non-secret settings."""
    cfg = dict(raw) if isinstance(raw, Mapping) else {}
    provider = str(cfg.get("provider") or "lm_studio").strip().lower()
    if provider not in PROVIDER_PRESETS:
        provider = "lm_studio"

    preset = PROVIDER_PRESETS[provider]
    default_base = (
        os.getenv("LOCAL_LLM_BASE_URL") or preset["base_url"]
        if provider == "lm_studio"
        else preset["base_url"]
    )
    default_model = (
        os.getenv("LOCAL_LLM_MODEL") or preset["default_model"]
        if provider == "lm_studio"
        else preset["default_model"]
    )

    base_url = str(cfg.get("base_url") or default_base).strip()
    model_name = str(cfg.get("model_name") or default_model).strip()

    raw_temp = cfg.get("temperature", 0.0)
    try:
        temperature = max(0.0, min(float(raw_temp), 2.0))
    except (TypeError, ValueError):
        temperature = 0.0

    secret_ref_raw = cfg.get("api_key_secret_ref")
    secret_ref = (
        str(secret_ref_raw).strip()
        if secret_ref_raw and str(secret_ref_raw).strip()
        else preset["default_secret_ref"]
    )

    return {
        "provider": provider,
        "model_name": model_name,
        "base_url": base_url,
        "temperature": temperature,
        "api_key_secret_ref": secret_ref,
    }


def has_configured_secret(
    secret_ref: str | None,
    *,
    secret_provider: SecretProvider | None = None,
) -> bool:
    if not secret_ref or not str(secret_ref).strip():
        return False
    provider = secret_provider or EnvSecretProvider()
    try:
        provider.get_secret(str(secret_ref).strip())
        return True
    except Exception:
        return False


def build_chat_model(
    llm_config: Mapping[str, Any] | None = None,
    *,
    api_key_override: str | None = None,
    secret_provider: SecretProvider | None = None,
) -> BaseChatModel:
    """Build a LangChain chat model dynamically from workspace LLM configuration."""
    normalized = normalize_llm_config(llm_config)
    provider = normalized["provider"]
    preset = PROVIDER_PRESETS[provider]
    model_name = normalized["model_name"]
    base_url = normalized["base_url"]
    temperature = normalized["temperature"]
    secret_ref = normalized["api_key_secret_ref"]

    resolved_key: str | None = None
    if api_key_override and api_key_override.strip():
        resolved_key = api_key_override.strip()
    elif secret_ref:
        sp = secret_provider or EnvSecretProvider()
        try:
            resolved_key = sp.get_secret(secret_ref).get_secret_value()
        except Exception:
            resolved_key = None

    if preset["requires_api_key"] and not resolved_key:
        raise ValueError(
            f"Provider '{provider}' requires an API key (env ref: {secret_ref or 'API_KEY'})."
        )

    # Prefer native ChatGoogleGenerativeAI for Gemini when installed; otherwise use
    # Google's official OpenAI-compatible endpoint via ChatOpenAI.
    if provider == "gemini":
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI  # type: ignore[import-not-found]

            return ChatGoogleGenerativeAI(
                model=model_name,
                google_api_key=resolved_key,
                temperature=temperature,
            )
        except ImportError:
            return ChatOpenAI(
                base_url=base_url or PROVIDER_PRESETS["gemini"]["base_url"],
                api_key=resolved_key or "",
                model=model_name,
                temperature=temperature,
            )

    return ChatOpenAI(
        base_url=base_url,
        api_key=resolved_key or "local-llm",
        model=model_name,
        temperature=temperature,
    )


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
        api_key="lm-studio",
        model=resolved_model_name,
        temperature=temperature,
    )
