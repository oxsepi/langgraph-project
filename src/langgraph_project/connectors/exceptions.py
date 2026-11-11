class APIClientError(Exception):
    """Base class for expected API connector failures."""


class APIRequestError(APIClientError):
    """The requested endpoint or request options are invalid."""


class APIConnectionError(APIClientError):
    """The API could not be reached or the request timed out."""


class APIHTTPError(APIClientError):
    """The API returned a non-successful HTTP status code."""

    def __init__(self, status_code: int, message: str | None = None) -> None:
        self.status_code = status_code
        super().__init__(message or f"API returned HTTP {status_code}")


class APIResponseError(APIClientError):
    """The API response is too large, invalid, or unsupported."""


class APITimeoutError(APIConnectionError):
    """The API request exceeded its configured timeout."""
