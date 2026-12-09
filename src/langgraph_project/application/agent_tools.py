from __future__ import annotations

import json
import uuid
from typing import Any, Callable

from langchain_core.tools import StructuredTool
from langgraph.config import get_stream_writer
from pydantic import BaseModel, Field, create_model
from sqlalchemy.orm import Session

from langgraph_project.application.api_execution_service import APIExecutionService
from langgraph_project.application.exceptions import (
    ApplicationServiceError,
    ParameterValidationError,
    ResourceNotActiveError,
    ResourceNotFoundError,
)
from langgraph_project.application.secrets import SecretNotFoundError
from langgraph_project.database.models.api_endpoint import (
    APIEndpoint,
    APIEndpointVersion,
    APIParameter,
)
from langgraph_project.database.repositories.endpoint_repository import EndpointRepository

_PYTHON_TYPE_MAP: dict[str, type] = {
    "string": str,
    "integer": int,
    "number": float,
    "boolean": bool,
    "array": list,
    "object": dict,
}

BODY_METHODS = {"POST", "PUT", "PATCH"}


class ToolSchemaBuildError(Exception):
    """Raised when an endpoint parameter schema cannot be converted into a tool schema."""


def _build_tool_description(
    endpoint: APIEndpoint,
    version: APIEndpointVersion,
    parameters: list[APIParameter],
) -> str:
    sections = [
        f"Operation: {endpoint.name} ({endpoint.operation_key})",
        f"Description: {endpoint.description}",
        f"HTTP Method: {version.http_method}",
        f"Path: {version.path}",
    ]

    if parameters:
        param_lines = ["Parameters:"]
        for p in parameters:
            req_str = "required" if p.is_required else f"optional, default={p.default_value!r}"
            desc = f": {p.description}" if p.description else ""
            rule_hints: list[str] = []
            rules = p.validation_rules if isinstance(p.validation_rules, dict) else {}
            if rules.get("auto_uppercase") or rules.get("uppercase"):
                rule_hints.append("auto-uppercased")
            if rules.get("aliases"):
                alias_items = [f"{k}->{v}" for k, v in list(rules["aliases"].items())[:3]]
                rule_hints.append(f"aliases: {', '.join(alias_items)}")
            if rules.get("enum"):
                rule_hints.append(f"enum: {rules['enum']}")
            rules_str = f" [{'; '.join(rule_hints)}]" if rule_hints else (f" [rules: {p.validation_rules}]" if p.validation_rules else "")
            param_lines.append(
                f"  - {p.name} ({p.location}, {p.data_type}, {req_str}){rules_str}{desc}"
            )
        sections.append("\n".join(param_lines))

    if version.http_method in BODY_METHODS or version.request_body_schema:
        schema = version.request_body_schema if isinstance(version.request_body_schema, dict) else {}
        props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        req_fields = set(schema.get("required") or []) if isinstance(schema.get("required"), list) else set()
        if props:
            body_lines = ["Request Body (pass as 'body' JSON object with these fields):"]
            for fname, fmeta in props.items():
                ftype = (fmeta.get("type") if isinstance(fmeta, dict) else None) or "any"
                freq = "required" if fname in req_fields else "optional"
                fdesc = f": {fmeta.get('description')}" if (isinstance(fmeta, dict) and fmeta.get("description")) else ""
                body_lines.append(f"  - {fname} ({ftype}, {freq}){fdesc}")
            sections.append("\n".join(body_lines))
        else:
            sections.append("Request Body: Accepts a 'body' JSON object containing payload fields.")

    return "\n\n".join(sections)


def _create_args_schema_for_endpoint(
    operation_key: str,
    version: APIEndpointVersion,
    parameters: list[APIParameter],
) -> type:
    field_definitions: dict[str, tuple[type, Any]] = {}
    seen_names: set[str] = set()

    for param in parameters:
        if param.name in seen_names:
            raise ToolSchemaBuildError(
                f"Duplicate parameter name '{param.name}' detected for endpoint '{operation_key}'."
            )
        seen_names.add(param.name)

        if param.name == "body":
            raise ToolSchemaBuildError(
                f"Parameter name 'body' in endpoint '{operation_key}' conflicts with the reserved payload field."
            )

        if param.data_type not in _PYTHON_TYPE_MAP:
            raise ToolSchemaBuildError(
                f"Unsupported data_type '{param.data_type}' for parameter '{param.name}' in endpoint '{operation_key}'."
            )

        py_type = _PYTHON_TYPE_MAP[param.data_type]
        default_val = ... if param.is_required else param.default_value

        param_desc = param.description or f"Input value for '{param.name}' ({param.data_type})."
        rules = param.validation_rules if isinstance(param.validation_rules, dict) else {}
        rule_hints: list[str] = []
        if rules.get("auto_uppercase") or rules.get("uppercase"):
            rule_hints.append("auto-uppercased")
        if rules.get("aliases"):
            alias_items = [f"{k}->{v}" for k, v in list(rules["aliases"].items())[:3]]
            rule_hints.append(f"aliases: {', '.join(alias_items)}")
        if rules.get("enum"):
            rule_hints.append(f"allowed: {rules['enum']}")
        if rule_hints:
            param_desc = f"{param_desc} [{'; '.join(rule_hints)}]"

        field_definitions[param.name] = (
            py_type,
            Field(default=default_val, description=param_desc),
        )

    if version.http_method in BODY_METHODS or version.request_body_schema:
        is_body_required = bool(version.request_body_schema)
        field_definitions["body"] = (
            dict,
            Field(
                default=... if is_body_required else None,
                description="JSON body payload for this request.",
            ),
        )

    return create_model(
        f"{operation_key.capitalize()}ArgsSchema",
        **field_definitions,
    )


