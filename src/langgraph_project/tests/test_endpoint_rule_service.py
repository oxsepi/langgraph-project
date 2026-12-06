from __future__ import annotations

from decimal import Decimal
import json
from unittest.mock import MagicMock
import uuid

from langchain_core.messages import AIMessage, HumanMessage
import pytest

from langgraph_project.api.app import app
from langgraph_project.api.routes.workspaces import test_endpoint_rule as dry_run_endpoint_rule_route
from langgraph_project.api.schemas import EndpointRuleTestRequest
from langgraph_project.application.agent_tools import create_tool_from_endpoint
from langgraph_project.application.api_execution_service import (
    APIExecutionResult,
    APIExecutionService,
)
from langgraph_project.application.endpoint_rule_service import (
    EndpointRuleError,
    EndpointRuleService,
)
from langgraph_project.database.models.api_endpoint import (
    APIEndpoint,
    APIEndpointVersion,
    APIParameter,
)
from langgraph_project.database.models.api_field_mapping import APIFieldMapping
from langgraph_project.database.models.api_source import APISource
from langgraph_project.database.models.audit_event import AuditEvent
from langgraph_project.database.models.metric_definition import MetricDefinition
from langgraph_project.graph.builder import build_agent_graph
from langgraph_project.processing.field_mapping import extract_json_paths
from langgraph_project.processing.guard_pipeline import DataGuardPipeline
from langgraph_project.tests.test_agent_graph import ScriptedChatModel


def test_guard_pipeline_extracts_nested_json_converts_units_and_triggers_alert():
    metric_id = uuid.uuid4()
    metric = MetricDefinition(
        id=metric_id,
        workspace_id=uuid.uuid4(),
        key="well_pressure_psi",
        name="Well Pressure",
        data_type="number",
        unit="psi",
        metadata_json={
            "rules": [
                {
                    "id": "high_psi",
                    "operator": ">",
                    "threshold": 4000,
                    "severity": "CRITICAL",
                    "message": "Downhole pressure exceeded 4000 PSI",
                }
            ]
        },
        is_active=True,
    )
    mapping = APIFieldMapping(
        id=uuid.uuid4(),
        endpoint_version_id=uuid.uuid4(),
        metric_definition_id=metric_id,
        source_path="telemetry.sensors[0].pressure",
        transform_config={"source_unit": "bar", "round": 2},
        is_required=False,
        is_active=True,
    )

    # 300 bar ~= 4351.13 psi (> 4000 psi CRITICAL)
    payload = {
        "status": "success",
        "data": {
            "telemetry": {
                "sensors": [{"id": "S-1", "pressure": 300.0}],
            }
        },
    }

    result = DataGuardPipeline.evaluate_payload(
        payload,
        tool_name="get_rig_telemetry",
        mappings_by_operation={"get_rig_telemetry": [(mapping, metric)]},
    )

    assert result.has_critical_violation is True
    assert len(result.alerts) == 1
    assert result.alerts[0]["metric"] == "well_pressure_psi"
    assert result.alerts[0]["observed_value"] == pytest.approx(4351.13, abs=0.1)
    assert result.alerts[0]["source_path"] == "telemetry.sensors[0].pressure"
    assert result.alerts[0]["unit"] == "psi"


def test_dry_run_endpoint_rule_handles_temp_conversion_and_missing_path():
    # 122 F == 50 C (> 45 C WARNING)
    res = EndpointRuleService.test_endpoint_rule(
        sample_payload={"weather": {"current": {"temp_f": 122.0}}},
        source_path="weather.current.temp_f",
        operator=">",
        threshold=45.0,
        severity="WARNING",
        message="Extreme heat detected",
        unit="celsius",
        source_unit="fahrenheit",
    )
    assert res.error is None
    assert res.extracted_raw_value == 122.0
    assert res.evaluated_value == pytest.approx(50.0, abs=0.01)
    assert res.triggered is True
    assert res.message == "Extreme heat detected"

    missing = EndpointRuleService.test_endpoint_rule(
        sample_payload={"weather": {}},
        source_path="weather.nonexistent.temp",
        operator=">",
        threshold=10,
    )
    assert missing.triggered is False
    assert missing.error is not None
    assert "did not match" in missing.error


