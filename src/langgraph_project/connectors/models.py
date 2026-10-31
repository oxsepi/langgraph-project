from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class APIErrorDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: str = Field(min_length=1)
    message: str = Field(min_length=1)


class APIResult(BaseModel):
    """Consistent result envelope returned by APIService."""

    model_config = ConfigDict(extra="forbid")

    api_name: str = Field(min_length=1)
    endpoint: str
    status: Literal["success", "error"]
    data: dict[str, Any] | list[Any] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    error: APIErrorDetail | None = None

    @model_validator(mode="after")
    def validate_status_payload(self) -> "APIResult":
        if self.status == "success" and self.error is not None:
            raise ValueError("successful APIResult must not contain error details")
        if self.status == "error":
            if self.error is None:
                raise ValueError("error APIResult must contain error details")
            if self.data is not None:
                raise ValueError("error APIResult must not contain data")
        return self
