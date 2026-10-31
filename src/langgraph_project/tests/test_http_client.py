
import httpx
import pytest

from langgraph_project.connectors.config import APIConfig
from langgraph_project.connectors.exceptions import (
    APIConnectionError,
    APIHTTPError,
    APIResponseError,
)
from langgraph_project.connectors.http_client import HTTPAPIClient


def make_client(handler):
    config = APIConfig(
        name="test-api",
        base_url="https://example.com",
    )

    client = HTTPAPIClient(config)
    client._client.close()

    client._client = httpx.Client(
        transport=httpx.MockTransport(handler),
        timeout=config.timeout,
    )
    return client


def test_successful_json_response():
    def handler(request):
        return httpx.Response(
            200,
            json={"id": 1, "name": "test"},
        )

    with make_client(handler) as client:
        result = client.request_json("/items/1")

    assert result == {"id": 1, "name": "test"}


def test_http_error():
    def handler(request):
        return httpx.Response(500, json={"error": "server error"})

    with make_client(handler) as client:
        with pytest.raises(APIHTTPError) as exc_info:
            client.request_json("/items/1")

    assert exc_info.value.status_code == 500


def test_invalid_json_response():
    def handler(request):
        return httpx.Response(
            200,
            content=b"this is not json",
            headers={"Content-Type": "application/json"},
        )

    with make_client(handler) as client:
        with pytest.raises(APIResponseError):
            client.request_json("/items/1")


def test_unsupported_json_type():
    def handler(request):
        return httpx.Response(200, json="plain text")

    with make_client(handler) as client:
        with pytest.raises(APIResponseError):
            client.request_json("/items/1")


def test_connection_error():
    def handler(request):
        raise httpx.ConnectError("connection failed")

    with make_client(handler) as client:
        with pytest.raises(APIConnectionError):
            client.request_json("/items/1")