def test_create_endpoint_rule_validates_and_persists_models():
    workspace_id = uuid.uuid4()
    source_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()
    version_id = uuid.uuid4()

    endpoint = APIEndpoint(
        id=endpoint_id,
        api_source_id=source_id,
        operation_key="get_crypto_price",
        name="Get Crypto Price",
        description="Fetch spot price",
        is_enabled=True,
    )
    source = APISource(
        id=source_id,
        workspace_id=workspace_id,
        name="Crypto API",
        base_url="https://api.example.com",
        status="active",
        created_by=uuid.uuid4(),
    )
    version = APIEndpointVersion(
        id=version_id,
        endpoint_id=endpoint_id,
        version_number=1,
        http_method="GET",
        path="/price",
        timeout_seconds=Decimal("5.0"),
        is_active=True,
    )

    mock_session = MagicMock()
    # Queries: endpoint, source, active_version (via repo), existing_metric (None), existing_mapping (None)
    mock_session.scalars.return_value.first.side_effect = [
        endpoint,
        source,
        version,
        None,
        None,
    ]

    created = EndpointRuleService.create_endpoint_rule(
        session=mock_session,
        endpoint_id=endpoint_id,
        source_path="data.rates.BTC",
        operator=">",
        threshold=100000,
        severity="WARNING",
        message="BTC price crossed 100k",
    )

    assert created.source_path == "data.rates.BTC"
    assert created.operator == ">"
    assert created.threshold == 100000
    added_types = [type(c.args[0]) for c in mock_session.add.call_args_list]
    assert MetricDefinition in added_types
    assert APIFieldMapping in added_types
    assert AuditEvent in added_types
    mock_session.commit.assert_called_once()

    with pytest.raises(EndpointRuleError, match="Unsupported operator"):
        EndpointRuleService.create_endpoint_rule(
            session=MagicMock(),
            endpoint_id=endpoint_id,
            source_path="data.price",
            operator="invalid_op",
            threshold=10,
            severity="WARNING",
            message="bad",
        )


def test_graph_process_and_guard_uses_dynamic_endpoint_mappings():
    workspace_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()
    version_id = uuid.uuid4()

    endpoint = APIEndpoint(
        id=endpoint_id,
        operation_key="get_sensor_packet",
        name="Get Sensor Packet",
        description="Read nested sensor payload",
    )
    version = APIEndpointVersion(
        id=version_id,
        endpoint_id=endpoint_id,
        version_number=1,
        http_method="GET",
        path="/sensors/{id}",
        timeout_seconds=Decimal("5.0"),
    )
    params = [APIParameter(name="id", location="path", data_type="string", is_required=True)]

    mock_service = MagicMock(spec=APIExecutionService)
    mock_service.execute.return_value = APIExecutionResult(
        execution_id=uuid.uuid4(),
        status="succeeded",
        data={"nested": {"readings": [{"val": 92.5}]}},
        http_status=200,
    )

    tool = create_tool_from_endpoint(
        endpoint=endpoint,
        version=version,
        parameters=params,
        workspace_id=workspace_id,
        execution_service=mock_service,
    )

    metric_id = uuid.uuid4()
    metric = MetricDefinition(
        id=metric_id,
        workspace_id=workspace_id,
        key="sensor_temp_c",
        name="Sensor Temp",
        data_type="number",
        unit="celsius",
        metadata_json={
            "rules": [
                {
                    "id": "temp_crit",
                    "operator": ">=",
                    "threshold": 90.0,
                    "severity": "CRITICAL",
                    "message": "Sensor overheating!",
                }
            ]
        },
        is_active=True,
    )
    mapping = APIFieldMapping(
        id=uuid.uuid4(),
        endpoint_version_id=version_id,
        metric_definition_id=metric_id,
        source_path="nested.readings[0].val",
        transform_config={},
        is_required=False,
        is_active=True,
    )

    model = ScriptedChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[{"name": "get_sensor_packet", "args": {"id": "A1"}, "id": "call_1"}],
            ),
            AIMessage(content="CRITICAL: Sensor A1 is overheating at 92.5 C."),
        ]
    )

    graph = build_agent_graph(
        model,
        [tool],
        mappings_by_operation={"get_sensor_packet": [(mapping, metric)]},
    )

    final_state = graph.invoke({
        "messages": [HumanMessage(content="Check sensor A1")],
        "workspace_id": workspace_id,
    })

    assert final_state["has_critical_violation"] is True
    assert len(final_state["alerts"]) == 1
    assert final_state["alerts"][0]["metric"] == "sensor_temp_c"
    assert final_state["alerts"][0]["observed_value"] == 92.5


