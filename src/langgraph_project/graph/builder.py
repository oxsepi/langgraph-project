from langgraph_project.connectors.manager import APIManager
from langgraph_project.graph.multi_api_builder import (
    build_multi_api_graph,
)


def build_api_graph(
    manager: APIManager,
    api_name: str,
):
    """Build a graph that fetches data from one API."""

    if not manager.registry.contains(api_name):
        raise ValueError(f"Unknown API source: {api_name!r}.")

    return build_multi_api_graph(
        manager=manager,
        api_names=[api_name],
    )