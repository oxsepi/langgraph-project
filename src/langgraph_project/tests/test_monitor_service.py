from __future__ import annotations

from unittest.mock import MagicMock
import uuid

from langgraph_project.api.app import app
from langgraph_project.application.api_execution_service import (
    APIExecutionResult,
    APIExecutionService,
)
from langgraph_project.application.monitor_service import RuleMonitorService
from langgraph_project.database.models.api_endpoint import APIEndpoint
from langgraph_project.database.models.api_field_mapping import APIFieldMapping
from langgraph_project.database.models.api_source import APISource
from langgraph_project.database.models.audit_event import AuditEvent
from langgraph_project.database.models.metric_definition import MetricDefinition


def test_rule_monitor_service_polls_on_interval_and_records_breach():
    workspace_id = uuid.uuid4()
    source_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()
    metric_id = uuid.uuid4()

    source = APISource(
        id=source_id,
        workspace_id=workspace_id,
        name="Crypto API",
        base_url="https://api.example.com",
        status="active",
        created_by=uuid.uuid4(),
    )
    endpoint = APIEndpoint(
        id=endpoint_id,
        api_source_id=source_id,
        operation_key="get_crypto_price",
        name="Get Crypto Price",
        description="Spot price",
        is_enabled=True,
    )
    mapping = APIFieldMapping(
        id=uuid.uuid4(),
        endpoint_version_id=uuid.uuid4(),
        metric_definition_id=metric_id,
        source_path="price",
        transform_config={},
        is_required=False,
        is_active=True,
    )
    metric = MetricDefinition(
        id=metric_id,
        workspace_id=workspace_id,
        key="get_crypto_price_price",
        name="Crypto Price",
        data_type="number",
        metadata_json={
            "rules": [
                {
                    "id": "eth_watch",
                    "operator": "<",
                    "threshold": 1450,
                    "severity": "WARNING",
                    "message": "ETH dropped below 1450",
                    "when_path": "symbol",
                    "when_equals": "ETHUSDT",
                    "monitor_interval_seconds": 60,
                    "monitor_parameters": {"symbol": "ETHUSDT"},
                    "monitor_enabled": True,
                }
            ]
        },
        is_active=True,
    )

    mock_session = MagicMock()
    mock_session.execute.return_value.all.return_value = [(source, endpoint, mapping, metric)]

    mock_exec = MagicMock(spec=APIExecutionService)
    mock_exec.execute.return_value = APIExecutionResult(
        execution_id=uuid.uuid4(),
        status="succeeded",
        data={"symbol": "ETHUSDT", "price": "1440.50"},
        http_status=200,
    )

    svc = RuleMonitorService(execution_service=mock_exec)

    # Tick 1 at t=100 -> due, executes and triggers alert
    res1 = svc.run_due_checks(mock_session, now_monotonic=100.0)
    assert len(res1) == 1
    assert res1[0]["last_status"] == "triggered"
    assert res1[0]["last_value"] == "1440.50"
    mock_exec.execute.assert_called_once_with(
        workspace_id=workspace_id,
        endpoint_id=endpoint_id,
        parameters={"symbol": "ETHUSDT"},
    )
    assert any(isinstance(c.args[0], AuditEvent) for c in mock_session.add.call_args_list)

    st = svc.get_status()
    assert len(st["recent_alerts"]) == 1
    assert st["recent_alerts"][0]["rule_id"] == "eth_watch"

    # Tick 2 at t=120 (< 60s elapsed) -> NOT due, skipped
    res2 = svc.run_due_checks(mock_session, now_monotonic=120.0)
    assert res2 == []
    assert mock_exec.execute.call_count == 1

    # Clear alerts
    assert svc.clear_alerts() == 1
    assert svc.get_status()["recent_alerts"] == []


def test_monitor_routes_registered_in_openapi():
    schema = app.openapi()
    assert "/api/monitor/status" in schema["paths"]
    assert "/api/monitor/alerts/clear" in schema["paths"]
    assert "/api/monitor/rules/{metric_key}/{rule_id}/check-now" in schema["paths"]
    assert "/api/monitor/rules/{metric_key}/{rule_id}" in schema["paths"]
