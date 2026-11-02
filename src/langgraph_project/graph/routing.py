from langgraph_project.graph.state import APIRequest, APIState


def get_api_request(
    state: APIState,
    api_name: str,
) -> APIRequest | None:
    """Return the request assigned to an API source."""

    for request in state.get("requests", []):
        if request["api_name"] == api_name:
            return request

    return None