from __future__ import annotations

import io
import json
from unittest.mock import MagicMock
import uuid

from fastapi import UploadFile
import pytest

from langgraph_project.api.app import app
from langgraph_project.api.routes.workspaces import (
    import_openapi_source,
    preview_openapi_source_import,
)
from langgraph_project.application.openapi_import_service import (
    OpenAPIImportError,
    OpenAPIImportService,
)
from langgraph_project.database.models.api_endpoint import (
    APIEndpoint,
    APIEndpointVersion,
    APIParameter,
)
from langgraph_project.database.models.api_source import APIAuthConfig, APISource
from langgraph_project.database.models.audit_event import AuditEvent
from langgraph_project.database.models.workspace import Workspace


def test_parse_openapi3_json_extracts_base_url_auth_params_and_body():
    spec = {
        "openapi": "3.0.3",
        "info": {
            "title": "Industrial Telemetry API",
            "version": "2.1",
            "description": "Real-time well sensor telemetry",
        },
        "servers": [
            {
                "url": "https://{env}.telemetry.example.com/v2",
                "variables": {"env": {"default": "api"}},
            }
        ],
        "components": {
            "securitySchemes": {
                "BearerAuth": {"type": "http", "scheme": "bearer"}
            },
            "schemas": {
                "CommandPayload": {
                    "type": "object",
                    "properties": {"valve": {"type": "string"}, "target_psi": {"type": "number"}},
                    "required": ["valve"],
                }
            },
        },
        "paths": {
            "/wells/{well_id}/pressure": {
                "parameters": [
                    {
                        "name": "well_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                        "description": "Target well identifier",
                    }
                ],
                "get": {
                    "operationId": "getWellPressure",
                    "summary": "Get Well Pressure",
                    "parameters": [
                        {
                            "name": "unit",
                            "in": "query",
                            "required": False,
                            "schema": {"type": "string", "enum": ["psi", "bar"], "default": "psi"},
                        }
                    ],
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "object",
                                        "properties": {"pressure_psi": {"type": "number"}},
                                    }
                                }
                            },
                        }
                    },
                },
                "post": {
                    "operationId": "sendValveCommand",
                    "summary": "Send Valve Command",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/CommandPayload"}
                            }
                        },
                    },
                    "responses": {"200": {"description": "Accepted"}},
                },
            }
        },
    }

    parsed = OpenAPIImportService.parse_spec_bytes(
        json.dumps(spec).encode("utf-8"),
        filename="telemetry.json",
    )

    assert parsed.spec_version == "openapi:3.0.3"
    assert parsed.source_name == "Industrial Telemetry API"
    assert parsed.version == "2.1"
    assert parsed.base_url == "https://api.telemetry.example.com/v2"
    assert parsed.auth.auth_type == "bearer"
    assert len(parsed.endpoints) == 2

    get_ep = parsed.endpoints[0]
    assert get_ep.operation_key == "getwellpressure"
    assert get_ep.http_method == "GET"
    assert get_ep.path == "/wells/{well_id}/pressure"
    assert len(get_ep.parameters) == 2
    unit_param = next(p for p in get_ep.parameters if p.name == "unit")
    assert unit_param.location == "query"
    assert unit_param.default_value == "psi"
    assert unit_param.validation_rules == {"enum": ["psi", "bar"]}
    assert get_ep.response_schema is not None

    post_ep = parsed.endpoints[1]
    assert post_ep.http_method == "POST"
    assert post_ep.request_body_schema is not None
    assert "valve" in post_ep.request_body_schema["properties"]


def test_parse_swagger2_yaml_extracts_apikey_query_and_skips_cookie():
    yaml_spec = """
swagger: "2.0"
info:
  title: Weather Service
  version: "1.0"
host: api.weather.example.com
basePath: /v1
schemes:
  - https
securityDefinitions:
  ApiKeyQuery:
    type: apiKey
    in: query
    name: appid
paths:
  /forecast:
    get:
      summary: Fetch Forecast
      parameters:
        - name: city
          in: query
          required: true
          type: string
        - name: session_cookie
          in: cookie
          type: string
      responses:
        "200":
          description: Success
"""
    parsed = OpenAPIImportService.parse_spec_bytes(
        yaml_spec.encode("utf-8"),
        filename="weather.yaml",
    )

    assert parsed.spec_version == "swagger:2.0"
    assert parsed.base_url == "https://api.weather.example.com/v1"
    assert parsed.auth.auth_type == "api_key"
    assert parsed.auth.placement == "query"
    assert parsed.auth.param_name == "appid"
    assert len(parsed.endpoints) == 1
    assert [p.name for p in parsed.endpoints[0].parameters] == ["city"]
    assert any("cookie" in w for w in parsed.warnings)


