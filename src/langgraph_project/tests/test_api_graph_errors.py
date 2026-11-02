import pytest

from langgraph_project.connectors.config import APIConfig
from langgraph_project.connectors.exceptions import (
    APIConnectionError,
    APIHTTPError,
    APIResponseError,
)
from langgraph_project.connectors.http_client import HTTPAPIClient
from langgraph_project.connectors.manager import APIManager
from langgraph_project.connectors.registry import APIRegistry
from langgraph_project.graph.multi_api_builder import (
    build_multi_api_graph,
)


@pytest.fixture
def manager():
    config = APIConfig(
        name="test_api",
        base_url="https://example.com",
        timeout=5,
    )

    registry = APIRegistry([config])
    manager = APIManager(registry)

    yield manager
    manager.close()


@pytest.fixture
def graph(manager):
    return build_multi_api_graph(manager)


def test_unknown_api_is_rejected(graph):
    with pytest.raises(ValueError, match="Unknown API source"):
        graph.invoke({
            "requests": [
                {
                    "api_name": "missing_api",
                    "endpoint": "/posts/1",
                }
            ]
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
def test_api_errors_are_stored_in_state(
    graph,
    monkeypatch,
    api_error,
):
    def fail_request(self, *args, **kwargs):
        raise api_error

    monkeypatch.setattr(
        HTTPAPIClient,
        "request_json",
        fail_request,
    )

    result = graph.invoke({
        "requests": [
            {
                "api_name": "test_api",
                "endpoint": "/posts/1",
            }
        ]
    })

    assert result["status"] == "error"

    assert result["results"]["test_api"]["status"] == "error"

    assert result["errors"]["test_api"]["type"] == (
        type(api_error).__name__
    )

    assert result["errors"]["test_api"]["message"] == str(api_error)


def test_success_uses_standard_state(
    graph,
    monkeypatch,
):
    def fake_request(self, *args, **kwargs):
        return {
            "id": 1,
            "title": "Test post",
        }

    monkeypatch.setattr(
        HTTPAPIClient,
        "request_json",
        fake_request,
    )

    result = graph.invoke({
        "requests": [
            {
                "api_name": "test_api",
                "endpoint": "/posts/1",
            }
        ]
    })

    assert result["status"] == "success"

    assert result["results"]["test_api"]["status"] == "success"

    assert result["results"]["test_api"]["data"] == {
        "id": 1,
        "title": "Test post",
    }

    assert result["results"]["test_api"]["metadata"]["data_type"] == (
        "object"
    )

    assert result["errors"] == {}


def test_graph_rejects_missing_endpoint(graph):
    with pytest.raises(ValueError, match="endpoint"):
        graph.invoke({
            "requests": [
                {
                    "api_name": "test_api",
                    "endpoint": "",
                }
            ]
        })