def test_endpoint_rules_routes_registered_in_openapi_and_dry_run():
    schema = app.openapi()
    assert "/api/endpoints/{endpoint_id}/rules" in schema["paths"]
    assert "/api/endpoints/{endpoint_id}/rules/{mapping_id}" in schema["paths"]
    assert "/api/endpoints/{endpoint_id}/rules/test" in schema["paths"]

    resp = dry_run_endpoint_rule_route(
        endpoint_id=uuid.uuid4(),
        payload=EndpointRuleTestRequest(
            sample_payload={"data": {"price": 75000}},
            source_path="data.price",
            operator="between",
            threshold=[70000, 80000],
            severity="INFO",
            message="Price in target band",
        ),
    )
    assert resp.triggered is True
    assert resp.evaluated_value == 75000


def test_extract_json_paths_and_discover_endpoint_paths():
    sample = {
        "current_weather": {"temperature": 18.4, "windspeed": 12.1},
        "results": [{"city": "Ilam", "lat": 33.63}],
    }
    paths = extract_json_paths(sample)
    path_map = {p.path: (p.value_type, p.sample_value) for p in paths}
    assert path_map["current_weather.temperature"] == ("number", 18.4)
    assert path_map["results[0].city"] == ("string", "Ilam")
    assert path_map["results[0].lat"] == ("number", 33.63)

    schema = app.openapi()
    assert "/api/endpoints/{endpoint_id}/parameters" in schema["paths"]
    assert "/api/endpoints/{endpoint_id}/discover-paths" in schema["paths"]

    workspace_id = uuid.uuid4()
    source_id = uuid.uuid4()
    endpoint_id = uuid.uuid4()
    ep = APIEndpoint(
        id=endpoint_id,
        api_source_id=source_id,
        operation_key="get_live_weather",
        name="Live Weather",
        description="Weather",
    )
    src = APISource(
        id=source_id,
        workspace_id=workspace_id,
        name="Open-Meteo",
        base_url="https://api.open-meteo.com",
        status="active",
        created_by=uuid.uuid4(),
    )
    mock_session = MagicMock()
    mock_session.scalars.return_value.first.side_effect = [ep, src]

    mock_exec = MagicMock(spec=APIExecutionService)
    mock_exec.execute.return_value = APIExecutionResult(
        execution_id=uuid.uuid4(),
        status="succeeded",
        data=sample,
        http_status=200,
    )

    data, discovered, err = EndpointRuleService.discover_endpoint_paths(
        session=mock_session,
        endpoint_id=endpoint_id,
        execution_service=mock_exec,
        parameters={"latitude": 33.63, "longitude": 46.42},
    )
    assert err is None
    assert data == sample
    assert any(p.path == "current_weather.temperature" for p in discovered)


def test_when_filter_isolates_multiple_rules_on_same_endpoint():
    metric_id = uuid.uuid4()
    metric = MetricDefinition(
        id=metric_id,
        workspace_id=uuid.uuid4(),
        key="get_crypto_price_price",
        name="Crypto Price",
        data_type="number",
        metadata_json={
            "rules": [
                {
                    "id": "btc_high",
                    "operator": ">",
                    "threshold": 46700,
                    "severity": "WARNING",
                    "message": "BTC above 46700",
                    "when_path": "symbol",
                    "when_equals": "BTCUSDT",
                },
                {
                    "id": "eth_low",
                    "operator": "<",
                    "threshold": 1450,
                    "severity": "WARNING",
                    "message": "ETH below 1450",
                    "when_path": "symbol",
                    "when_equals": "ETHUSDT",
                },
            ]
        },
        is_active=True,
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

    # DOGE at 0.15 must NOT trigger ETH < 1450
    doge_out = DataGuardPipeline.evaluate_payload(
        {"status": "success", "data": {"symbol": "DOGEUSDT", "price": "0.15"}},
        tool_name="get_crypto_price",
        mappings_by_operation={"get_crypto_price": [(mapping, metric)]},
    )
    assert doge_out.alerts == []

    # ETH at 1440 MUST trigger only eth_low
    eth_out = DataGuardPipeline.evaluate_payload(
        {"status": "success", "data": {"symbol": "ETHUSDT", "price": "1440.66"}},
        tool_name="get_crypto_price",
        mappings_by_operation={"get_crypto_price": [(mapping, metric)]},
    )
    assert len(eth_out.alerts) == 1
    assert eth_out.alerts[0]["rule_id"] == "eth_low"