def _emit_tool_stream_event(payload: dict[str, Any]) -> None:
    """Safely emit a live tool execution event if running inside a LangGraph stream."""
    try:
        writer = get_stream_writer()
        writer(payload)
    except Exception:
        pass


def _make_tool_executor(
    execution_service: APIExecutionService,
    workspace_id: uuid.UUID,
    endpoint_id: uuid.UUID,
    has_body: bool,
    operation_key: str = "",
) -> Callable[..., str]:
    def _execute(**kwargs: Any) -> str:
        json_body = None
        parameters = dict(kwargs)

        if has_body and "body" in parameters:
            json_body = parameters.pop("body")

        if operation_key:
            _emit_tool_stream_event({
                "event": "tool_executing",
                "tool": operation_key,
                "args": parameters,
            })

        try:
            result = execution_service.execute(
                workspace_id=workspace_id,
                endpoint_id=endpoint_id,
                parameters=parameters,
                json_body=json_body,
            )
        except ParameterValidationError as exc:
            return json.dumps(
                {
                    "status": "error",
                    "error_code": "PARAMETER_VALIDATION_ERROR",
                    "error_message": str(exc),
                    "retryable": True,
                },
                ensure_ascii=False,
            )
        except (ResourceNotFoundError, ResourceNotActiveError) as exc:
            return json.dumps(
                {
                    "status": "error",
                    "error_code": "RESOURCE_UNAVAILABLE",
                    "error_message": str(exc),
                    "retryable": False,
                },
                ensure_ascii=False,
            )
        except (SecretNotFoundError, ApplicationServiceError):
            return json.dumps(
                {
                    "status": "error",
                    "error_code": "CONFIGURATION_ERROR",
                    "error_message": "The endpoint configuration or authentication credentials are invalid.",
                    "retryable": False,
                },
                ensure_ascii=False,
            )

        if result.status == "succeeded":
            return json.dumps(
                {"status": "success", "data": result.data},
                ensure_ascii=False,
            )

        return json.dumps(
            {
                "status": "error",
                "error_code": result.error_code,
                "error_message": result.error_message,
                "retryable": result.status == "timeout",
            },
            ensure_ascii=False,
        )

    return _execute


def create_tool_from_endpoint(
    endpoint: APIEndpoint,
    version: APIEndpointVersion,
    parameters: list[APIParameter],
    workspace_id: uuid.UUID,
    execution_service: APIExecutionService,
) -> StructuredTool:
    has_body = version.http_method in BODY_METHODS or bool(version.request_body_schema)
    args_schema = _create_args_schema_for_endpoint(
        endpoint.operation_key,
        version,
        parameters,
    )
    description = _build_tool_description(endpoint, version, parameters)
    executor = _make_tool_executor(
        execution_service=execution_service,
        workspace_id=workspace_id,
        endpoint_id=endpoint.id,
        has_body=has_body,
        operation_key=endpoint.operation_key,
    )

    return StructuredTool(
        name=endpoint.operation_key,
        description=description,
        args_schema=args_schema,
        func=executor,
    )


def load_workspace_tools(
    session: Session,
    workspace_id: uuid.UUID,
    execution_service: APIExecutionService,
    *,
    endpoint_repository_factory: Callable[[Session], EndpointRepository] = EndpointRepository,
) -> list[StructuredTool]:
    endpoint_repo = endpoint_repository_factory(session)
    available_endpoints = endpoint_repo.list_available_by_workspace(workspace_id)

    tools: list[StructuredTool] = []
    for endpoint in available_endpoints:
        active_version = endpoint_repo.get_active_version(endpoint.id)
        if active_version is None:
            continue

        parameters = endpoint_repo.list_parameters(active_version.id)
        tool = create_tool_from_endpoint(
            endpoint=endpoint,
            version=active_version,
            parameters=parameters,
            workspace_id=workspace_id,
            execution_service=execution_service,
        )
        tools.append(tool)

    return tools


