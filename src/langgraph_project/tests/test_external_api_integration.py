
import os

import pytest

from langgraph_project.connectors.config import APIConfig
from langgraph_project.connectors.manager import APIManager
from langgraph_project.connectors.registry import APIRegistry
from langgraph_project.graph.multi_api_builder import (
    build_multi_api_graph,
)


pytestmark = pytest.mark.skipif(
    os.getenv("RUN_EXTERNAL_API_TESTS") != "1",
    reason="External API tests are disabled.",
)


@pytest.fixture
def manager():
    configs = [
        APIConfig(
            name="open_meteo",
            base_url="https://api.open-meteo.com",
            timeout=30,
        ),
        APIConfig(
            name="nasa_power",
            base_url="https://power.larc.nasa.gov",
            timeout=30,
        ),
    ]

    registry = APIRegistry(configs)

    with APIManager(registry) as api_manager:
        yield api_manager


@pytest.fixture
def graph(manager):
    return build_multi_api_graph(manager)


def test_open_meteo_real_api(graph):
    result = graph.invoke({
        "requests": [
            {
                "api_name": "open_meteo",
                "endpoint": "/v1/forecast",
                "method": "GET",
                "params": {
                    "latitude": 31.32,
                    "longitude": 48.68,
                    "hourly": (
                        "temperature_2m,"
                        "relative_humidity_2m,"
                        "wind_speed_10m"
                    ),
                    "forecast_days": 2,
                    "timezone": "UTC",
                },
            }
        ]
    })

    assert result["status"] == "success"

    api_result = result["results"]["open_meteo"]

    assert api_result["status"] == "success"

    data = api_result["data"]

    assert isinstance(data, dict)
    assert "hourly" in data
    assert "hourly_units" in data

    hourly = data["hourly"]

    assert "time" in hourly
    assert "temperature_2m" in hourly
    assert "relative_humidity_2m" in hourly
    assert "wind_speed_10m" in hourly

    assert len(hourly["time"]) > 0

    assert (
        len(hourly["time"])
        == len(hourly["temperature_2m"])
        == len(hourly["relative_humidity_2m"])
        == len(hourly["wind_speed_10m"])
    )


def test_nasa_power_real_api(graph):
    result = graph.invoke({
        "requests": [
            {
                "api_name": "nasa_power",
                "endpoint": "/api/temporal/daily/point",
                "method": "GET",
                "params": {
                    "parameters": "T2M,T2M_MAX,T2M_MIN",
                    "community": "RE",
                    "longitude": 48.68,
                    "latitude": 31.32,
                    "start": "20250101",
                    "end": "20250103",
                    "format": "JSON",
                },
            }
        ]
    })

    assert result["status"] == "success"

    api_result = result["results"]["nasa_power"]

    assert api_result["status"] == "success"

    data = api_result["data"]

    assert isinstance(data, dict)
    assert "properties" in data
    assert "parameter" in data["properties"]

    parameters = data["properties"]["parameter"]

    assert "T2M" in parameters
    assert "T2M_MAX" in parameters
    assert "T2M_MIN" in parameters

    assert isinstance(parameters["T2M"], dict)
    assert len(parameters["T2M"]) > 0


def test_multiple_external_apis_in_one_graph_run(graph):
    result = graph.invoke({
        "requests": [
            {
                "api_name": "open_meteo",
                "endpoint": "/v1/forecast",
                "params": {
                    "latitude": 31.32,
                    "longitude": 48.68,
                    "hourly": "temperature_2m",
                    "forecast_days": 1,
                    "timezone": "UTC",
                },
            },
            {
                "api_name": "nasa_power",
                "endpoint": "/api/temporal/daily/point",
                "params": {
                    "parameters": "T2M",
                    "community": "RE",
                    "longitude": 48.68,
                    "latitude": 31.32,
                    "start": "20250101",
                    "end": "20250103",
                    "format": "JSON",
                },
            },
        ]
    })

    assert result["status"] == "success"

    assert set(result["results"]) == {
        "open_meteo",
        "nasa_power",
    }

    assert result["results"]["open_meteo"]["status"] == "success"
    assert result["results"]["nasa_power"]["status"] == "success"

    assert result["errors"] == {}
