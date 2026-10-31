
import pytest

from langgraph_project.connectors.config import APIConfig
from langgraph_project.graph.multi_api_builder import build_multi_api_graph


@pytest.fixture
def api_configs():
    return {
        "jsonplaceholder": APIConfig(
            name="jsonplaceholder",
            base_url="https://jsonplaceholder.typicode.com",
        ),
        "dummyjson": APIConfig(
            name="dummyjson",
            base_url="https://dummyjson.com",
        ),
    }


@pytest.mark.parametrize(
    "api_name",
    ["jsonplaceholder", "dummyjson"],
)
def test_multi_api_graph_integration(api_configs, api_name):
    graph = build_multi_api_graph(api_configs)

    result = graph.invoke(
        {
            "api_name": api_name,
            "endpoint": "/posts/1",
        }
    )

    assert result["api_name"] == api_name
    assert result["status"] == "success"
    assert isinstance(result["data"], dict)
    assert result["data"]["id"] == 1
    assert "title" in result["data"]