class _ProposeMonitoringRuleArgs(BaseModel):
    endpoint_operation_key: str = Field(
        ...,
        description="Exact operation_key (tool name) of the workspace API endpoint to monitor.",
    )
    source_path: str = Field(
        ...,
        description="JSON field path in the endpoint response to monitor (e.g. 'price', 'rop', 'standpipe_pressure', 'current.temperature_2m').",
    )
    operator: str = Field(
        default=">",
        description="Comparison operator: '>', '>=', '<', '<=', '==', '!=', or 'between'.",
    )
    threshold: float | list[float] = Field(
        ...,
        description="Numeric threshold value (or [min, max] for 'between').",
    )
    severity: str = Field(
        default="WARNING",
        description="Alert severity: 'INFO', 'WARNING', or 'CRITICAL'.",
    )
    message: str = Field(
        ...,
        description="Clear human-readable alert message when the threshold is breached.",
    )
    name: str | None = Field(
        default=None,
        description="Descriptive rule name including the specific entity/target (e.g. 'Brent Oil $95 Alert' or 'Session 47 Low ROP Alert').",
    )
    unit: str | None = Field(
        default=None,
        description="Optional measurement unit (e.g. 'USD', 'psi', 'm/h', 'C').",
    )
    monitor_enabled: bool = Field(
        default=True,
        description="Whether to enable background scheduled polling once the user approves.",
    )
    monitor_interval_seconds: int = Field(
        default=30,
        description="Background polling interval in seconds (minimum 10).",
    )
    monitor_parameters: dict[str, Any] = Field(
        default_factory=dict,
        description="Exact endpoint parameters to pass during background polling (e.g. {'type': 'brent'} or {'sessionId': 47}).",
    )


def build_propose_rule_tool(available_tool_names: list[str] | None = None) -> StructuredTool:
    """Built-in HITL tool that emits a structured deterministic rule proposal for human approval."""

    def _propose_rule(
        endpoint_operation_key: str,
        source_path: str,
        operator: str = ">",
        threshold: float | list[float] = 0.0,
        severity: str = "WARNING",
        message: str = "",
        name: str | None = None,
        unit: str | None = None,
        monitor_enabled: bool = True,
        monitor_interval_seconds: int = 30,
        monitor_parameters: dict[str, Any] | None = None,
    ) -> str:
        valid_ops = {">", ">=", "<", "<=", "==", "!=", "between"}
        clean_op = operator.strip() if operator.strip() in valid_ops else ">"
        valid_sev = {"INFO", "WARNING", "CRITICAL"}
        clean_sev = severity.strip().upper() if severity.strip().upper() in valid_sev else "WARNING"

        params_dict = dict(monitor_parameters or {})
        if name and name.strip():
            clean_name = name.strip()
        elif params_dict:
            first_entity = str(next(iter(params_dict.values()))).strip()
            clean_name = f"{first_entity} {source_path.strip()} monitor".strip()
        else:
            clean_name = f"{endpoint_operation_key.strip()} · {source_path.strip()}"

        proposal = {
            "endpoint_operation_key": endpoint_operation_key.strip(),
            "name": clean_name,
            "source_path": source_path.strip(),
            "operator": clean_op,
            "threshold": threshold,
            "severity": clean_sev,
            "message": message.strip() or f"Alert: {source_path.strip()} {clean_op} {threshold}",
            "unit": unit.strip() if unit and unit.strip() else None,
            "monitor_enabled": bool(monitor_enabled),
            "monitor_interval_seconds": max(10, int(monitor_interval_seconds or 30)),
            "monitor_parameters": params_dict,
        }
        return json.dumps(
            {
                "status": "proposal_ready",
                "rule_proposal": proposal,
                "note": "Draft rule prepared for human review and approval in the UI. Do NOT claim it is already active.",
            },
            ensure_ascii=False,
        )

    names_hint = (
        f" Available workspace endpoints: {', '.join(available_tool_names)}."
        if available_tool_names
        else ""
    )
    return StructuredTool(
        name="propose_monitoring_rule",
        description=(
            "Create a Human-in-the-Loop deterministic monitoring rule proposal for the user to review and approve in the UI. "
            "Use this tool whenever the user asks to monitor a metric, watch a condition, or alert when a value crosses a threshold."
            + names_hint
        ),
        args_schema=_ProposeMonitoringRuleArgs,
        func=_propose_rule,
    )