from collections.abc import Sequence

from langgraph.graph import END, START, StateGraph

from langgraph_project.connectors.manager import APIManager
from langgraph_project.graph.nodes import (
    create_api_node,
    create_finalize_node,
    create_validate_requests_node,
)
from langgraph_project.graph.state import APIState


def build_multi_api_graph(
    manager: APIManager,
    api_names: Sequence[str] | None = None,
):
    """Build a graph with one dedicated node per API source."""

    available_names = manager.registry.names

    if not available_names:
        raise ValueError("At least one API source must be registered.")

    selected_names = (
        tuple(api_names)
        if api_names is not None
        else available_names
    )

    if not selected_names:
        raise ValueError("At least one API source must be selected.")

    if len(selected_names) != len(set(selected_names)):
        raise ValueError("Duplicate API names are not allowed.")

    for name in selected_names:
        if not manager.registry.contains(name):
            raise ValueError(f"Unknown API source: {name!r}.")

    builder = StateGraph(APIState)

    builder.add_node(
        "validate_requests",
        create_validate_requests_node(manager, selected_names),
    )

    builder.add_edge(START, "validate_requests")

    previous_node = "validate_requests"

    for index, api_name in enumerate(selected_names):
        node_name = f"fetch_api_{index}"

        builder.add_node(
            node_name,
            create_api_node(manager, api_name),
        )

        builder.add_edge(previous_node, node_name)
        previous_node = node_name

    builder.add_node("finalize", create_finalize_node())
    builder.add_edge(previous_node, "finalize")
    builder.add_edge("finalize", END)

    return builder.compile()