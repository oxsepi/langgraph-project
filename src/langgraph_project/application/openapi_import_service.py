from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session
import yaml

from langgraph_project.application.exceptions import (
    ApplicationServiceError,
    ResourceNotFoundError,
)
from langgraph_project.database.models.api_endpoint import (
    APIEndpoint,
    APIEndpointVersion,
    APIParameter,
)
from langgraph_project.database.models.api_source import APIAuthConfig, APISource
from langgraph_project.database.models.audit_event import AuditEvent
from langgraph_project.database.models.workspace import Workspace

SUPPORTED_HTTP_METHODS = ("get", "post", "put", "patch", "delete")
SUPPORTED_PARAM_LOCATIONS = {"query", "path", "header"}
SUPPORTED_DATA_TYPES = {"string", "integer", "number", "boolean", "array", "object"}


class OpenAPIImportError(ApplicationServiceError):
    """Raised when an OpenAPI/Swagger specification cannot be parsed or imported."""


@dataclass(frozen=True, slots=True)
class ParsedParameterSpec:
    name: str
    location: str
    data_type: str
    is_required: bool
    default_value: Any = None
    description: str | None = None
    validation_rules: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class ParsedEndpointSpec:
    operation_key: str
    name: str
    http_method: str
    path: str
    description: str
    parameters: list[ParsedParameterSpec] = field(default_factory=list)
    request_body_schema: dict[str, Any] | None = None
    response_schema: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class ParsedAuthSpec:
    auth_type: str = "none"
    header_name: str = "X-API-Key"
    param_name: str = "api_key"
    placement: str = "header"
    secret_ref: str | None = None


