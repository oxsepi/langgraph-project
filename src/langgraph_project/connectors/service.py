from __future__ import annotations

from typing import Any

from .config import APIConfig
from .exceptions import APIClientError, APIHTTPError
from .http_client import HTTPAPIClient
from .models import APIErrorDetail, APIResult


class APIService:
    """Execute requests and convert connector exceptions into APIResult."""

    def __init__(
        self,
        config: APIConfig,
        client: HTTPAPIClient | None = None,
    ) -> None:
        self.config = config
        self._client = client if client is not None else HTTPAPIClient(config)
        self._closed = False

    def fetch(
        self,
        endpoint: str,
        *,
        method: str = "GET",
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        json_body: Any = None,
    ) -> APIResult:
        if self._closed:
            raise RuntimeError("APIService is closed")

        try:
            data = self._client.request_json(
                endpoint=endpoint,
                method=method,
                params=params,
                headers=headers,
                json_body=json_body,
            )
        except APIHTTPError as exc:
            return APIResult(
                api_name=self.config.name,
                endpoint=endpoint,
                status="error",
                metadata={"http_status": exc.status_code},
                error=APIErrorDetail(
                    type=type(exc).__name__,
                    message=str(exc),
                ),
            )
        except APIClientError as exc:
            return APIResult(
                api_name=self.config.name,
                endpoint=endpoint,
                status="error",
                metadata={
                    "http_status": getattr(self._client, "last_status_code", None),
                    "content_type": getattr(self._client, "last_content_type", None),
                },
                error=APIErrorDetail(
                    type=type(exc).__name__,
                    message=str(exc),
                ),
            )

        data_type = (
            "object" if isinstance(data, dict)
            else "array" if isinstance(data, list)
            else "null_or_empty"
        )
        return APIResult(
            api_name=self.config.name,
            endpoint=endpoint,
            status="success",
            data=data,
            metadata={
                "data_type": data_type,
                "http_status": getattr(self._client, "last_status_code", None),
                "content_type": getattr(self._client, "last_content_type", None),
            },
        )

    def close(self) -> None:
        if not self._closed:
            self._client.close()
            self._closed = True

    def __enter__(self) -> "APIService":
        if self._closed:
            raise RuntimeError("APIService is closed")
        return self

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        self.close()
