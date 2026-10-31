import pytest

from langgraph_project.connectors.config import APIConfig
from langgraph_project.connectors.registry import (
    APIRegistry,
    APIRegistryError,
)


@pytest.fixture
def drilling_config():
    return APIConfig(
        name="drilling",
        base_url="https://drilling.example.com",
    )


@pytest.fixture
def warehouse_config():
    return APIConfig(
        name="warehouse",
        base_url="https://warehouse.example.com",
    )


def test_register_and_get_api(drilling_config):
    registry = APIRegistry()

    registry.register(drilling_config)

    assert registry.get("drilling") is drilling_config


def test_register_multiple_apis(
    drilling_config,
    warehouse_config,
):
    registry = APIRegistry(
        [drilling_config, warehouse_config]
    )

    assert registry.names == ("drilling", "warehouse")
    assert registry.get("drilling") is drilling_config
    assert registry.get("warehouse") is warehouse_config


def test_duplicate_api_name_is_rejected(drilling_config):
    registry = APIRegistry([drilling_config])

    duplicate = APIConfig(
        name="drilling",
        base_url="https://another.example.com",
    )

    with pytest.raises(
        APIRegistryError,
        match="already registered",
    ):
        registry.register(duplicate)

    assert registry.get("drilling") is drilling_config
    assert registry.names == ("drilling",)


def test_unknown_api_raises_clear_error():
    registry = APIRegistry()

    with pytest.raises(
        APIRegistryError,
        match="not registered",
    ):
        registry.get("unknown")


def test_contains_api(drilling_config):
    registry = APIRegistry([drilling_config])

    assert registry.contains("drilling")
    assert not registry.contains("warehouse")


def test_empty_registry():
    registry = APIRegistry()

    assert registry.names == ()
    assert not registry.contains("drilling")


def test_constructor_rejects_duplicate_names(drilling_config):
    duplicate = APIConfig(
        name="drilling",
        base_url="https://another.example.com",
    )

    with pytest.raises(APIRegistryError):
        APIRegistry([drilling_config, duplicate])