@dataclass(frozen=True, slots=True)
class ParsedOpenAPISpec:
    spec_version: str
    source_name: str
    version: str
    description: str | None
    base_url: str
    auth: ParsedAuthSpec
    endpoints: list[ParsedEndpointSpec] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _sanitize_operation_key(raw_key: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", raw_key.strip()).strip("_").lower()
    if not cleaned:
        cleaned = "api_operation"
    if cleaned[0].isdigit():
        cleaned = f"op_{cleaned}"
    return cleaned[:100]


def _resolve_ref(doc: dict[str, Any], obj: Any, seen: set[str] | None = None) -> Any:
    """Resolve local JSON Pointer ($ref) objects safely with cycle protection."""
    if not isinstance(obj, dict):
        return obj
    ref = obj.get("$ref")
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return obj

    visited = set(seen or ())
    if ref in visited:
        return {}
    visited.add(ref)

    parts = ref[2:].split("/")
    current: Any = doc
    for part in parts:
        unescaped = part.replace("~1", "/").replace("~0", "~")
        if isinstance(current, dict) and unescaped in current:
            current = current[unescaped]
        else:
            return {}

    resolved = _resolve_ref(doc, current, visited)
    if isinstance(resolved, dict):
        merged = {**resolved, **{k: v for k, v in obj.items() if k != "$ref"}}
        return merged
    return resolved


def _resolve_schema_shallow(doc: dict[str, Any], schema: Any, depth: int = 0) -> Any:
    """Resolve $ref inside schema properties up to a bounded depth."""
    if depth > 5:
        return schema
    resolved = _resolve_ref(doc, schema)
    if not isinstance(resolved, dict):
        return resolved

    out = dict(resolved)
    if isinstance(out.get("properties"), dict):
        out["properties"] = {
            k: _resolve_schema_shallow(doc, v, depth + 1)
            for k, v in out["properties"].items()
        }
    if "items" in out:
        out["items"] = _resolve_schema_shallow(doc, out["items"], depth + 1)
    return out


def _normalize_data_type(schema: dict[str, Any] | None) -> str:
    if not isinstance(schema, dict):
        return "string"
    raw_type = schema.get("type")
    if isinstance(raw_type, list):
        non_null = [t for t in raw_type if t != "null"]
        raw_type = non_null[0] if non_null else "string"
    if isinstance(raw_type, str) and raw_type in SUPPORTED_DATA_TYPES:
        return raw_type
    return "string"


def _extract_base_url(doc: dict[str, Any], warnings: list[str]) -> str:
    # OpenAPI 3.x
    servers = doc.get("servers")
    if isinstance(servers, list) and servers:
        first = servers[0]
        if isinstance(first, dict) and isinstance(first.get("url"), str):
            url = first["url"].strip()
            variables = first.get("variables")
            if isinstance(variables, dict):
                for var_name, var_meta in variables.items():
                    if isinstance(var_meta, dict) and "default" in var_meta:
                        url = url.replace(f"{{{var_name}}}", str(var_meta["default"]))
            return url.rstrip("/")

    # Swagger 2.0
    host = doc.get("host")
    if isinstance(host, str) and host.strip():
        schemes = doc.get("schemes")
        scheme = schemes[0] if isinstance(schemes, list) and schemes else "https"
        base_path = doc.get("basePath", "")
        if isinstance(base_path, str):
            base_path = base_path.rstrip("/")
        else:
            base_path = ""
        return f"{scheme}://{host.strip()}{base_path}"

    warnings.append("No server/host base URL found in specification; provide base_url before importing.")
    return ""


def _extract_auth(doc: dict[str, Any]) -> ParsedAuthSpec:
    components = doc.get("components")
    schemes: dict[str, Any] = {}
    if isinstance(components, dict) and isinstance(components.get("securitySchemes"), dict):
        schemes = components["securitySchemes"]
    elif isinstance(doc.get("securityDefinitions"), dict):
        schemes = doc["securityDefinitions"]

    for scheme_name, raw_scheme in schemes.items():
        scheme = _resolve_ref(doc, raw_scheme)
        if not isinstance(scheme, dict):
            continue
        stype = str(scheme.get("type", "")).lower()
        if stype == "http" and str(scheme.get("scheme", "")).lower() == "bearer":
            return ParsedAuthSpec(
                auth_type="bearer",
                secret_ref=f"{_sanitize_operation_key(scheme_name).upper()}_TOKEN",
            )
        if stype == "apikey":
            loc = str(scheme.get("in", "header")).lower()
            placement = "query" if loc == "query" else "header"
            key_name = str(scheme.get("name") or ("api_key" if placement == "query" else "X-API-Key"))
            return ParsedAuthSpec(
                auth_type="api_key",
                header_name=key_name if placement == "header" else "X-API-Key",
                param_name=key_name if placement == "query" else "api_key",
                placement=placement,
                secret_ref=f"{_sanitize_operation_key(scheme_name).upper()}_KEY",
            )
    return ParsedAuthSpec(auth_type="none")


class OpenAPIImportService:
    """Modular parser and importer converting OpenAPI/Swagger files into internal API registry models."""

    @staticmethod
    def parse_spec_bytes(raw_bytes: bytes, filename: str | None = None) -> ParsedOpenAPISpec:
        """Parse an OpenAPI 3.x or Swagger 2.0 JSON/YAML payload into normalized registry definitions."""
        if not raw_bytes or not raw_bytes.strip():
            raise OpenAPIImportError("Uploaded specification file is empty.")

        try:
            text_content = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise OpenAPIImportError("Specification file must be UTF-8 encoded.") from exc

        doc: Any = None
        ext = Path(filename).suffix.lower() if filename else ""
        if ext == ".json":
            try:
                doc = json.loads(text_content)
            except json.JSONDecodeError as exc:
                raise OpenAPIImportError(f"Invalid JSON specification: {exc}") from exc
        else:
            try:
                doc = json.loads(text_content)
            except json.JSONDecodeError:
                try:
                    doc = yaml.safe_load(text_content)
                except yaml.YAMLError as exc:
                    raise OpenAPIImportError(f"Invalid YAML/JSON specification: {exc}") from exc

        if not isinstance(doc, dict):
            raise OpenAPIImportError("Specification root must be a JSON/YAML object.")

        if "openapi" in doc:
            spec_version = f"openapi:{doc['openapi']}"
        elif "swagger" in doc:
            spec_version = f"swagger:{doc['swagger']}"
        else:
            raise OpenAPIImportError(
                "Unsupported specification format: missing 'openapi' or 'swagger' version field."
            )

        paths = doc.get("paths")
        if not isinstance(paths, dict) or not paths:
            raise OpenAPIImportError("Specification contains no 'paths' definitions.")

        info = doc.get("info") if isinstance(doc.get("info"), dict) else {}
        source_name = str(info.get("title") or (Path(filename).stem if filename else "Imported API")).strip()[:150]
        version = str(info.get("version") or "v1").strip()[:50]
        description = str(info.get("description")).strip() if info.get("description") else None

        warnings: list[str] = []
        base_url = _extract_base_url(doc, warnings)
        auth = _extract_auth(doc)

        endpoints: list[ParsedEndpointSpec] = []
        used_op_keys: set[str] = set()

        for raw_path, raw_path_item in paths.items():
            path_item = _resolve_ref(doc, raw_path_item)
            if not isinstance(path_item, dict):
                continue

            path_str = str(raw_path).strip()
            if not path_str.startswith("/"):
                path_str = f"/{path_str}"

            path_level_params = path_item.get("parameters")
            if not isinstance(path_level_params, list):
                path_level_params = []

            for method_lower in SUPPORTED_HTTP_METHODS:
                raw_op = path_item.get(method_lower)
                if not isinstance(raw_op, dict):
                    continue

                op_id = raw_op.get("operationId")
                base_op_key = _sanitize_operation_key(
                    str(op_id) if op_id else f"{method_lower}_{path_str}"
                )
                op_key = base_op_key
                suffix = 2
                while op_key in used_op_keys:
                    op_key = f"{base_op_key[:95]}_{suffix}"
                    suffix += 1
                used_op_keys.add(op_key)

                summary = str(raw_op.get("summary") or op_key).strip()[:150]
                op_desc = str(
                    raw_op.get("description")
                    or raw_op.get("summary")
                    or f"{method_lower.upper()} {path_str}"
                ).strip()

                # Merge path-level and operation-level parameters (operation overrides path)
                op_params = raw_op.get("parameters")
                if not isinstance(op_params, list):
                    op_params = []

                merged_params: dict[tuple[str, str], ParsedParameterSpec] = {}
                swagger_body_schema: dict[str, Any] | None = None

                for raw_p in [*path_level_params, *op_params]:
                    p_obj = _resolve_ref(doc, raw_p)
                    if not isinstance(p_obj, dict):
                        continue
                    p_name = str(p_obj.get("name") or "").strip()[:150]
                    p_loc = str(p_obj.get("in") or "query").strip().lower()
                    if not p_name:
                        continue

                    if p_loc == "body":
                        raw_schema = p_obj.get("schema")
                        resolved_body = _resolve_schema_shallow(doc, raw_schema)
                        if isinstance(resolved_body, dict):
                            swagger_body_schema = resolved_body
                        continue

                    if p_loc not in SUPPORTED_PARAM_LOCATIONS:
                        warnings.append(
                            f"Skipped parameter '{p_name}' in '{op_key}': unsupported location '{p_loc}'."
                        )
                        continue

                    raw_p_schema = p_obj.get("schema") if "schema" in p_obj else p_obj
                    p_schema = _resolve_schema_shallow(doc, raw_p_schema)
                    data_type = _normalize_data_type(p_schema if isinstance(p_schema, dict) else None)
                    is_req = True if p_loc == "path" else bool(p_obj.get("required", False))
                    default_val = p_schema.get("default") if isinstance(p_schema, dict) else None
                    enum_vals = p_schema.get("enum") if isinstance(p_schema, dict) else None
                    validation_rules = {"enum": enum_vals} if isinstance(enum_vals, list) and enum_vals else None

                    merged_params[(p_loc, p_name)] = ParsedParameterSpec(
                        name=p_name,
                        location=p_loc,
                        data_type=data_type,
                        is_required=is_req,
                        default_value=default_val,
                        description=str(p_obj.get("description")).strip() if p_obj.get("description") else None,
                        validation_rules=validation_rules,
                    )

                # Extract OpenAPI 3 requestBody JSON schema
                request_body_schema = swagger_body_schema
                if request_body_schema is None and isinstance(raw_op.get("requestBody"), dict):
                    req_body = _resolve_ref(doc, raw_op["requestBody"])
                    content = req_body.get("content") if isinstance(req_body, dict) else None
                    if isinstance(content, dict):
                        json_media = (
                            content.get("application/json")
                            or next(iter(content.values()), None)
                        )
                        if isinstance(json_media, dict) and "schema" in json_media:
                            resolved_rb = _resolve_schema_shallow(doc, json_media["schema"])
                            if isinstance(resolved_rb, dict):
                                request_body_schema = resolved_rb

                # Extract 200/201 response schema if present
                response_schema: dict[str, Any] | None = None
                responses = raw_op.get("responses")
                if isinstance(responses, dict):
                    ok_resp = responses.get("200") or responses.get("201") or responses.get(200)
                    ok_resp = _resolve_ref(doc, ok_resp)
                    if isinstance(ok_resp, dict):
                        if isinstance(ok_resp.get("content"), dict):
                            json_resp = ok_resp["content"].get("application/json")
                            if isinstance(json_resp, dict) and "schema" in json_resp:
                                resolved_rs = _resolve_schema_shallow(doc, json_resp["schema"])
                                if isinstance(resolved_rs, dict):
                                    response_schema = resolved_rs
                        elif "schema" in ok_resp:
                            resolved_rs = _resolve_schema_shallow(doc, ok_resp["schema"])
                            if isinstance(resolved_rs, dict):
                                response_schema = resolved_rs

                endpoints.append(
                    ParsedEndpointSpec(
                        operation_key=op_key,
                        name=summary,
                        http_method=method_lower.upper(),
                        path=path_str,
                        description=op_desc,
                        parameters=list(merged_params.values()),
                        request_body_schema=request_body_schema,
                        response_schema=response_schema,
                    )
                )

        if not endpoints:
            raise OpenAPIImportError("No supported HTTP operations (GET/POST/PUT/PATCH/DELETE) found.")

        return ParsedOpenAPISpec(
            spec_version=spec_version,
            source_name=source_name,
            version=version,
            description=description,
            base_url=base_url,
            auth=auth,
            endpoints=endpoints,
            warnings=warnings,
        )

    @staticmethod
    def import_to_workspace(
        session: Session,
        workspace_id: uuid.UUID,
        parsed: ParsedOpenAPISpec,
        *,
        selected_operation_keys: set[str] | None = None,
        source_name_override: str | None = None,
        base_url_override: str | None = None,
        auth_override: ParsedAuthSpec | None = None,
        secret_value: str | None = None,
    ) -> tuple[APISource, int]:
        """Persist a parsed OpenAPI specification into APISource, APIAuthConfig, APIEndpoint, APIEndpointVersion, and APIParameter."""
        workspace = session.scalars(
            select(Workspace).where(Workspace.id == workspace_id)
        ).first()
        if not workspace:
            raise ResourceNotFoundError(f"Workspace '{workspace_id}' not found.")

        final_name = (source_name_override or parsed.source_name).strip()[:150]
        final_base_url = (base_url_override or parsed.base_url).strip().rstrip("/")
        if not final_name:
            raise OpenAPIImportError("API Source name is required.")
        if not final_base_url:
            raise OpenAPIImportError("Base URL is required to register the API Source.")

        existing_source = session.scalars(
            select(APISource).where(
                APISource.workspace_id == workspace_id,
                APISource.name == final_name,
            )
        ).first()
        if existing_source:
            raise OpenAPIImportError(
                f"An API Source named '{final_name}' already exists in this workspace. Choose a different source name."
            )

        endpoints_to_create = [
            ep
            for ep in parsed.endpoints
            if selected_operation_keys is None or ep.operation_key in selected_operation_keys
        ]
        if not endpoints_to_create:
            raise OpenAPIImportError("Select at least one endpoint to import.")

        source_id = uuid.uuid4()
        source = APISource(
            id=source_id,
            workspace_id=workspace_id,
            name=final_name,
            description=parsed.description,
            base_url=final_base_url,
            version=parsed.version,
            status="active",
            created_by=workspace.created_by,
        )
        session.add(source)
        session.flush()

        auth = auth_override or parsed.auth
        secret_ref = auth.secret_ref
        if not secret_ref and auth.auth_type in ("api_key", "bearer"):
            secret_ref = f"{_sanitize_operation_key(final_name).upper()}_KEY"

        if secret_value and secret_ref:
            clean_val = secret_value.strip()
            os.environ[secret_ref] = clean_val
            try:
                env_file = Path(".env")
                lines = env_file.read_text(encoding="utf-8").splitlines() if env_file.exists() else []
                found = False
                new_lines = []
                for line in lines:
                    if line.startswith(f"{secret_ref}="):
                        new_lines.append(f"{secret_ref}={clean_val}")
                        found = True
                    else:
                        new_lines.append(line)
                if not found:
                    new_lines.append(f"{secret_ref}={clean_val}")
                env_file.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
            except Exception:
                pass

        session.add(
            APIAuthConfig(
                id=uuid.uuid4(),
                api_source_id=source_id,
                auth_type=auth.auth_type,
                config={
                    "header_name": auth.header_name,
                    "param_name": auth.param_name,
                    "placement": auth.placement,
                },
                secret_ref=secret_ref if auth.auth_type in ("api_key", "bearer") else None,
                is_active=True,
            )
        )

        for ep in endpoints_to_create:
            ep_id = uuid.uuid4()
            session.add(
                APIEndpoint(
                    id=ep_id,
                    api_source_id=source_id,
                    operation_key=ep.operation_key,
                    name=ep.name,
                    description=ep.description,
                    is_enabled=True,
                )
            )
            session.flush()

            ver_id = uuid.uuid4()
            session.add(
                APIEndpointVersion(
                    id=ver_id,
                    endpoint_id=ep_id,
                    version_number=1,
                    http_method=ep.http_method,
                    path=ep.path,
                    request_body_schema=ep.request_body_schema,
                    response_schema=ep.response_schema,
                    is_active=True,
                )
            )
            session.flush()

            for p in ep.parameters:
                session.add(
                    APIParameter(
                        id=uuid.uuid4(),
                        endpoint_version_id=ver_id,
                        name=p.name,
                        location=p.location,
                        data_type=p.data_type,
                        is_required=p.is_required,
                        default_value=p.default_value,
                        description=p.description,
                        validation_rules=p.validation_rules,
                    )
                )

        session.add(
            AuditEvent(
                id=uuid.uuid4(),
                workspace_id=workspace_id,
                actor_type="user",
                event_category="api_registry",
                severity="INFO",
                action="import_openapi_source",
                details={
                    "source_id": str(source_id),
                    "source_name": final_name,
                    "spec_version": parsed.spec_version,
                    "endpoints_imported": len(endpoints_to_create),
                },
            )
        )
        session.commit()
        return source, len(endpoints_to_create)
