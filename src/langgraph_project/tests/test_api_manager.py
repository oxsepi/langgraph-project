
from unittest.mock import MagicMock

import pytest

from langgraph_project.connectors.config import APIConfig
from langgraph_project.connectors.manager import APIManager
from langgraph_project.connectors.models import APIResult
from langgraph_project.connectors.registry import (
    APIRegistry,
    APIRegistryError,
)
from langgraph_project.connectors.service import APIService


@pytest.fixture
def configs():
    return [
        APIConfig(
            name="warehouse",
            base_url="https://warehouse.example.com",
        ),
        APIConfig(
            name="weather",
            base_url="https://weather.example.com",
        ),
    ]


@pytest.fixture
def registry(configs):
    return APIRegistry(configs)


@pytest.fixture
def service_factory():
    factory = MagicMock(spec=APIService)
    service = MagicMock(spec=APIService)
    factory.return_value = service
    return factory, service


@pytest.fixture
def manager(registry, service_factory):
    factory, _ = service_factory
    return APIManager(registry, service_factory=factory)


def test_fetch_uses_correct_api_config(
    manager, configs, service_factory
):
    factory, service = service_factory
    service.fetch.return_value = APIResult(
        api_name="warehouse",
        endpoint="/inventory",
        status="success",
        data={"items": 12},
    )

    result = manager.fetch("warehouse", "/inventory")

    factory.assert_called_once_with(configs[0])
    service.fetch.assert_called_once_with(
        endpoint="/inventory",
        method="GET",
        params=None,
        headers=None,
        json_body=None,
    )
    assert result.status == "success"
    assert result.data == {"items": 12}


def test_fetch_passes_request_options(
    manager, service_factory
):
    _, service = service_factory
    service.fetch.return_value = APIResult(
        api_name="warehouse",
        endpoint="/inventory",
        status="success",
        data={"items": 12},
    )

    manager.fetch(
        "warehouse",
        "/inventory",
        method="POST",
        params={"page": 2},
        headers={"X-Test": "true"},
        json_body={"active": True},
    )

    service.fetch.assert_called_once_with(
        endpoint="/inventory",
        method="POST",
        params={"page": 2},
        headers={"X-Test": "true"},
        json_body={"active": True},
    )


def test_fetch_selects_the_requested_api(
    manager, configs, service_factory
):
    factory, service = service_factory
    service.fetch.return_value = APIResult(
        api_name="weather",
        endpoint="/current",
        status="success",
        data={"temperature": 20},
    )

    result = manager.fetch("weather", "/current")

    factory.assert_called_once_with(configs[1])
    assert result.api_name == "weather"


def test_unknown_api_raises_registry_error(
    manager, service_factory
):
    factory, _ = service_factory

    with pytest.raises(APIRegistryError):
        manager.fetch("unknown", "/data")

    factory.assert_not_called()


def test_service_result_is_returned_unchanged(
    manager, service_factory
):
    _, service = service_factory
    expected = APIResult(
        api_name="warehouse",
        endpoint="/inventory",
        status="error",
        metadata={"http_status": 503},
        error={
            "type": "APIHTTPError",
            "message": "Service unavailable",
        },
    )
    service.fetch.return_value = expected

    result = manager.fetch("warehouse", "/inventory")

    assert result is expected
