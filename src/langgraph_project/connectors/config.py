from __future__ import annotations

from urllib.parse import unquote, urlsplit
import re

_HEADER_NAME_RE = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator


class APIConfig(BaseModel):
    """Validated configuration for one HTTP JSON API."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    base_url: str = Field(min_length=1, max_length=2048)
    timeout: float = Field(default=10.0, gt=0, le=120)
    max_response_bytes: int = Field(default=5_000_000, gt=0, le=100_000_000)
    default_headers: dict[str, str] = Field(default_factory=dict)
    default_params: dict[str, str | int | float | bool] = Field(
        default_factory=dict
    )
    api_key: SecretStr | None = None
    api_key_header: str = Field(default="Authorization", min_length=1)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be empty")
        return value

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("base_url must be an absolute HTTP or HTTPS URL")
        if parsed.username is not None or parsed.password is not None:
            raise ValueError("base_url must not contain user credentials")
        if parsed.query or parsed.fragment or "?" in value or "#" in value:
            raise ValueError("base_url must not contain a query or fragment")
        if any(part in {".", ".."} for part in unquote(parsed.path).split("/")):
            raise ValueError("base_url path must not contain dot segments")
        try:
            parsed.port
        except ValueError as exc:
            raise ValueError("base_url contains an invalid port") from exc
        return value

    @field_validator("api_key_header")
    @classmethod
    def validate_api_key_header(cls, value: str) -> str:
        if not _HEADER_NAME_RE.fullmatch(value):
            raise ValueError("api_key_header must be a valid HTTP header name")
        return value

    @field_validator("default_headers")
    @classmethod
    def validate_default_headers(cls, value: dict[str, str]) -> dict[str, str]:
        for name, header_value in value.items():
            if not _HEADER_NAME_RE.fullmatch(name):
                raise ValueError("default_headers contains an invalid header name")
            if "\r" in header_value or "\n" in header_value:
                raise ValueError("default_headers contains an invalid header value")
        return value
