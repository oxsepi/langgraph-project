
from typing import Any, Literal, TypedDict


class APIError(TypedDict):
    type: str
    message: str


class APIState(TypedDict, total=False):
    api_name: str
    endpoint: str

    status: Literal["success", "error"]
    data: dict[str, Any] | list[Any]
    metadata: dict[str, Any]
    error: APIError | None
