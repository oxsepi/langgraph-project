from typing import Any, Literal, NotRequired, TypedDict


class APIError(TypedDict):
    type: str
    message: str


class APIRequest(TypedDict):
    api_name: str
    endpoint: str
    method: NotRequired[str]
    params: NotRequired[dict[str, Any]]
    headers: NotRequired[dict[str, str]]
    json_body: NotRequired[Any]


class APIState(TypedDict, total=False):
    # Input
    requests: list[APIRequest]

    # Intermediate and final results
    results: dict[str, dict[str, Any]]
    errors: dict[str, APIError]

    # Final execution status
    status: Literal["success", "partial", "error"]