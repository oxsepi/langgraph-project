from __future__ import annotations

from typing import Any, Callable

from .config import APIConfig
from .models import APIResult
from .registry import APIRegistry
from .service import APIService


class APIManager:
    """Lazily create, reuse, and close one APIService per registered API."""

    def __init__(
        self,
        registry: APIRegistry,
        service_factory: Callable[[APIConfig], APIService] = APIService,
    ) -> None:
        self.registry = registry
        self._service_factory = service_factory
        self._services: dict[str, APIService] = {}
        self._closed = False

    def _get_service(self, api_name: str) -> APIService:
        if self._closed:
            raise RuntimeError("APIManager is closed")
        config = self.registry.get(api_name)
        service = self._services.get(api_name)
        if service is None:
            service = self._service_factory(config)
            self._services[api_name] = service
        return service

    def fetch(
        self,
        api_name: str,
        endpoint: str,
        *,
        method: str = "GET",
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        json_body: Any = None,
    ) -> APIResult:
        service = self._get_service(api_name)
        return service.fetch(
            endpoint=endpoint,
            method=method,
            params=params,
            headers=headers,
            json_body=json_body,
        )

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        errors: list[Exception] = []
        for service in self._services.values():
            try:
                service.close()
            except Exception as exc:  # close remaining resources even if one fails
                errors.append(exc)
        self._services.clear()
        if errors:
            raise ExceptionGroup("One or more API services failed to close", errors)

    def __enter__(self) -> "APIManager":
        if self._closed:
            raise RuntimeError("APIManager is closed")
        return self

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        self.close()
