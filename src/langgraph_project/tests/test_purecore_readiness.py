from __future__ import annotations

import json
from unittest.mock import MagicMock, patch
import uuid

from langgraph_project.application.agent_tools import create_tool_from_endpoint
from langgraph_project.application.api_execution_service import APIExecutionResult
from langgraph_project.application.monitor_service import RuleMonitorService
from langgraph_project.application.openapi_import_service import OpenAPIImportService
from langgraph_project.database.models.api_endpoint import APIEndpoint, APIEndpointVersion
from langgraph_project.database.models.api_field_mapping import APIFieldMapping
from langgraph_project.database.models.api_source import APISource
from langgraph_project.database.models.metric_definition import MetricDefinition


def test_postman_purecore_preserves_dynamic_path_params_with_defaults() -> None:
    postman_doc = {
        "info": {
            "name": "PureCore Main Panel",
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
        },
        "auth": {
            "type": "bearer",
            "bearer": [{"key": "token", "value": "{{accessToken}}", "type": "string"}],
        },
        "variable": [
            {"key": "baseUrl", "value": "https://wsim.scu.ac.ir"},
            {"key": "sessionId", "value": "47"},
            {"key": "createdSessionId", "value": ""},
        ],
        "item": [
            {
                "name": "Data display",
                "request": {
                    "method": "GET",
                    "url": {
                        "raw": "{{baseUrl}}/api/simulation/sessions/{{sessionId}}/panel/data-display",
                    },
                },
            },
            {
                "name": "Start created session",
                "request": {
                    "method": "POST",
                    "url": {"raw": "{{baseUrl}}/api/simulation/start"},
                    "body": {
                        "mode": "raw",
                        "raw": json.dumps({"session_id": 47, "speed": 1.0}),
                    },
                },
            },
            {
                "name": "Stop created session",
                "request": {
                    "method": "POST",
                    "url": {
                        "raw": "{{baseUrl}}/api/simulation/stop?session_id={{createdSessionId}}&reason=user_initiated",
                        "query": [
                            {"key": "session_id", "value": "{{createdSessionId}}"},
                            {"key": "reason", "value": "user_initiated"},
                        ],
                    },
                },
            },
        ],
    }

    parsed = OpenAPIImportService.parse_spec_bytes(
        json.dumps(postman_doc).encode("utf-8"),
        filename="purecore.postman_collection.json",
    )

    assert parsed.base_url == "https://wsim.scu.ac.ir"
    assert parsed.auth.auth_type == "bearer"
    assert len(parsed.endpoints) == 3

    ep_display = next(e for e in parsed.endpoints if "data-display" in e.path)
    assert ep_display.path == "/api/simulation/sessions/{sessionId}/panel/data-display"
    assert len(ep_display.parameters) == 1
    assert ep_display.parameters[0].name == "sessionId"
    assert ep_display.parameters[0].location == "path"
    assert ep_display.parameters[0].default_value == "47"

    ep_start = next(e for e in parsed.endpoints if e.path == "/api/simulation/start")
    assert ep_start.request_body_schema is not None
    assert "session_id" in ep_start.request_body_schema["properties"]
    assert "speed" in ep_start.request_body_schema["properties"]

    ep_stop = next(e for e in parsed.endpoints if e.path == "/api/simulation/stop")
    q_session = next(p for p in ep_stop.parameters if p.name == "session_id")
    q_reason = next(p for p in ep_stop.parameters if p.name == "reason")
    assert q_session.default_value is None  # unresolved {{createdSessionId}} becomes None, not literal template
    assert q_reason.default_value == "user_initiated"


def test_post_tool_description_lists_request_body_schema_fields() -> None:
    ep = APIEndpoint(
        id=uuid.uuid4(),
        operation_key="start_created_session",
        name="Start created session",
        description="Start a drilling simulation session.",
    )
    ver = APIEndpointVersion(
        id=uuid.uuid4(),
        endpoint_id=ep.id,
        version_number=1,
        http_method="POST",
        path="/api/simulation/start",
        request_body_schema={
            "type": "object",
            "required": ["session_id"],
            "properties": {
                "session_id": {"type": "integer"},
                "speed": {"type": "number"},
            },
        },
    )
    tool = create_tool_from_endpoint(
        endpoint=ep,
        version=ver,
        parameters=[],
        workspace_id=uuid.uuid4(),
        execution_service=MagicMock(),
    )
    assert "session_id (integer, required)" in tool.description
    assert "speed (number, optional)" in tool.description


def test_monitor_service_deduplicates_stagnant_simulation_step_number() -> None:
    ws_id = uuid.uuid4()
    ep_id = uuid.uuid4()
    source = APISource(id=uuid.uuid4(), workspace_id=ws_id, name="PureCore", base_url="https://wsim.scu.ac.ir")
    endpoint = APIEndpoint(id=ep_id, api_source_id=source.id, operation_key="data_display", name="Data Display")
    mapping = APIFieldMapping(
        id=uuid.uuid4(),
        endpoint_version_id=uuid.uuid4(),
        metric_definition_id=uuid.uuid4(),
        source_path="rop",
        is_active=True,
    )
    metric = MetricDefinition(
        id=mapping.metric_definition_id,
        workspace_id=ws_id,
        key="rop",
        name="ROP",
        data_type="number",
        unit="m/h",
        metadata_json={
            "rules": [
                {
                    "id": "rop_low",
                    "operator": "<",
                    "threshold": 5.0,
                    "severity": "WARNING",
                    "message": "ROP dropped below 5",
                }
            ]
        },
        is_active=True,
    )

    mock_exec = MagicMock()
    mock_exec.execute.side_effect = [
        APIExecutionResult(execution_id=uuid.uuid4(), status="succeeded", data={"rop": 12.4, "step_number": 100}),
        APIExecutionResult(execution_id=uuid.uuid4(), status="succeeded", data={"rop": 12.4, "step_number": 100}),
        APIExecutionResult(execution_id=uuid.uuid4(), status="succeeded", data={"rop": 13.1, "step_number": 101}),
    ]

    svc = RuleMonitorService(execution_service=mock_exec)
    mock_session = MagicMock()

    with patch("langgraph_project.application.monitor_service.MeasurementRepository") as mock_repo_cls:
        repo_inst = mock_repo_cls.return_value

        # Poll 1: step_number=100 -> recorded
        svc._execute_and_evaluate(mock_session, source, endpoint, mapping, metric, "rop_low", {"sessionId": 47})
        assert repo_inst.record_measurement.call_count == 1

        # Poll 2: step_number=100 again (stagnant) -> skipped!
        svc._execute_and_evaluate(mock_session, source, endpoint, mapping, metric, "rop_low", {"sessionId": 47})
        assert repo_inst.record_measurement.call_count == 1

        # Poll 3: step_number=101 (advanced) -> recorded!
        svc._execute_and_evaluate(mock_session, source, endpoint, mapping, metric, "rop_low", {"sessionId": 47})
        assert repo_inst.record_measurement.call_count == 2
