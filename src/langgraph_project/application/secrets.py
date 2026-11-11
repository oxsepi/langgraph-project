from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Protocol, runtime_checkable

from dotenv import dotenv_values
from pydantic import SecretStr


class SecretNotFoundError(LookupError):
    """Raised when a referenced secret is missing or empty."""


@runtime_checkable
class SecretProvider(Protocol):
    """Abstraction for resolving secret references without exposing storage details."""

    def get_secret(self, secret_ref: str) -> SecretStr:
        """Resolve a secret reference and return its value as a SecretStr."""
        ...


class EnvSecretProvider:
    """Resolve secrets from process environment or a local .env file.

    Process environment variables take precedence over values in .env.
    The database stores the variable name, never the secret value.
    """

    def __init__(
        self,
        env_file: str | Path | None = ".env",
        *,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        self._env_file = Path(env_file) if env_file is not None else None
        self._environ = environ

    def _read_dotenv(self) -> dict[str, str | None]:
        if self._env_file is None or not self._env_file.is_file():
            return {}
        return dotenv_values(self._env_file)

    def get_secret(self, secret_ref: str) -> SecretStr:
        if not isinstance(secret_ref, str) or not secret_ref.strip():
            raise ValueError("secret_ref must be a non-empty environment variable name")

        key = secret_ref.strip()
        process_env = os.environ if self._environ is None else self._environ
        value = process_env.get(key)
        if value is None:
            value = self._read_dotenv().get(key)

        if value is None or not value.strip():
            raise SecretNotFoundError(
                f"Secret referenced by environment variable '{key}' was not found"
            )

        return SecretStr(value)
