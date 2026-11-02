from typing import Any, Callable

from langgraph_project.connectors.manager import APIManager
from langgraph_project.graph.routing import get_api_request
from langgraph_project.graph.state import APIState


def create_validate_requests_node(
    manager: APIManager,
    allowed_api_names: tuple[str, ...],
) -> Callable[[APIState], dict[str, Any]]:
    """Validate all API requests before execution."""

    def validate_requests(state: APIState) -> dict[str, Any]:
        requests = state.get("requests")

        if not isinstance(requests, list) or not requests:
            raise ValueError("At least one API request is required.")

        normalized_requests = []
        seen_api_names = set()

        for index, request in enumerate(requests):
            if not isinstance(request, dict):
                raise ValueError(
                    f"Request at index {index} must be a dictionary."
                )

            api_name = request.get("api_name")
            endpoint = request.get("endpoint")

            if (
                not isinstance(api_name, str)
                or api_name not in allowed_api_names
                or not manager.registry.contains(api_name)
            ):
                raise ValueError(
                    f"Unknown API source: {api_name!r}. "
                    f"Available sources: {list(allowed_api_names)}"
                )

            if api_name in seen_api_names:
                raise ValueError(
                    f"Duplicate request for API '{api_name}'."
                )

            if not isinstance(endpoint, str) or not endpoint.strip():
                raise ValueError(
                    f"A non-empty endpoint is required for API '{api_name}'."
                )

            method = request.get("method", "GET")

            if not isinstance(method, str) or not method.strip():
                raise ValueError(
                    f"A valid HTTP method is required for API '{api_name}'."
                )

            params = request.get("params")
            headers = request.get("headers")

            if params is not None and not isinstance(params, dict):
                raise ValueError(
                    f"params must be a dictionary for API '{api_name}'."
                )

            if headers is not None and not isinstance(headers, dict):
                raise ValueError(
                    f"headers must be a dictionary for API '{api_name}'."
                )

            normalized_request = {
                **request,
                "api_name": api_name,
                "endpoint": endpoint.strip(),
                "method": method.strip().upper(),
            }

            normalized_requests.append(normalized_request)
            seen_api_names.add(api_name)

        return {"requests": normalized_requests}

    return validate_requests


def create_api_node(
    manager: APIManager,
    api_name: str,
) -> Callable[[APIState], dict[str, Any]]:
    """Create a dedicated fetch node for one API."""

    def fetch_api(state: APIState) -> dict[str, Any]:
        request = get_api_request(state, api_name)

        # This API was not requested in the current execution.
        if request is None:
            return {}

        result = manager.fetch(
            api_name=api_name,
            endpoint=request["endpoint"],
            method=request.get("method", "GET"),
            params=request.get("params"),
            headers=request.get("headers"),
            json_body=request.get("json_body"),
        )

        result_data = result.model_dump(mode="json")

        results = {
            **state.get("results", {}),
            api_name: result_data,
        }

        errors = dict(state.get("errors", {}))

        if result.status == "error":
            errors[api_name] = result_data["error"]
        else:
            errors.pop(api_name, None)

        return {
            "results": results,
            "errors": errors,
        }

    return fetch_api


def create_finalize_node() -> Callable[[APIState], dict[str, Any]]:
    """Calculate the overall status after all API nodes finish."""

    def finalize(state: APIState) -> dict[str, Any]:
        results = state.get("results", {})
        errors = state.get("errors", {})

        if not errors:
            status = "success"
        elif len(errors) == len(results):
            status = "error"
        else:
            status = "partial"

        return {"status": status}

    return finalize