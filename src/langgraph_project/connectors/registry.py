from __future__ import annotations

from collections.abc import Iterable

from .config import APIConfig


class APIRegistryError(Exception):
    """Raised when API registry operations fail."""


class APIRegistry:
    """Store API configurations. Runtime clients are managed elsewhere."""

    def __init__(self, configs: Iterable[APIConfig] = ()) -> None:
        self._configs: dict[str, APIConfig] = {}
        for config in configs:
            self.register(config)

    def register(self, config: APIConfig) -> None:
        if config.name in self._configs:
            raise APIRegistryError(f"API '{config.name}' is already registered")
        self._configs[config.name] = config

    def get(self, name: str) -> APIConfig:
        try:
            return self._configs[name]
        except KeyError:
            raise APIRegistryError(f"API '{name}' is not registered") from None

    def contains(self, name: str) -> bool:
        return name in self._configs

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(self._configs)
