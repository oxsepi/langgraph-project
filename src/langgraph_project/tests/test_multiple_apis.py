
import pytest
from langgraph_project.connectors.config import APIConfig
from langgraph_project.connectors.http_client import HTTPAPIClient
from langgraph_project.connectors.manager import APIManager
from langgraph_project.connectors.registry import APIRegistry


def test_open_meteo_weather_api():
    """Test free Open-Meteo weather API using APIManager and APIRegistry."""
    config = APIConfig(
        name="open-meteo-weather",
        base_url="https://api.open-meteo.com",
        timeout=10,
    )
    registry = APIRegistry([config])

    with APIManager(registry) as manager:
        result = manager.fetch(
            "open-meteo-weather",
            "/v1/forecast",
            params={
                "latitude": 31.3183,  # Ahvaz coordinates (matching project documentation)
                "longitude": 48.6706,
                "current_weather": "true",
            },
        )

        if result.status == "error" and result.error and result.error.type in ("APIConnectionError", "APITimeoutError"):
            pytest.skip(f"Internet access is restricted in isolated test environment: {result.error.message}")

        assert result.status == "success"
        assert result.data is not None
        assert "current_weather" in result.data
        assert "temperature" in result.data["current_weather"]

        print("\n--- [Live Test: Open-Meteo Weather API] ---")
        print("City: Ahvaz")
        print("Current Temperature:", result.data["current_weather"]["temperature"])
        print("Wind Speed:", result.data["current_weather"]["windspeed"])
        print("Weather Code:", result.data["current_weather"]["weathercode"])


def main():
    sources = [
        {
            "name": "jsonplaceholder",
            "base_url": "https://jsonplaceholder.typicode.com",
            "endpoint": "/posts/1",
        },
        {
            "name": "dummyjson",
            "base_url": "https://dummyjson.com",
            "endpoint": "/posts/1",
        },
    ]

    for source in sources:
        config = APIConfig(
            name=source["name"],
            base_url=source["base_url"],
            timeout=10,
        )

        with HTTPAPIClient(config) as client:
            data = client.request_json(source["endpoint"])

        assert isinstance(data, dict)
        assert "id" in data
        assert "title" in data

        print(f"\nAPI source: {source['name']}")
        print("Post ID:", data["id"])
        print("Title:", data["title"])
        print("Fields:", list(data.keys()))

    # Execute new Open-Meteo API test
    test_open_meteo_weather_api()

    print("\nStage 2.5 test passed.")


if __name__ == "__main__":
    main()

