from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
from typing import Any
from urllib.parse import urlparse
import uuid

import httpx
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


# OpenAI-compatible tool names (Groq included) must be at most 64 characters.
_MAX_OPERATION_KEY_LEN = 64


def _sanitize_operation_key(raw_key: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", raw_key.strip()).strip("_").lower()
    if not cleaned:
        cleaned = "api_operation"
    if cleaned[0].isdigit():
        cleaned = f"op_{cleaned}"
    return cleaned[:_MAX_OPERATION_KEY_LEN]


def _sanitize_parameter_name(raw_name: str) -> str:
    """Turn an OpenAPI parameter name into a tool-schema identifier.

    Providers reject property names that are not identifiers (`editor-type`).
    Path placeholders are rewritten to the same name so execution still matches.
    """
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", raw_name.strip()).strip("_")
    if not cleaned:
        cleaned = "param"
    if cleaned[0].isdigit():
        cleaned = f"p_{cleaned}"
    return cleaned[:150]


def _rewrite_path_placeholders(path: str, rename: dict[str, str]) -> str:
    def _replace(match: re.Match[str]) -> str:
        original = match.group(1)
        return "{" + rename.get(original, original) + "}"

    return re.sub(r"\{([^{}]+)\}", _replace, path)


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
    """Resolve $ref, allOf, oneOf, and anyOf inside schema objects up to a bounded depth."""
    if depth > 5:
        return schema
    resolved = _resolve_ref(doc, schema)
    if not isinstance(resolved, dict):
        return resolved

    out = dict(resolved)

    # Merge allOf sub-schemas into a unified object schema
    if isinstance(out.get("allOf"), list):
        merged_props: dict[str, Any] = {}
        merged_required: list[str] = []
        base_fields: dict[str, Any] = {}
        for sub in out["allOf"]:
            sub_res = _resolve_schema_shallow(doc, sub, depth + 1)
            if not isinstance(sub_res, dict):
                continue
            if isinstance(sub_res.get("properties"), dict):
                merged_props.update(sub_res["properties"])
            if isinstance(sub_res.get("required"), list):
                for req_k in sub_res["required"]:
                    if req_k not in merged_required:
                        merged_required.append(req_k)
            for k, v in sub_res.items():
                if k not in ("properties", "required", "allOf"):
                    base_fields.setdefault(k, v)
        out.pop("allOf", None)
        out = {**base_fields, **out}
        if merged_props:
            existing_props = dict(out.get("properties") or {})
            out["properties"] = {**merged_props, **existing_props}
            out.setdefault("type", "object")
        if merged_required:
            existing_req = list(out.get("required") or [])
            out["required"] = list(dict.fromkeys([*merged_required, *existing_req]))

    # Flatten oneOf / anyOf by selecting the first non-null branch
    for union_key in ("oneOf", "anyOf"):
        if isinstance(out.get(union_key), list):
            chosen: dict[str, Any] | None = None
            for branch in out[union_key]:
                b_res = _resolve_schema_shallow(doc, branch, depth + 1)
                if isinstance(b_res, dict) and b_res.get("type") != "null":
                    chosen = b_res
                    break
            out.pop(union_key, None)
            if chosen:
                out = {**chosen, **out}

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


def _infer_json_schema_from_sample(sample: Any) -> dict[str, Any]:
    """Infer a lightweight JSON Schema object from a sample JSON request body."""
    if isinstance(sample, dict):
        props: dict[str, Any] = {}
        for k, v in sample.items():
            if isinstance(v, bool):
                props[str(k)] = {"type": "boolean"}
            elif isinstance(v, int):
                props[str(k)] = {"type": "integer"}
            elif isinstance(v, float):
                props[str(k)] = {"type": "number"}
            elif isinstance(v, list):
                props[str(k)] = {"type": "array"}
            elif isinstance(v, dict):
                props[str(k)] = {"type": "object"}
            else:
                props[str(k)] = {"type": "string"}
        return {"type": "object", "properties": props}
    return {"type": "object"}


def _extract_postman_auth(auth_obj: Any, source_name: str) -> ParsedAuthSpec:
    if not isinstance(auth_obj, dict):
        return ParsedAuthSpec(auth_type="none")
    atype = str(auth_obj.get("type", "")).lower()
    if atype == "bearer":
        return ParsedAuthSpec(
            auth_type="bearer",
            secret_ref=f"{_sanitize_operation_key(source_name).upper()}_TOKEN",
        )
    if atype == "apikey":
        entries = auth_obj.get("apikey")
        kv: dict[str, str] = {}
        if isinstance(entries, list):
            for e in entries:
                if isinstance(e, dict) and e.get("key"):
                    kv[str(e["key"])] = str(e.get("value") or "")
        placement = "query" if kv.get("in", "").lower() == "query" else "header"
        key_name = kv.get("key") or ("api_key" if placement == "query" else "X-API-Key")
        return ParsedAuthSpec(
            auth_type="api_key",
            header_name=key_name if placement == "header" else "X-API-Key",
            param_name=key_name if placement == "query" else "api_key",
            placement=placement,
            secret_ref=f"{_sanitize_operation_key(source_name).upper()}_KEY",
        )
    return ParsedAuthSpec(auth_type="none")


def _parse_postman_collection(doc: dict[str, Any], filename: str | None = None) -> ParsedOpenAPISpec:
    """Convert a Postman Collection v2.0/v2.1 JSON object into ParsedOpenAPISpec."""
    info = doc.get("info") if isinstance(doc.get("info"), dict) else {}
    source_name = str(info.get("name") or (Path(filename).stem if filename else "Postman Collection")).strip()[:150]
    description = str(info.get("description")).strip() if info.get("description") else None

    variables: dict[str, str] = {}
    if isinstance(doc.get("variable"), list):
        for var in doc["variable"]:
            if isinstance(var, dict) and var.get("key"):
                variables[str(var["key"])] = str(var.get("value") or "")

    _BASE_URL_VAR_NAMES = {"baseurl", "base_url", "host", "url", "api_url", "apiurl", "server"}

    def _substitute_base_vars(text: str) -> str:
        """Substitute base-URL collection variables while keeping path variables dynamic."""
        out = text
        for vk, vv in variables.items():
            if vv and (vk.lower() in _BASE_URL_VAR_NAMES or vv.startswith(("http://", "https://"))):
                out = out.replace(f"{{{{{vk}}}}}", vv)
        return out

    def _resolve_query_default(raw_val: Any) -> Any:
        if not isinstance(raw_val, str):
            return raw_val
        m = re.fullmatch(r"\{\{([a-zA-Z0-9_.-]+)\}\}", raw_val.strip())
        if m:
            var_val = variables.get(m.group(1))
            return var_val if var_val else None
        return raw_val

    warnings: list[str] = []
    auth = _extract_postman_auth(doc.get("auth"), source_name)
    endpoints: list[ParsedEndpointSpec] = []
    used_op_keys: set[str] = set()
    detected_base_url = ""

    def _walk_items(items: list[Any], folder_prefix: str = "") -> None:
        nonlocal detected_base_url, auth
        for entry in items:
            if not isinstance(entry, dict):
                continue
            if isinstance(entry.get("item"), list):
                sub_name = str(entry.get("name") or "").strip()
                next_prefix = f"{folder_prefix}_{sub_name}" if folder_prefix else sub_name
                _walk_items(entry["item"], next_prefix)
                continue

            req = entry.get("request")
            if not isinstance(req, dict):
                continue

            method = str(req.get("method") or "GET").strip().upper()
            if method.lower() not in SUPPORTED_HTTP_METHODS:
                continue

            if auth.auth_type == "none" and isinstance(req.get("auth"), dict):
                auth = _extract_postman_auth(req.get("auth"), source_name)

            raw_url_obj = req.get("url")
            raw_url = ""
            query_items: list[Any] = []
            path_vars: list[Any] = []
            if isinstance(raw_url_obj, str):
                raw_url = _substitute_base_vars(raw_url_obj.strip())
            elif isinstance(raw_url_obj, dict):
                raw_url = _substitute_base_vars(str(raw_url_obj.get("raw") or "").strip())
                if not raw_url:
                    proto = str(raw_url_obj.get("protocol") or "https")
                    host = raw_url_obj.get("host")
                    host_str = ".".join(host) if isinstance(host, list) else str(host or "")
                    path_list = raw_url_obj.get("path")
                    path_part = "/".join(path_list) if isinstance(path_list, list) else str(path_list or "")
                    raw_url = _substitute_base_vars(f"{proto}://{host_str}/{path_part}")
                if isinstance(raw_url_obj.get("query"), list):
                    query_items = raw_url_obj["query"]
                if isinstance(raw_url_obj.get("variable"), list):
                    path_vars = raw_url_obj["variable"]

            parsed_url = urlparse(raw_url)
            if parsed_url.scheme and parsed_url.netloc and not detected_base_url:
                detected_base_url = f"{parsed_url.scheme}://{parsed_url.netloc}".rstrip("/")

            path_str = parsed_url.path or "/"
            # Convert Postman {{var}} and :param segments into OpenAPI {param} syntax
            path_str = re.sub(r"\{\{([a-zA-Z0-9_]+)\}\}", r"{\1}", path_str)
            path_str = re.sub(r":([a-zA-Z0-9_]+)", r"{\1}", path_str)
            if not path_str.startswith("/"):
                path_str = f"/{path_str}"

            item_name = str(entry.get("name") or f"{method}_{path_str}").strip()[:150]
            base_op_key = _sanitize_operation_key(item_name)
            op_key = base_op_key
            suffix = 2
            while op_key in used_op_keys:
                op_key = f"{base_op_key[:95]}_{suffix}"
                suffix += 1
            used_op_keys.add(op_key)

            params: list[ParsedParameterSpec] = []
            seen_params: set[tuple[str, str]] = set()

            # Path variables from :param or {param}
            for pv in path_vars:
                if isinstance(pv, dict) and pv.get("key"):
                    pname = str(pv["key"]).strip()[:150]
                    if ("path", pname) not in seen_params:
                        seen_params.add(("path", pname))
                        params.append(
                            ParsedParameterSpec(
                                name=pname,
                                location="path",
                                data_type="string",
                                is_required=True,
                                default_value=pv.get("value"),
                                description=str(pv.get("description")).strip() if pv.get("description") else None,
                            )
                        )
            for match in re.findall(r"\{([a-zA-Z0-9_]+)\}", path_str):
                if ("path", match) not in seen_params:
                    seen_params.add(("path", match))
                    default_from_var = variables.get(match) or None
                    params.append(
                        ParsedParameterSpec(
                            name=match,
                            location="path",
                            data_type="string",
                            is_required=True,
                            default_value=default_from_var,
                        )
                    )

            # Query params
            for qp in query_items:
                if not isinstance(qp, dict) or qp.get("disabled") or not qp.get("key"):
                    continue
                qname = str(qp["key"]).strip()[:150]
                if ("query", qname) not in seen_params:
                    seen_params.add(("query", qname))
                    params.append(
                        ParsedParameterSpec(
                            name=qname,
                            location="query",
                            data_type="string",
                            is_required=False,
                            default_value=_resolve_query_default(qp.get("value")),
                            description=str(qp.get("description")).strip() if qp.get("description") else None,
                        )
                    )

            # Headers (skip standard auth/content-type headers)
            if isinstance(req.get("header"), list):
                for hdr in req["header"]:
                    if not isinstance(hdr, dict) or hdr.get("disabled") or not hdr.get("key"):
                        continue
                    hname = str(hdr["key"]).strip()[:150]
                    if hname.lower() in ("authorization", "content-type", "accept"):
                        continue
                    if ("header", hname) not in seen_params:
                        seen_params.add(("header", hname))
                        params.append(
                            ParsedParameterSpec(
                                name=hname,
                                location="header",
                                data_type="string",
                                is_required=False,
                                default_value=hdr.get("value"),
                            )
                        )

            # Request body (raw JSON)
            request_body_schema: dict[str, Any] | None = None
            body = req.get("body")
            if isinstance(body, dict) and body.get("mode") == "raw" and isinstance(body.get("raw"), str):
                try:
                    sample_json = json.loads(body["raw"])
                    request_body_schema = _infer_json_schema_from_sample(sample_json)
                except Exception:
                    request_body_schema = {"type": "object"}

            op_desc = str(req.get("description") or f"{method} {path_str}").strip()
            endpoints.append(
                ParsedEndpointSpec(
                    operation_key=op_key,
                    name=item_name,
                    http_method=method,
                    path=path_str,
                    description=op_desc,
                    parameters=params,
                    request_body_schema=request_body_schema,
                )
            )

    _walk_items(doc.get("item") or [])
    if not endpoints:
        raise OpenAPIImportError("No supported HTTP requests found in Postman Collection.")
    if not detected_base_url:
        warnings.append("No base URL could be inferred from Postman requests; provide base_url before importing.")

    return ParsedOpenAPISpec(
        spec_version="postman:v2.1",
        source_name=source_name,
        version="v1",
        description=description,
        base_url=detected_base_url,
        auth=auth,
        endpoints=endpoints,
        warnings=warnings,
    )


class OpenAPIImportService:
    """Modular parser and importer converting OpenAPI, Swagger, and Postman files/URLs into registry models."""

    @staticmethod
    def fetch_spec_from_url(
        url: str,
        *,
        timeout_seconds: float = 15.0,
        max_bytes: int = 5_000_000,
    ) -> ParsedOpenAPISpec:
        """Download an OpenAPI/Swagger/Postman specification from an HTTP(S) URL and parse it."""
        clean_url = url.strip()
        parsed_u = urlparse(clean_url)
        if parsed_u.scheme not in ("http", "https") or not parsed_u.netloc:
            raise OpenAPIImportError("Specification URL must start with http:// or https://.")

        try:
            resp = httpx.get(clean_url, timeout=timeout_seconds, follow_redirects=True)
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise OpenAPIImportError(f"Failed to fetch specification from URL: {exc}") from exc

        raw_bytes = resp.content
        if len(raw_bytes) > max_bytes:
            raise OpenAPIImportError(f"Specification exceeds maximum allowed size ({max_bytes} bytes).")

        filename = Path(parsed_u.path).name or "remote_spec.json"
        parsed = OpenAPIImportService.parse_spec_bytes(raw_bytes, filename=filename)

        # Resolve relative servers[0].url (e.g. "/api/v3" in Swagger Petstore) against the spec origin
        origin = f"{parsed_u.scheme}://{parsed_u.netloc}".rstrip("/")
        if not parsed.base_url:
            parsed.base_url = origin
        elif not parsed.base_url.startswith(("http://", "https://")):
            rel_path = parsed.base_url if parsed.base_url.startswith("/") else f"/{parsed.base_url}"
            parsed.base_url = f"{origin}{rel_path}".rstrip("/")

        return parsed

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

        # Auto-detect Postman Collection v2.0 / v2.1 JSON
        if isinstance(doc.get("item"), list) and "openapi" not in doc and "swagger" not in doc:
            return _parse_postman_collection(doc, filename=filename)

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
                    suffix_txt = f"_{suffix}"
                    op_key = f"{base_op_key[: _MAX_OPERATION_KEY_LEN - len(suffix_txt)]}{suffix_txt}"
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
                path_rename: dict[str, str] = {}
                used_param_names: set[str] = set()

                for raw_p in [*path_level_params, *op_params]:
                    p_obj = _resolve_ref(doc, raw_p)
                    if not isinstance(p_obj, dict):
                        continue
                    raw_name = str(p_obj.get("name") or "").strip()
                    p_loc = str(p_obj.get("in") or "query").strip().lower()
                    if not raw_name:
                        continue
                    p_name = _sanitize_parameter_name(raw_name)
                    if p_name == "body":
                        p_name = "body_param"
                    if p_name in used_param_names:
                        suffix = 2
                        candidate = p_name
                        while candidate in used_param_names:
                            suffix_txt = f"_{suffix}"
                            candidate = f"{p_name[:150 - len(suffix_txt)]}{suffix_txt}"
                            suffix += 1
                        p_name = candidate
                    used_param_names.add(p_name)
                    if p_loc == "path":
                        path_rename[raw_name] = p_name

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
                        path=_rewrite_path_placeholders(path_str, path_rename),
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
