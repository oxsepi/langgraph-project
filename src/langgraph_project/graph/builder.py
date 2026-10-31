
from langgraph.graph import END, START, StateGraph

from langgraph_project.connectors.config import APIConfig
from langgraph_project.graph.nodes import create_api_node
from langgraph_project.graph.state import APIState


def build_api_graph(config: APIConfig):
    """Build a graph that fetches data from one API."""

    builder = StateGraph(APIState)

    builder.add_node("fetch_api", create_api_node(config))

    builder.add_edge(START, "fetch_api")
    builder.add_edge("fetch_api", END)

    return builder.compile()
