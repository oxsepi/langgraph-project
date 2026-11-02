import pytest

from langgraph_project.connectors.config import APIConfig
from langgraph_project.connectors.manager import APIManager
from langgraph_project.connectors.models import (
    APIErrorDetail,
    APIResult,
)
from langgraph_project.connectors.registry import APIRegistry
from langgraph_project.graph.multi_api_builder import (
    build_multi_api_graph,
)


class FakeAPIService:
    """Fake service for isolated graph tests."""

    def __init__(self, config):
        self.config = config
        self.closed = False

    def fetch(
        self,
        endpoint,
        *,
        method="GET",
        params=None,
        headers=None,
        json_body=None,
    ):
        if self.config.name == "jsonplaceholder":
            data = {
                "id": 1,
                "title": "Test post",
                "source": self.config.name,
            }
        else:
            data = {
                "id": 1,
                "title": "Test product",
                "source": self.config.name,
            }

        return APIResult(
            api_name=self.config.name,
            endpoint=endpoint,
            status="success",
            data=data,
            metadata={"data_type": "object"},
        )

    def close(self):
        self.closed = True


@pytest.fixture
def api_configs():
    return [
        APIConfig(
            name="jsonplaceholder",
            base_url="https://jsonplaceholder.typicode.com",
        ),
        APIConfig(
            name="dummyjson",
            base_url="https://dummyjson.com",
        ),
    ]


@pytest.fixture
def manager(api_configs):
    registry = APIRegistry(api_configs)

    manager = APIManager(
        registry=registry,
        service_factory=FakeAPIService,
    )

    yield manager
    manager.close()


def test_multi_api_graph_fetches_multiple_sources(manager):
    graph = build_multi_api_graph(manager)

    result = graph.invoke({
        "requests": [
            {
                "api_name": "jsonplaceholder",
                "endpoint": "/posts/1",
            },
            {
                "api_name": "dummyjson",
                "endpoint": "/products/1",
            },
        ]
    })

    assert result["status"] == "success"

    assert set(result["results"]) == {
        "jsonplaceholder",
        "dummyjson",
    }

    assert result["results"]["jsonplaceholder"]["data"]["title"] == (
        "Test post"
    )

    assert result["results"]["dummyjson"]["data"]["title"] == (
        "Test product"
    )

    assert result["errors"] == {}


def test_graph_can_fetch_only_selected_api(manager):
    graph = build_multi_api_graph(manager)

    result = graph.invoke({
        "requests": [
            {
                "api_name": "dummyjson",
                "endpoint": "/products/1",
            }
        ]
    })

    assert result["status"] == "success"
    assert list(result["results"]) == ["dummyjson"]


def test_graph_rejects_unknown_api(manager):
    graph = build_multi_api_graph(manager)

    with pytest.raises(ValueError, match="Unknown API source"):
        graph.invoke({
            "requests": [
                {
                    "api_name": "missing_api",
                    "endpoint": "/posts/1",
                }
            ]
        })


def test_graph_rejects_empty_requests(manager):
    graph = build_multi_api_graph(manager)

    with pytest.raises(ValueError, match="At least one API request"):
        graph.invoke({"requests": []})


def test_graph_rejects_duplicate_api_requests(manager):
    graph = build_multi_api_graph(manager)

    with pytest.raises(ValueError, match="Duplicate request"):
        graph.invoke({
            "requests": [
                {
                    "api_name": "jsonplaceholder",
                    "endpoint": "/posts/1",
                },
                {
                    "api_name": "jsonplaceholder",
                    "endpoint": "/posts/2",
                },
            ]
        })


def test_graph_rejects_empty_endpoint(manager):
    graph = build_multi_api_graph(manager)

    with pytest.raises(ValueError, match="endpoint"):
        graph.invoke({
            "requests": [
                {
                    "api_name": "jsonplaceholder",
                    "endpoint": "",
                }
            ]
        })


def test_graph_preserves_successful_results_when_another_api_fails(
    api_configs,
):
    registry = APIRegistry(api_configs)

    class PartiallyFailingService(FakeAPIService):
        def fetch(
            self,
            endpoint,
            *,
            method="GET",
            params=None,
            headers=None,
            json_body=None,
        ):
            if self.config.name == "dummyjson":
                return APIResult(
                    api_name=self.config.name,
                    endpoint=endpoint,
                    status="error",
                    error=APIErrorDetail(
                        type="SimulatedError",
                        message="Simulated API failure",
                    ),
                )

            return super().fetch(
                endpoint,
                method=method,
                params=params,
                headers=headers,
                json_body=json_body,
            )

    manager = APIManager(
        registry=registry,
        service_factory=PartiallyFailingService,
    )

    try:
        graph = build_multi_api_graph(manager)

        result = graph.invoke({
            "requests": [
                {
                    "api_name": "jsonplaceholder",
                    "endpoint": "/posts/1",
                },
                {
                    "api_name": "dummyjson",
                    "endpoint": "/products/1",
                },
            ]
        })

        assert result["status"] == "partial"

        assert "jsonplaceholder" in result["results"]
        assert "dummyjson" in result["results"]

        assert "jsonplaceholder" not in result["errors"]
        assert result["errors"]["dummyjson"]["type"] == (
            "SimulatedError"
        )

    finally:
        manager.close()