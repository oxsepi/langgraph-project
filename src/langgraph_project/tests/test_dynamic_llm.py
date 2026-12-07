from __future__ import annotations

from unittest.mock import MagicMock, patch
import uuid

from langchain_core.messages import AIMessage
from pydantic import SecretStr
import pytest

from langgraph_project.api.routes.workspaces import (
    test_workspace_llm as probe_workspace_llm,
    update_workspace,
)
from langgraph_project.api.schemas import LLMConfigInput, UpdateWorkspaceRequest
from langgraph_project.application.secrets import SecretNotFoundError, SecretProvider
from langgraph_project.database.models.workspace import Workspace
from langgraph_project.graph.llm import (
    PROVIDER_PRESETS,
    build_chat_model,
    normalize_llm_config,
)


class _DictSecrets(SecretProvider):
    def __init__(self, values: dict[str, str] | None = None) -> None:
        self._values = values or {}

    def get_secret(self, secret_ref: str) -> SecretStr:
        if secret_ref not in self._values:
            raise SecretNotFoundError(f"Missing secret: {secret_ref}")
        return SecretStr(self._values[secret_ref])


def test_normalize_llm_config_applies_provider_presets():
    gemini_cfg = normalize_llm_config({"provider": "gemini"})
    assert gemini_cfg["provider"] == "gemini"
    assert gemini_cfg["model_name"] == "gemini-2.5-flash"
    assert gemini_cfg["api_key_secret_ref"] == "GEMINI_API_KEY"
    assert gemini_cfg["base_url"] == PROVIDER_PRESETS["gemini"]["base_url"]

    groq_cfg = normalize_llm_config({"provider": "groq", "temperature": 0.4})
    assert groq_cfg["provider"] == "groq"
    assert groq_cfg["api_key_secret_ref"] == "GROQ_API_KEY"
    assert groq_cfg["temperature"] == 0.4

    # Unknown provider falls back cleanly to lm_studio
    fallback_cfg = normalize_llm_config({"provider": "unknown_xyz"})
    assert fallback_cfg["provider"] == "lm_studio"


def test_build_chat_model_validates_required_api_keys_and_builds_models():
    # Local LM Studio works without API key
    local_model = build_chat_model({"provider": "lm_studio", "model_name": "qwen2.5-coder-7b-instruct"})
    assert local_model is not None

    # Cloud provider without key raises explicit ValueError
    with pytest.raises(ValueError, match="requires an API key"):
        build_chat_model({"provider": "gemini"}, secret_provider=_DictSecrets({}))

    # Cloud provider with key resolves secret cleanly
    gemini_model = build_chat_model(
        {"provider": "gemini", "model_name": "gemini-2.5-flash"},
        secret_provider=_DictSecrets({"GEMINI_API_KEY": "fake-gemini-key"}),
    )
    assert gemini_model is not None

    groq_model = build_chat_model(
        {"provider": "groq", "model_name": "llama-3.3-70b-versatile"},
        api_key_override="fake-groq-key",
    )
    assert groq_model is not None


def test_update_workspace_persists_non_secret_llm_config_and_test_endpoint_works():
    ws_id = uuid.uuid4()
    ws = Workspace(
        id=ws_id,
        name="Ops",
        slug="ops",
        status="active",
        created_by=uuid.uuid4(),
        llm_config={},
    )
    mock_session = MagicMock()
    mock_session.scalars.return_value.first.return_value = ws

    written_secrets: list[tuple[str, str]] = []
    with (
        patch(
            "langgraph_project.api.routes.workspaces._write_secret_to_env",
            side_effect=lambda ref, val: written_secrets.append((ref, val)),
        ),
        patch("langgraph_project.api.routes.workspaces.has_configured_secret", return_value=True),
    ):
        resp = update_workspace(
            ws_id,
            UpdateWorkspaceRequest(
                llm_config=LLMConfigInput(
                    provider="gemini",
                    model_name="gemini-2.5-flash",
                    api_key_value="super-secret-gemini-key",
                )
            ),
            session=mock_session,
        )

    assert written_secrets == [("GEMINI_API_KEY", "super-secret-gemini-key")]
    assert "super-secret-gemini-key" not in str(ws.llm_config)
    assert ws.llm_config["provider"] == "gemini"
    assert resp.llm_config is not None
    assert resp.llm_config.has_api_key is True

    fake_model = MagicMock()
    fake_model.invoke.return_value = AIMessage(content="OK")
    with patch("langgraph_project.api.routes.workspaces.build_chat_model", return_value=fake_model):
        test_resp = probe_workspace_llm(
            ws_id,
            LLMConfigInput(provider="gemini", model_name="gemini-2.5-flash", api_key_value="k"),
            session=mock_session,
        )
    assert test_resp.ok is True
    assert test_resp.reply_preview == "OK"
    assert test_resp.latency_ms is not None
