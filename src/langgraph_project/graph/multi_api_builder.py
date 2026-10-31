
from langgraph.graph import END, START, StateGraph

from langgraph_project.connectors.config import APIConfig
from langgraph_project.graph.nodes import create_api_node
from langgraph_project.graph.state import APIState


def build_multi_api_graph(configs: dict[str, APIConfig]):
    """Build a graph with one dedicated node per API source."""

    if not configs:
        raise ValueError("At least one API source is required.")

    for name, config in configs.items():
        if name != config.name:
            raise ValueError(
                f"Configuration key '{name}' does not match "
                f"API name '{config.name}'."
            )

    builder = StateGraph(APIState)


    def select_api(state: APIState) -> dict:
        api_name = state.get("api_name")

        if not isinstance(api_name, str) or api_name not in configs:
            raise ValueError(
                f"Unknown API source: {api_name!r}. "
                f"Available sources: {list(configs)}"
            )

        endpoint = state.get("endpoint")

        if not isinstance(endpoint, str) or not endpoint.strip():
            raise ValueError(
                "A non-empty endpoint is required."
            )

        return {}


    builder.add_node("select_api", select_api)
    builder.add_edge(START, "select_api")

    routes = {}

    for index, (name, config) in enumerate(configs.items()):
        node_name = f"fetch_api_{index}"

        builder.add_node(node_name, create_api_node(config))
        routes[name] = node_name

    builder.add_conditional_edges(
        "select_api",
        lambda state: state["api_name"],
        routes,
    )

    for node_name in routes.values():
        builder.add_edge(node_name, END)

    return builder.compile()
