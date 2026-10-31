
import pytest

from langgraph_project.connectors.config import APIConfig
from langgraph_project.connectors.exceptions import (
    APIConnectionError,
    APIHTTPError,
    APIResponseError,
)
from langgraph_project.connectors.http_client import HTTPAPIClient
from langgraph_project.graph.multi_api_builder import (
    build_multi_api_graph,
)


@pytest.fixture
def graph():
    config = APIConfig(
        name="test_api",
        base_url="https://example.com",
        timeout=5,
    )

    return build_multi_api_graph({"test_api": config})


def test_unknown_api_is_rejected(graph):
    with pytest.raises(ValueError, match="Unknown API source"):
        graph.invoke({
            "api_name": "missing_api",
            "endpoint": "/posts/1",
        })


def test_empty_endpoint_is_rejected(graph):
    with pytest.raises(ValueError, match="endpoint"):
        graph.invoke({
            "api_name": "test_api",
            "endpoint": "",
        })


@pytest.mark.parametrize(
    "api_error",
    [
        APIConnectionError("Simulated connection failure"),
        APIHTTPError(503, "Simulated HTTP failure"),
        APIResponseError("Simulated invalid JSON"),
    ],
    ids=["connection", "http", "response"],
)
def test_api_errors_return_standard_state(
    graph, monkeypatch, api_error
):
    def fail_request(self, *args, **kwargs):
        raise api_error

    monkeypatch.setattr(
        HTTPAPIClient,
        "request_json",
        fail_request,
    )

    result = graph.invoke({
        "api_name": "test_api",
        "endpoint": "/posts/1",
    })

    assert result["status"] == "error"
    assert result["api_name"] == "test_api"
    assert result["endpoint"] == "/posts/1"
    assert result["error"]["type"] == type(api_error).__name__
    assert result["error"]["message"] == str(api_error)
    assert "data" not in result


def test_success_uses_standard_state(graph, monkeypatch):
    def fake_request(self, *args, **kwargs):
        return {"id": 1, "title": "Test post"}

    monkeypatch.setattr(
        HTTPAPIClient,
        "request_json",
        fake_request,
    )

    result = graph.invoke({
        "api_name": "test_api",
        "endpoint": "/posts/1",
    })

    assert result["status"] == "success"
    assert result["data"] == {
        "id": 1,
        "title": "Test post",
    }
    assert result["metadata"]["data_type"] == "object"
    assert result["error"] is None
