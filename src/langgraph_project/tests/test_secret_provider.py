from pydantic import SecretStr
import pytest

from langgraph_project.application.secrets import (
    EnvSecretProvider,
    SecretNotFoundError,
)


def test_reads_secret_from_process_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("DRILLING_API_TOKEN", "process-token")
    provider = EnvSecretProvider(env_file=tmp_path / ".env")

    result = provider.get_secret("DRILLING_API_TOKEN")

    assert isinstance(result, SecretStr)
    assert result.get_secret_value() == "process-token"
    assert "process-token" not in str(result)


def test_process_environment_overrides_dotenv(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("DRILLING_API_TOKEN=dotenv-token\n", encoding="utf-8")
    monkeypatch.setenv("DRILLING_API_TOKEN", "process-token")
    provider = EnvSecretProvider(env_file=env_file)

    assert provider.get_secret("DRILLING_API_TOKEN").get_secret_value() == "process-token"


def test_reads_secret_from_dotenv_when_not_in_process_environment(
    monkeypatch, tmp_path
):
    monkeypatch.delenv("DRILLING_API_TOKEN", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("DRILLING_API_TOKEN=dotenv-token\n", encoding="utf-8")
    provider = EnvSecretProvider(env_file=env_file)

    assert provider.get_secret("DRILLING_API_TOKEN").get_secret_value() == "dotenv-token"


def test_missing_secret_raises_clear_error(monkeypatch, tmp_path):
    monkeypatch.delenv("MISSING_API_TOKEN", raising=False)
    provider = EnvSecretProvider(env_file=tmp_path / ".env")

    with pytest.raises(SecretNotFoundError, match="MISSING_API_TOKEN"):
        provider.get_secret("MISSING_API_TOKEN")


@pytest.mark.parametrize("value", ["", "   "])
def test_empty_secret_is_rejected(monkeypatch, tmp_path, value):
    monkeypatch.setenv("EMPTY_API_TOKEN", value)
    provider = EnvSecretProvider(env_file=tmp_path / ".env")

    with pytest.raises(SecretNotFoundError):
        provider.get_secret("EMPTY_API_TOKEN")


def test_empty_reference_is_rejected(tmp_path):
    provider = EnvSecretProvider(env_file=tmp_path / ".env")

    with pytest.raises(ValueError, match="secret_ref"):
        provider.get_secret("   ")


def test_can_disable_dotenv_file(monkeypatch):
    monkeypatch.delenv("SOME_TOKEN", raising=False)
    provider = EnvSecretProvider(env_file=None)

    with pytest.raises(SecretNotFoundError):
        provider.get_secret("SOME_TOKEN")
