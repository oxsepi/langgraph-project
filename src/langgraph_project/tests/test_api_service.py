
from unittest.mock import MagicMock

import httpx
import pytest

from langgraph_project.connectors.config import APIConfig
from langgraph_project.connectors.exceptions import (
    APIConnectionError,
    APIHTTPError,
    APIResponseError,
)
from langgraph_project.connectors.http_client import HTTPAPIClient
from langgraph_project.connectors.models import APIResult
from langgraph_project.connectors.service import APIService


@pytest.fixture
def config():
    return APIConfig(
        name="test_api",
        base_url="https://example.com",
    )

@pytest.fixture
def mock_client():
    client = MagicMock(spec=HTTPAPIClient)
    return client


@pytest.fixture
def service(config, mock_client):
    return APIService(config, client=mock_client)

def test_success_with_json_object(service, mock_client):
    mock_client.request_json.return_value = {
        "id": 1,
        "title": "Test post",
    }

    result = service.fetch("/posts/1")

    assert isinstance(result, APIResult)
    assert result.status == "success"
    assert result.api_name == "test_api"
    assert result.endpoint == "/posts/1"
    assert result.data == {"id": 1, "title": "Test post"}
    assert result.metadata["data_type"] == "object"
    assert result.error is None
    


def test_success_with_json_array(service, mock_client):
    mock_client.request_json.return_value = [
        {"id": 1},
        {"id": 2},
    ]

    result = service.fetch("/posts")

    assert result.status == "success"
    assert result.data == [{"id": 1}, {"id": 2}]
    assert result.metadata["data_type"] == "array"


@pytest.mark.parametrize(
    "exception",
    [
        APIConnectionError("Connection failed"),
        APIResponseError("Invalid JSON"),
    ],
    ids=["connection", "response"],
)
def test_client_errors_return_standard_result(
    service,
    mock_client,
    exception,
):
    mock_client.request_json.side_effect = exception

    result = service.fetch("/posts/1")

    assert result.status == "error"
    assert result.api_name == "test_api"
    assert result.endpoint == "/posts/1"
    assert result.data is None
    assert result.error is not None
    assert result.error.type == type(exception).__name__
    assert result.error.message == str(exception)
   


def test_http_error_preserves_status_code(service, mock_client):
    exception = APIHTTPError(503, "Service unavailable")
    mock_client.request_json.side_effect = exception

    result = service.fetch("/posts/1")

    assert result.status == "error"
    assert result.metadata["http_status"] == 503
    assert result.error is not None
    assert result.error.type == "APIHTTPError"


def test_service_passes_request_options(service, mock_client):
    mock_client.request_json.return_value = {"ok": True}

    result = service.fetch(
        "/items",
        method="POST",
        params={"page": 2},
        headers={"X-Test": "value"},
        json_body={"name": "example"},
    )

    assert result.status == "success"
    mock_client.request_json.assert_called_once_with(
        endpoint="/items",
        method="POST",
        params={"page": 2},
        headers={"X-Test": "value"},
        json_body={"name": "example"},
    )


def test_client_remains_open_after_request_failure(
    service,
    mock_client,
):
    mock_client.request_json.side_effect = APIConnectionError(
        "Connection failed"
    )

    result = service.fetch("/posts/1")

    assert result.status == "error"
    mock_client.close.assert_not_called()

def test_unexpected_programming_error_is_not_suppressed(
    service,
    mock_client,
):
    mock_client.request_json.side_effect = RuntimeError("Unexpected bug")

    with pytest.raises(RuntimeError, match="Unexpected bug"):
        service.fetch("/posts/1")


def test_timeout_is_mapped_by_http_client(config, monkeypatch):
    real_httpx_client = httpx.Client

    def handler(request):
        raise httpx.ConnectTimeout(
            "Request timed out",
            request=request,
        )

    transport = httpx.MockTransport(handler)

    monkeypatch.setattr(
        "langgraph_project.connectors.http_client.httpx.Client",
        lambda **kwargs: real_httpx_client(
            transport=transport,
            **kwargs,
        ),
    )

    with HTTPAPIClient(config) as client:
        with pytest.raises(APIConnectionError):
            client.request_json("/posts/1")

def test_invalid_json_is_mapped_by_http_client(config, monkeypatch):
    real_httpx_client = httpx.Client

    def handler(request):
        return httpx.Response(
            200,
            content=b"this is not valid json",
            headers={"Content-Type": "application/json"},
        )

    transport = httpx.MockTransport(handler)

    monkeypatch.setattr(
        "langgraph_project.connectors.http_client.httpx.Client",
        lambda **kwargs: real_httpx_client(
            transport=transport,
            **kwargs,
        ),
    )

    with HTTPAPIClient(config) as client:
        with pytest.raises(APIResponseError):
            client.request_json("/posts/1")

def test_client_is_closed_when_service_closes(
    service,
    mock_client,
):
    service.close()

    mock_client.close.assert_called_once()


def test_success_result_includes_http_status_and_content_type(service, mock_client):
    mock_client.request_json.return_value = {"ok": True}
    mock_client.last_status_code = 201
    mock_client.last_content_type = "application/json"

    result = service.fetch("/created")

    assert result.metadata["http_status"] == 201
    assert result.metadata["content_type"] == "application/json"