def test_parse_invalid_specs_raise_error():
    with pytest.raises(OpenAPIImportError, match="empty"):
        OpenAPIImportService.parse_spec_bytes(b"   ", filename="empty.json")

    with pytest.raises(OpenAPIImportError, match="missing 'openapi' or 'swagger'"):
        OpenAPIImportService.parse_spec_bytes(b'{"paths": {}}', filename="bad.json")


def test_import_to_workspace_persists_selected_endpoints():
    workspace_id = uuid.uuid4()
    ws = Workspace(
        id=workspace_id,
        name="Ops",
        slug="ops",
        status="active",
        created_by=uuid.uuid4(),
    )

    mock_session = MagicMock()
    mock_session.scalars.return_value.first.side_effect = [ws, None]

    spec = {
        "openapi": "3.0.0",
        "info": {"title": "Crypto Feed", "version": "1.0"},
        "servers": [{"url": "https://api.crypto.example.com"}],
        "paths": {
            "/price": {
                "get": {
                    "operationId": "get_price",
                    "summary": "Get Price",
                    "parameters": [{"name": "symbol", "in": "query", "required": True, "schema": {"type": "string"}}],
                    "responses": {"200": {"description": "OK"}},
                }
            },
            "/history": {
                "get": {
                    "operationId": "get_history",
                    "summary": "Get History",
                    "responses": {"200": {"description": "OK"}},
                }
            },
        },
    }
    parsed = OpenAPIImportService.parse_spec_bytes(json.dumps(spec).encode("utf-8"), "crypto.json")

    source, count = OpenAPIImportService.import_to_workspace(
        session=mock_session,
        workspace_id=workspace_id,
        parsed=parsed,
        selected_operation_keys={"get_price"},
    )

    assert count == 1
    assert source.name == "Crypto Feed"
    added_types = [type(call.args[0]) for call in mock_session.add.call_args_list]
    assert APISource in added_types
    assert APIAuthConfig in added_types
    assert APIEndpoint in added_types
    assert APIEndpointVersion in added_types
    assert APIParameter in added_types
    assert AuditEvent in added_types
    mock_session.commit.assert_called_once()


def test_import_preview_and_commit_api_endpoints():
    schema = app.openapi()
    assert "/api/workspaces/{workspace_id}/sources/import/preview" in schema["paths"]
    assert "/api/workspaces/{workspace_id}/sources/import" in schema["paths"]

    workspace_id = uuid.uuid4()
    ws = Workspace(
        id=workspace_id,
        name="Geo",
        slug="geo",
        status="active",
        created_by=uuid.uuid4(),
    )
    mock_session = MagicMock()
    mock_session.scalars.return_value.first.side_effect = [ws, ws, None]

    spec_bytes = json.dumps({
        "openapi": "3.0.1",
        "info": {"title": "Geo API", "version": "1.0"},
        "servers": [{"url": "https://geo.example.com"}],
        "paths": {
            "/locate": {
                "get": {
                    "operationId": "locate_city",
                    "summary": "Locate City",
                    "parameters": [{"name": "q", "in": "query", "required": True, "schema": {"type": "string"}}],
                    "responses": {"200": {"description": "OK"}},
                }
            }
        },
    }).encode("utf-8")

    preview_file = UploadFile(file=io.BytesIO(spec_bytes), filename="geo.json")
    preview_data = preview_openapi_source_import(
        workspace_id=workspace_id,
        file=preview_file,
        session=mock_session,
    )
    assert preview_data.source_name == "Geo API"
    assert len(preview_data.endpoints) == 1
    assert preview_data.endpoints[0].operation_key == "locate_city"

    import_file = UploadFile(file=io.BytesIO(spec_bytes), filename="geo.json")
    import_data = import_openapi_source(
        workspace_id=workspace_id,
        file=import_file,
        source_name="Geo API Custom",
        selected_operation_keys=json.dumps(["locate_city"]),
        session=mock_session,
    )
    assert import_data.name == "Geo API Custom"
    assert import_data.endpoints_count == 1
