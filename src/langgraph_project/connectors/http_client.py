from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import unquote, urlsplit

import httpx

from .config import APIConfig
from .exceptions import (
    APIClientError,
    APIConnectionError,
    APIHTTPError,
    APIRequestError,
    APIResponseError,
    APITimeoutError,
)

_METHOD_RE = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")


class HTTPAPIClient:
    """Persistent synchronous HTTP client restricted to one configured API."""

    def __init__(self, config: APIConfig) -> None:
        self.config = config
        self._client = httpx.Client(
            timeout=httpx.Timeout(config.timeout),
            follow_redirects=False,
            trust_env=True,
        )
        self._closed = False
        self.last_status_code: int | None = None
        self.last_content_type: str | None = None

    def _build_url(self, endpoint: str) -> str:
        if not isinstance(endpoint, str) or not endpoint.strip():
            raise APIRequestError("endpoint must be a non-empty relative path")
        endpoint = endpoint.strip()
        parsed = urlsplit(endpoint)
        if parsed.scheme or parsed.netloc or endpoint.startswith("//"):
            raise APIRequestError("absolute URLs are not allowed as endpoints")
        if parsed.query or parsed.fragment:
            raise APIRequestError(
                "endpoint must not contain a query or fragment; use params instead"
            )
        if "\\" in endpoint or any(ord(char) < 32 for char in endpoint):
            raise APIRequestError("endpoint contains invalid characters")

        path = endpoint.lstrip("/")
        decoded_path = unquote(path)
        decoded_segments = decoded_path.split("/")
        if any(segment in {".", ".."} for segment in decoded_segments):
            raise APIRequestError("endpoint must not contain dot segments")
        if "\\" in decoded_path or any(ord(char) < 32 for char in decoded_path):
            raise APIRequestError("endpoint contains invalid encoded characters")

        return f"{self.config.base_url.rstrip('/')}/{path}"

    def _build_headers(
        self, headers: dict[str, str] | None
    ) -> httpx.Headers:
        result = httpx.Headers(self.config.default_headers)
        if headers:
            result.update(headers)

        if self.config.api_key is not None:
            key_header = self.config.api_key_header
            if key_header not in result:
                result[key_header] = self.config.api_key.get_secret_value()
        return result

    def request_json(
        self,
        endpoint: str = "",
        method: str = "GET",
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        json_body: Any = None,
    ) -> dict[str, Any] | list[Any] | None:
        if self._closed:
            raise APIRequestError("HTTPAPIClient is closed")

        self.last_status_code = None
        self.last_content_type = None
        url = self._build_url(endpoint)
        method = method.upper().strip() if isinstance(method, str) else ""
        if not method or not _METHOD_RE.fullmatch(method):
            raise APIRequestError("method is not a valid HTTP method token")

        request_headers = self._build_headers(headers)
        request_params = {**self.config.default_params, **(params or {})}

        try:
            with self._client.stream(
                method=method,
                url=url,
                params=request_params,
                headers=request_headers,
                json=json_body,
            ) as response:
                self.last_status_code = response.status_code
                self.last_content_type = response.headers.get("content-type")
                if not 200 <= response.status_code < 300:
                    raise APIHTTPError(response.status_code)

                if response.status_code in {204, 205}:
                    return None

                content_length = response.headers.get("content-length")
                if content_length is not None:
                    try:
                        if int(content_length) > self.config.max_response_bytes:
                            raise APIResponseError("API response exceeds configured size limit")
                    except ValueError:
                        # An invalid Content-Length is ignored; streamed bytes are still limited.
                        pass

                chunks: list[bytes] = []
                total_bytes = 0
                for chunk in response.iter_bytes():
                    total_bytes += len(chunk)
                    if total_bytes > self.config.max_response_bytes:
                        raise APIResponseError("API response exceeds configured size limit")
                    chunks.append(chunk)

        except APIClientError:
            raise
        except httpx.TimeoutException as exc:
            raise APITimeoutError(
                f"Request timed out for API '{self.config.name}'"
            ) from None
        except httpx.RequestError as exc:
            # Do not include the original exception text. It may contain credentials
            # or sensitive query parameters embedded in the request URL.
            raise APIConnectionError(
                f"Request failed for API '{self.config.name}'"
            ) from None

        body = b"".join(chunks)
        try:
            data = json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise APIResponseError(
                f"API '{self.config.name}' returned invalid JSON"
            ) from exc

        if data is not None and not isinstance(data, (dict, list)):
            raise APIResponseError(
                f"API '{self.config.name}' must return a JSON object, array, or null"
            )
        return data

    def close(self) -> None:
        if not self._closed:
            self._client.close()
            self._closed = True

    def __enter__(self) -> "HTTPAPIClient":
        if self._closed:
            raise APIRequestError("HTTPAPIClient is closed")
        return self

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        self.close()
