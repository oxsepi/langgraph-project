from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock, patch
import uuid

from langgraph_project.api.routes.measurements import (
    list_workspace_measurement_metrics,
    list_workspace_measurements,
    router as measurements_router,
)
from langgraph_project.database.models.domain_entity import DomainEntity
from langgraph_project.database.models.measurement import Measurement
from langgraph_project.database.models.workspace import Workspace
from langgraph_project.database.repositories.measurement_repository import (
    MeasurementRepository,
    _to_decimal_or_none,
)


def test_to_decimal_or_none_handles_numbers_strings_and_booleans():
    assert _to_decimal_or_none(42) == Decimal("42")
    assert _to_decimal_or_none("46750.125") == Decimal("46750.125")
    assert _to_decimal_or_none(True) is None
    assert _to_decimal_or_none("not-a-number") is None
    assert _to_decimal_or_none("") is None


def test_record_measurement_creates_entity_and_numeric_row():
    ws_id = uuid.uuid4()
    metric_id = uuid.uuid4()
    exec_id = uuid.uuid4()

    added: list[object] = []
    mock_session = MagicMock()
    mock_session.add.side_effect = added.append
    # First scalars().first() -> has_measurement_for_execution = None
    # Second scalars().first() -> get_or_create_entity = None
    mock_session.scalars.return_value.first.side_effect = [None, None]

    repo = MeasurementRepository(mock_session)
    row = repo.record_measurement(
        workspace_id=ws_id,
        entity_type="get_crypto_price",
        entity_key="BTCUSDT",
        metric_definition_id=metric_id,
        api_execution_id=exec_id,
        value="46750.123456789",
    )

    assert isinstance(row, Measurement)
    assert any(isinstance(x, DomainEntity) and x.external_key == "BTCUSDT" for x in added)
    assert row.value_numeric == Decimal("46750.12345679")
    assert row.value_text is None
    assert row.value_boolean is None
    assert row.value_json is None


def test_measurements_routes_registered_and_return_series():
    paths = [getattr(r, "path", "") for r in measurements_router.routes]
    assert "/workspaces/{workspace_id}/measurements/metrics" in paths
    assert "/workspaces/{workspace_id}/measurements" in paths

    ws_id = uuid.uuid4()
    mock_session = MagicMock()
    mock_session.scalars.return_value.first.return_value = Workspace(
        id=ws_id, name="Test WS", slug="test-ws", status="active", created_by=uuid.uuid4()
    )

    fake_metrics = [
        {
            "metric_key": "crypto_price",
            "metric_name": "Crypto Price",
            "unit": "USD",
            "entity_type": "get_crypto_price",
            "entity_key": "BTCUSDT",
            "point_count": 3,
            "latest_at": datetime.now(timezone.utc).isoformat(),
        }
    ]
    fake_points = [
        {
            "id": str(uuid.uuid4()),
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "value": 46750.5,
            "unit": "USD",
            "metric_key": "crypto_price",
            "metric_name": "Crypto Price",
            "entity_type": "get_crypto_price",
            "entity_key": "BTCUSDT",
            "quality": "good",
        }
    ]

    with patch.object(MeasurementRepository, "list_available_metrics", return_value=fake_metrics):
        metrics_resp = list_workspace_measurement_metrics(ws_id, session=mock_session)
    assert len(metrics_resp) == 1
    assert metrics_resp[0].metric_key == "crypto_price"
    assert metrics_resp[0].point_count == 3

    with patch.object(MeasurementRepository, "list_series", return_value=fake_points):
        points_resp = list_workspace_measurements(
            ws_id, metric_key="crypto_price", entity_key="BTCUSDT", hours=24, session=mock_session
        )
    assert len(points_resp) == 1
    assert points_resp[0].value == 46750.5
