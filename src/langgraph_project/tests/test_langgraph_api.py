
from langgraph_project.connectors.config import APIConfig
from langgraph_project.graph.builder import build_api_graph


def test_langgraph_api_integration():
    config = APIConfig(
        name="jsonplaceholder",
        base_url="https://jsonplaceholder.typicode.com",
    )

    graph = build_api_graph(config)

    result = graph.invoke({"endpoint": "/posts/1"})

    assert result["api_name"] == "jsonplaceholder"
    assert result["status"] == "success"
    assert isinstance(result["data"], dict)
    assert result["data"]["id"] == 1
    assert "title" in result["data"]
