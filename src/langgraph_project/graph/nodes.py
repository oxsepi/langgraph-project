from typing import Any, Callable

from langgraph_project.connectors.config import APIConfig
from langgraph_project.connectors.service import APIService
from langgraph_project.graph.state import APIState


def create_api_node(
    config: APIConfig,
) -> Callable[[APIState], dict[str, Any]]:
    """Create a LangGraph node for one configured API."""

    service = APIService(config)

    def fetch_api(state: APIState) -> dict[str, Any]:
        result = service.fetch(state["endpoint"])
        state_update = result.model_dump()
        if result.status == "error":
            state_update.pop("data", None)

        return state_update

    return fetch_api