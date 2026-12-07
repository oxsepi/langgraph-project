from __future__ import annotations

from collections.abc import Generator, Sequence
import json
import os
from pathlib import Path
from typing import Annotated, Any
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from langgraph_project.api.routes.agent import get_db_session, get_execution_service, get_safety_rules
from langgraph_project.api.schemas import (
    APISourceItemResponse,
    AgentRunItemResponse,
    AuditEventItemResponse,
    CreateAPISourceRequest,
    CreateEndpointRequest,
    DiscoveredPathItem,
    EndpointDiscoverPathsRequest,
    EndpointDiscoverPathsResponse,
    EndpointParameterItemResponse,
    EndpointRuleCreateRequest,
    EndpointRuleItemResponse,
    EndpointRuleTestRequest,
    EndpointRuleTestResponse,
    MonitorStatusResponse,
    MonitorUpdateRequest,
    OpenAPIPreviewAuth,
    OpenAPIPreviewEndpoint,
    OpenAPIPreviewParameter,
    OpenAPIPreviewResponse,
    OpenAPIURLImportRequest,
    OpenAPIURLPreviewRequest,
    UpdateEndpointRequest,
    EndpointItemResponse,
    RuleInput,
    RuleItemResponse,
    WorkspaceItemResponse,
    UpdateWorkspaceRequest,
)
from langgraph_project.application.api_execution_service import APIExecutionService
from langgraph_project.application.endpoint_rule_service import (
    EndpointRuleError,
    EndpointRuleService,
)
from langgraph_project.application.exceptions import ResourceNotFoundError
from langgraph_project.application.monitor_service import monitor_service
from langgraph_project.application.openapi_import_service import (
    OpenAPIImportError,
    OpenAPIImportService,
    ParsedAuthSpec,
)
from langgraph_project.database.models.agent_run import AgentRun
from langgraph_project.database.models.api_endpoint import (
    APIEndpoint,
    APIEndpointVersion,
    APIParameter,
)
from langgraph_project.database.models.api_source import APIAuthConfig, APISource
from langgraph_project.database.models.audit_event import AuditEvent
from langgraph_project.database.models.metric_definition import MetricDefinition
from langgraph_project.database.models.workspace import Workspace
from langgraph_project.database.repositories.endpoint_repository import EndpointRepository
from langgraph_project.processing.rule_engine import RuleDefinition

router = APIRouter(tags=["Workspaces & Rules"])


@router.get("/workspaces", response_model=list[WorkspaceItemResponse])
def list_workspaces(
    session: Session = Depends(get_db_session),
) -> list[WorkspaceItemResponse]:
    """Retrieve all active workspaces available for agent queries."""
    statement = (
        select(Workspace)
        .where(Workspace.status == "active")
        .order_by(Workspace.name)
    )
    workspaces = session.scalars(statement).all()
    return [
        WorkspaceItemResponse(
            id=w.id,
            name=w.name,
            slug=w.slug,
            description=w.description,
            system_prompt=w.system_prompt,
            status=w.status,
        )
        for w in workspaces
    ]


@router.patch("/workspaces/{workspace_id}", response_model=WorkspaceItemResponse)
def update_workspace(
    workspace_id: uuid.UUID,
    payload: UpdateWorkspaceRequest,
    session: Session = Depends(get_db_session),
) -> WorkspaceItemResponse:
    """Update workspace properties including name, description, and custom agent system prompt."""
    workspace = session.scalars(
        select(Workspace).where(Workspace.id == workspace_id)
    ).first()
    if not workspace:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Workspace '{workspace_id}' not found.",
        )

    if payload.name is not None:
        workspace.name = payload.name.strip()
    if payload.description is not None:
        workspace.description = payload.description.strip()
    if payload.system_prompt is not None:
        clean_prompt = payload.system_prompt.strip()
        workspace.system_prompt = clean_prompt if clean_prompt else None

    audit = AuditEvent(
        id=uuid.uuid4(),
        workspace_id=workspace.id,
        actor_type="user",
        event_category="workspace_management",
        severity="INFO",
        action="update_workspace",
        details={
            "workspace_id": str(workspace.id),
            "name": workspace.name,
            "has_system_prompt": bool(workspace.system_prompt),
        },
    )
    session.add(audit)
    session.commit()

    return WorkspaceItemResponse(
        id=workspace.id,
        name=workspace.name,
        slug=workspace.slug,
        description=workspace.description,
        system_prompt=workspace.system_prompt,
        status=workspace.status,
    )


@router.get(
    "/workspaces/{workspace_id}/sources",
    response_model=list[APISourceItemResponse],
)
def list_workspace_sources(
    workspace_id: uuid.UUID,
    session: Session = Depends(get_db_session),
) -> list[APISourceItemResponse]:
    """List all API Sources configured within the specified workspace with auth metadata."""
    sources = session.scalars(
        select(APISource)
        .where(APISource.workspace_id == workspace_id)
        .order_by(APISource.created_at.desc())
    ).all()

    results: list[APISourceItemResponse] = []
    for s in sources:
        auth = session.scalars(
            select(APIAuthConfig).where(
                APIAuthConfig.api_source_id == s.id,
                APIAuthConfig.is_active.is_(True),
            )
        ).first()

        ep_count = session.scalars(
            select(func.count(APIEndpoint.id)).where(APIEndpoint.api_source_id == s.id)
        ).one()

        auth_type = auth.auth_type if auth else "none"
        auth_header = auth.config.get("header_name") if auth and auth.config else None
        auth_param = auth.config.get("param_name") if auth and auth.config else None
        auth_placement = auth.config.get("placement", "header") if auth and auth.config else None

        results.append(
            APISourceItemResponse(
                id=s.id,
                workspace_id=s.workspace_id,
                name=s.name,
                base_url=s.base_url,
                version=s.version,
                status=s.status,
                description=s.description,
                auth_type=auth_type,
                auth_header=auth_header,
                auth_param=auth_param,
                auth_placement=auth_placement,
                endpoints_count=ep_count,
                created_at=s.created_at.isoformat() if s.created_at else "",
            )
        )
    return results


@router.post(
    "/workspaces/{workspace_id}/sources",
    response_model=APISourceItemResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_workspace_source(
    workspace_id: uuid.UUID,
    payload: CreateAPISourceRequest,
    session: Session = Depends(get_db_session),
) -> APISourceItemResponse:
    """Register a new API Source with credentials/auth, optional endpoints, and safety rules."""
    workspace = session.scalars(
        select(Workspace).where(Workspace.id == workspace_id)
    ).first()
    if not workspace:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Workspace '{workspace_id}' not found.",
        )

    # 1. Create API Source
    source_id = uuid.uuid4()
    source = APISource(
        id=source_id,
        workspace_id=workspace_id,
        name=payload.name.strip(),
        description=payload.description.strip() if payload.description else None,
        base_url=payload.base_url.strip(),
        version=payload.version.strip() if payload.version else "v1",
        status="active",
        created_by=workspace.created_by,
    )
    session.add(source)
    session.flush()

    # 2. Configure Auth
    auth_type = payload.auth.auth_type
    secret_ref = payload.auth.secret_ref
    if not secret_ref and auth_type in ("api_key", "bearer", "basic", "oauth2"):
        clean_name = "".join(c if c.isalnum() else "_" for c in payload.name).upper()
        secret_ref = f"{clean_name}_KEY"

    # If secret_value was passed, write into environment and .env
    if payload.auth.secret_value and secret_ref:
        clean_val = payload.auth.secret_value.strip()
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

    auth_extra_config: dict[str, Any] = {
        "header_name": payload.auth.header_name,
        "param_name": payload.auth.param_name,
        "placement": payload.auth.placement,
    }
    if payload.auth.username:
        auth_extra_config["username"] = payload.auth.username.strip()
    if payload.auth.token_url:
        auth_extra_config["token_url"] = payload.auth.token_url.strip()
    if payload.auth.client_id:
        auth_extra_config["client_id"] = payload.auth.client_id.strip()
    if payload.auth.scope:
        auth_extra_config["scope"] = payload.auth.scope.strip()

    auth_config_record = APIAuthConfig(
        id=uuid.uuid4(),
        api_source_id=source_id,
        auth_type=auth_type,
        config=auth_extra_config,
        secret_ref=secret_ref if auth_type in ("api_key", "bearer", "basic", "oauth2") else None,
        is_active=True,
    )
    session.add(auth_config_record)

    # 3. Create initial endpoints if provided
    endpoints_created = 0
    for ep in payload.initial_endpoints:
        ep_id = uuid.uuid4()
        endpoint = APIEndpoint(
            id=ep_id,
            api_source_id=source_id,
            operation_key=ep.operation_key.strip(),
            name=ep.name.strip(),
            description=ep.description.strip() if ep.description else f"Endpoint {ep.name}",
            is_enabled=True,
        )
        session.add(endpoint)
        session.flush()

        method = ep.http_method.upper() if ep.http_method else "GET"
        if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
            method = "GET"
        endpoint_path = ep.path.strip()
        if not endpoint_path.startswith("/"):
            endpoint_path = f"/{endpoint_path}"

        ep_version_id = uuid.uuid4()
        ep_ver = APIEndpointVersion(
            id=ep_version_id,
            endpoint_id=ep_id,
            version_number=1,
            http_method=method,
            path=endpoint_path,
            is_active=True,
        )
        session.add(ep_ver)
        session.flush()

        for param in ep.parameters:
            param_record = APIParameter(
                id=uuid.uuid4(),
                endpoint_version_id=ep_version_id,
                name=param.name.strip(),
                location=param.location,
                data_type=param.data_type,
                is_required=param.is_required,
                default_value=param.default_value,
                description=param.description,
            )
            session.add(param_record)

        endpoints_created += 1

    # 4. Create initial rules if provided
    for rule in payload.initial_rules:
        existing_metric = session.scalars(
            select(MetricDefinition).where(
                MetricDefinition.workspace_id == workspace_id,
                MetricDefinition.key == rule.metric_key.strip(),
            )
        ).first()

        new_rule_item = {
            "id": f"{rule.metric_key}_rule_{uuid.uuid4().hex[:6]}",
            "operator": rule.operator,
            "threshold": rule.threshold,
            "severity": rule.severity,
            "message": rule.message,
        }

        if existing_metric:
            meta = dict(existing_metric.metadata_json or {})
            existing_rules = list(meta.get("rules", []))
            existing_rules.append(new_rule_item)
            meta["rules"] = existing_rules
            existing_metric.metadata_json = meta
        else:
            metric = MetricDefinition(
                id=uuid.uuid4(),
                workspace_id=workspace_id,
                key=rule.metric_key.strip(),
                name=rule.name.strip(),
                description=rule.message,
                data_type="number",
                unit=rule.unit or "",
                aggregation_method="last",
                metadata_json={"rules": [new_rule_item]},
                is_active=True,
            )
            session.add(metric)

    session.commit()

    return APISourceItemResponse(
        id=source.id,
        workspace_id=source.workspace_id,
        name=source.name,
        base_url=source.base_url,
        version=source.version,
        status=source.status,
        description=source.description,
        auth_type=auth_type,
        auth_header=payload.auth.header_name if auth_type == "api_key" else None,
        auth_param=payload.auth.param_name,
        auth_placement=payload.auth.placement,
        endpoints_count=endpoints_created,
        created_at=source.created_at.isoformat() if source.created_at else "",
    )


@router.post(
    "/workspaces/{workspace_id}/sources/import/preview",
    response_model=OpenAPIPreviewResponse,
)
def preview_openapi_source_import(
    workspace_id: uuid.UUID,
    file: UploadFile = File(...),
    session: Session = Depends(get_db_session),
) -> OpenAPIPreviewResponse:
    """Dry-run preview of an OpenAPI/Swagger JSON or YAML file before registering endpoints."""
    workspace = session.scalars(
        select(Workspace).where(Workspace.id == workspace_id)
    ).first()
    if not workspace:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Workspace '{workspace_id}' not found.",
        )

    raw_bytes = file.file.read()
    try:
        parsed = OpenAPIImportService.parse_spec_bytes(raw_bytes, filename=file.filename)
    except OpenAPIImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return OpenAPIPreviewResponse(
        spec_version=parsed.spec_version,
        source_name=parsed.source_name,
        version=parsed.version,
        description=parsed.description,
        base_url=parsed.base_url,
        auth=OpenAPIPreviewAuth(
            auth_type=parsed.auth.auth_type,
            header_name=parsed.auth.header_name,
            param_name=parsed.auth.param_name,
            placement=parsed.auth.placement,
            secret_ref=parsed.auth.secret_ref,
        ),
        endpoints=[
            OpenAPIPreviewEndpoint(
                operation_key=ep.operation_key,
                name=ep.name,
                http_method=ep.http_method,
                path=ep.path,
                description=ep.description,
                parameters=[
                    OpenAPIPreviewParameter(
                        name=p.name,
                        location=p.location,
                        data_type=p.data_type,
                        is_required=p.is_required,
                        default_value=p.default_value,
                        description=p.description,
                    )
                    for p in ep.parameters
                ],
                has_request_body=ep.request_body_schema is not None,
                has_response_schema=ep.response_schema is not None,
            )
            for ep in parsed.endpoints
        ],
        warnings=parsed.warnings,
    )


@router.post(
    "/workspaces/{workspace_id}/sources/import",
    response_model=APISourceItemResponse,
    status_code=status.HTTP_201_CREATED,
)
def import_openapi_source(
    workspace_id: uuid.UUID,
    file: UploadFile = File(...),
    source_name: Annotated[str | None, Form()] = None,
    base_url: Annotated[str | None, Form()] = None,
    selected_operation_keys: Annotated[str | None, Form()] = None,
    auth_type: Annotated[str | None, Form()] = None,
    header_name: Annotated[str | None, Form()] = None,
    param_name: Annotated[str | None, Form()] = None,
    placement: Annotated[str | None, Form()] = None,
    secret_ref: Annotated[str | None, Form()] = None,
    secret_value: Annotated[str | None, Form()] = None,
    session: Session = Depends(get_db_session),
) -> APISourceItemResponse:
    """Import an OpenAPI/Swagger JSON or YAML file as an APISource with selected endpoints."""
    raw_bytes = file.file.read()
    try:
        parsed = OpenAPIImportService.parse_spec_bytes(raw_bytes, filename=file.filename)
    except OpenAPIImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    selected_keys: set[str] | None = None
    if selected_operation_keys is not None and selected_operation_keys.strip():
        try:
            decoded = json.loads(selected_operation_keys)
            if isinstance(decoded, list):
                selected_keys = {str(k) for k in decoded}
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="selected_operation_keys must be a JSON array of strings.",
            ) from exc

    auth_override: ParsedAuthSpec | None = None
    if auth_type is not None:
        auth_override = ParsedAuthSpec(
            auth_type=auth_type.strip(),
            header_name=(header_name or parsed.auth.header_name).strip(),
            param_name=(param_name or parsed.auth.param_name).strip(),
            placement=(placement or parsed.auth.placement).strip(),
            secret_ref=(secret_ref.strip() if secret_ref else parsed.auth.secret_ref),
        )

    try:
        source, endpoints_created = OpenAPIImportService.import_to_workspace(
            session=session,
            workspace_id=workspace_id,
            parsed=parsed,
            selected_operation_keys=selected_keys,
            source_name_override=source_name,
            base_url_override=base_url,
            auth_override=auth_override,
            secret_value=secret_value,
        )
    except ResourceNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except OpenAPIImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    effective_auth = auth_override or parsed.auth
    return APISourceItemResponse(
        id=source.id,
        workspace_id=source.workspace_id,
        name=source.name,
        base_url=source.base_url,
        version=source.version,
        status=source.status,
        description=source.description,
        auth_type=effective_auth.auth_type,
        auth_header=effective_auth.header_name if effective_auth.auth_type == "api_key" else None,
        auth_param=effective_auth.param_name,
        auth_placement=effective_auth.placement,
        endpoints_count=endpoints_created,
        created_at=source.created_at.isoformat() if source.created_at else "",
    )


@router.post(
    "/workspaces/{workspace_id}/sources/import/preview-url",
    response_model=OpenAPIPreviewResponse,
)
def preview_openapi_url_import(
    workspace_id: uuid.UUID,
    payload: OpenAPIURLPreviewRequest,
    session: Session = Depends(get_db_session),
) -> OpenAPIPreviewResponse:
    """Dry-run preview of a remote OpenAPI/Swagger/Postman specification fetched from a URL."""
    workspace = session.scalars(
        select(Workspace).where(Workspace.id == workspace_id)
    ).first()
    if not workspace:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Workspace '{workspace_id}' not found.",
        )

    try:
        parsed = OpenAPIImportService.fetch_spec_from_url(payload.url)
    except OpenAPIImportError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return OpenAPIPreviewResponse(
        spec_version=parsed.spec_version,
        source_name=parsed.source_name,
        version=parsed.version,
        description=parsed.description,
        base_url=parsed.base_url,
        auth=OpenAPIPreviewAuth(
            auth_type=parsed.auth.auth_type,
            header_name=parsed.auth.header_name,
            param_name=parsed.auth.param_name,
            placement=parsed.auth.placement,
            secret_ref=parsed.auth.secret_ref,
        ),
        endpoints=[
            OpenAPIPreviewEndpoint(
                operation_key=ep.operation_key,
                name=ep.name,
                http_method=ep.http_method,
                path=ep.path,
                description=ep.description,
                parameters=[
                    OpenAPIPreviewParameter(
                        name=p.name,
                        location=p.location,
                        data_type=p.data_type,
                        is_required=p.is_required,
                        default_value=p.default_value,
                        description=p.description,
                    )
                    for p in ep.parameters
                ],
                has_request_body=ep.request_body_schema is not None,
                has_response_schema=ep.response_schema is not None,
            )
            for ep in parsed.endpoints
        ],
        warnings=parsed.warnings,
    )


@router.post(
    "/workspaces/{workspace_id}/sources/import-url",
    response_model=APISourceItemResponse,
    status_code=status.HTTP_201_CREATED,
)
def import_openapi_url_source(
    workspace_id: uuid.UUID,
    payload: OpenAPIURLImportRequest,
    session: Session = Depends(get_db_session),
) -> APISourceItemResponse:
    """Import an OpenAPI/Swagger/Postman specification directly from an HTTP(S) URL."""
    try:
        parsed = OpenAPIImportService.fetch_spec_from_url(payload.url)
    except OpenAPIImportError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    selected_keys = set(payload.selected_operation_keys) if payload.selected_operation_keys is not None else None
    auth_override: ParsedAuthSpec | None = None
    if payload.auth_type is not None:
        auth_override = ParsedAuthSpec(
            auth_type=payload.auth_type.strip(),
            header_name=(payload.header_name or parsed.auth.header_name).strip(),
            param_name=(payload.param_name or parsed.auth.param_name).strip(),
            placement=(payload.placement or parsed.auth.placement).strip(),
            secret_ref=(payload.secret_ref.strip() if payload.secret_ref else parsed.auth.secret_ref),
        )

    try:
        source, endpoints_created = OpenAPIImportService.import_to_workspace(
            session=session,
            workspace_id=workspace_id,
            parsed=parsed,
            selected_operation_keys=selected_keys,
            source_name_override=payload.source_name,
            base_url_override=payload.base_url,
            auth_override=auth_override,
            secret_value=payload.secret_value,
        )
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except OpenAPIImportError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    effective_auth = auth_override or parsed.auth
    return APISourceItemResponse(
        id=source.id,
        workspace_id=source.workspace_id,
        name=source.name,
        base_url=source.base_url,
        version=source.version,
        status=source.status,
        description=source.description,
        auth_type=effective_auth.auth_type,
        auth_header=effective_auth.header_name if effective_auth.auth_type == "api_key" else None,
        auth_param=effective_auth.param_name,
        auth_placement=effective_auth.placement,
        endpoints_count=endpoints_created,
        created_at=source.created_at.isoformat() if source.created_at else "",
    )


@router.get(
    "/workspaces/{workspace_id}/endpoints",
    response_model=list[EndpointItemResponse],
)
def list_workspace_endpoints(
    workspace_id: uuid.UUID,
    session: Session = Depends(get_db_session),
) -> list[EndpointItemResponse]:
    """List all API endpoints (both enabled and disabled) configured for this workspace."""
    repo = EndpointRepository(session)
    endpoints = repo.list_all_by_workspace(workspace_id)
    if not isinstance(endpoints, list):
        endpoints = repo.list_available_by_workspace(workspace_id)

    results: list[EndpointItemResponse] = []
    for ep in endpoints:
        active_version = repo.get_active_version(ep.id)
        http_method = active_version.http_method if active_version else "GET"
        path = active_version.path if active_version else "/"
        results.append(
            EndpointItemResponse(
                id=ep.id,
                api_source_id=ep.api_source_id,
                operation_key=ep.operation_key,
                name=ep.name,
                description=ep.description,
                http_method=http_method,
                path=path,
                is_enabled=ep.is_enabled,
            )
        )
    return results


@router.post(
    "/workspaces/{workspace_id}/endpoints",
    response_model=EndpointItemResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_workspace_endpoint(
    workspace_id: uuid.UUID,
    payload: CreateEndpointRequest,
    session: Session = Depends(get_db_session),
) -> EndpointItemResponse:
    """Register a new API endpoint dynamically within the specified workspace."""
    workspace = session.scalars(
        select(Workspace).where(Workspace.id == workspace_id)
    ).first()
    if not workspace:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Workspace '{workspace_id}' not found.",
        )

    # 1. Use existing API source or create default for workspace
    source = session.scalars(
        select(APISource).where(APISource.workspace_id == workspace_id)
    ).first()
    if not source:
        source = APISource(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            name="workspace-custom-apis",
            description="Dynamically registered APIs for this workspace.",
            base_url="https://api.example.com",
            status="active",
            created_by=workspace.created_by,
        )
        session.add(source)
        session.flush()

    # 2. Create endpoint
    ep_id = uuid.uuid4()
    endpoint = APIEndpoint(
        id=ep_id,
        api_source_id=source.id,
        operation_key=payload.operation_key,
        name=payload.name,
        description=payload.description,
        is_enabled=True,
    )
    session.add(endpoint)
    session.flush()

    # 3. Create active version
    method = payload.http_method.upper()
    if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        method = "GET"

    endpoint_path = payload.path if payload.path.startswith("/") else f"/{payload.path}"

    version_id = uuid.uuid4()
    version = APIEndpointVersion(
        id=version_id,
        endpoint_id=ep_id,
        version_number=1,
        http_method=method,
        path=endpoint_path,
        is_active=True,
    )
    session.add(version)
    session.flush()

    for param in payload.parameters:
        param_record = APIParameter(
            id=uuid.uuid4(),
            endpoint_version_id=version_id,
            name=param.name.strip(),
            location=param.location,
            data_type=param.data_type,
            is_required=param.is_required,
            default_value=param.default_value,
            description=param.description,
        )
        session.add(param_record)

    session.commit()

    return EndpointItemResponse(
        id=ep_id,
        api_source_id=source.id,
        operation_key=endpoint.operation_key,
        name=endpoint.name,
        description=endpoint.description,
        http_method=version.http_method,
        path=version.path,
        is_enabled=endpoint.is_enabled,
    )


@router.post(
    "/sources/{source_id}/endpoints",
    response_model=EndpointItemResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_source_endpoint(
    source_id: uuid.UUID,
    payload: CreateEndpointRequest,
    session: Session = Depends(get_db_session),
) -> EndpointItemResponse:
    """Register a new API endpoint directly under a specific API source."""
    source = session.scalars(select(APISource).where(APISource.id == source_id)).first()
    if not source:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"API Source '{source_id}' not found.",
        )

    ep_id = uuid.uuid4()
    endpoint = APIEndpoint(
        id=ep_id,
        api_source_id=source_id,
        operation_key=payload.operation_key.strip(),
        name=payload.name.strip(),
        description=payload.description.strip() if payload.description else f"Endpoint {payload.name}",
        is_enabled=True,
    )
    session.add(endpoint)
    session.flush()

    method = payload.http_method.upper() if payload.http_method else "GET"
    if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        method = "GET"
    endpoint_path = payload.path.strip()
    if not endpoint_path.startswith("/"):
        endpoint_path = f"/{endpoint_path}"

    version_id = uuid.uuid4()
    version = APIEndpointVersion(
        id=version_id,
        endpoint_id=ep_id,
        version_number=1,
        http_method=method,
        path=endpoint_path,
        is_active=True,
    )
    session.add(version)
    session.flush()

    for param in payload.parameters:
        param_record = APIParameter(
            id=uuid.uuid4(),
            endpoint_version_id=version_id,
            name=param.name.strip(),
            location=param.location,
            data_type=param.data_type,
            is_required=param.is_required,
            default_value=param.default_value,
            description=param.description,
        )
        session.add(param_record)

    session.commit()

    return EndpointItemResponse(
        id=ep_id,
        api_source_id=source_id,
        operation_key=endpoint.operation_key,
        name=endpoint.name,
        description=endpoint.description,
        http_method=version.http_method,
        path=version.path,
        is_enabled=endpoint.is_enabled,
    )


@router.delete(
    "/sources/{source_id}",
    status_code=status.HTTP_200_OK,
)
def delete_api_source(
    source_id: uuid.UUID,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Delete an API source, its endpoints, auth configs, and executions."""
    from langgraph_project.database.models.api_execution import APIExecution
    from langgraph_project.database.models.raw_payload import RawPayload
    from langgraph_project.database.models.measurement import Measurement
    from langgraph_project.database.models.api_field_mapping import APIFieldMapping

    source = session.scalars(select(APISource).where(APISource.id == source_id)).first()
    if not source:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"API Source '{source_id}' not found.",
        )

    workspace_id = source.workspace_id
    source_name = source.name

    # 1. Find all endpoints for this source
    endpoints = session.scalars(select(APIEndpoint).where(APIEndpoint.api_source_id == source_id)).all()
    for ep in endpoints:
        versions = session.scalars(select(APIEndpointVersion).where(APIEndpointVersion.endpoint_id == ep.id)).all()
        for v in versions:
            executions = session.scalars(select(APIExecution).where(APIExecution.endpoint_version_id == v.id)).all()
            for ex in executions:
                session.query(Measurement).filter(Measurement.api_execution_id == ex.id).delete()
                session.query(RawPayload).filter(RawPayload.api_execution_id == ex.id).delete()
                session.delete(ex)
            session.query(APIFieldMapping).filter(APIFieldMapping.endpoint_version_id == v.id).delete()
            session.query(APIParameter).filter(APIParameter.endpoint_version_id == v.id).delete()
            session.delete(v)
        session.delete(ep)

    # 2. Delete Auth config
    session.query(APIAuthConfig).filter(APIAuthConfig.api_source_id == source_id).delete()

    # 3. Delete Source
    session.delete(source)

    # 4. Record Audit Event
    audit = AuditEvent(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        actor_type="user",
        event_category="api_registry",
        severity="WARNING",
        action="delete_source",
        details={"source_id": str(source_id), "source_name": source_name},
    )
    session.add(audit)
    session.commit()

    return {"status": "deleted", "source_id": str(source_id), "name": source_name}


@router.delete(
    "/endpoints/{endpoint_id}",
    status_code=status.HTTP_200_OK,
)
def delete_endpoint(
    endpoint_id: uuid.UUID,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Delete a specific API endpoint and its versions/parameters."""
    from langgraph_project.database.models.api_execution import APIExecution
    from langgraph_project.database.models.raw_payload import RawPayload
    from langgraph_project.database.models.measurement import Measurement
    from langgraph_project.database.models.api_field_mapping import APIFieldMapping

    endpoint = session.scalars(select(APIEndpoint).where(APIEndpoint.id == endpoint_id)).first()
    if not endpoint:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Endpoint '{endpoint_id}' not found.",
        )

    endpoint_name = endpoint.name
    source = session.scalars(select(APISource).where(APISource.id == endpoint.api_source_id)).first()
    workspace_id = source.workspace_id if source else None

    versions = session.scalars(select(APIEndpointVersion).where(APIEndpointVersion.endpoint_id == endpoint.id)).all()
    for v in versions:
        executions = session.scalars(select(APIExecution).where(APIExecution.endpoint_version_id == v.id)).all()
        for ex in executions:
            session.query(Measurement).filter(Measurement.api_execution_id == ex.id).delete()
            session.query(RawPayload).filter(RawPayload.api_execution_id == ex.id).delete()
            session.delete(ex)
        session.query(APIFieldMapping).filter(APIFieldMapping.endpoint_version_id == v.id).delete()
        session.query(APIParameter).filter(APIParameter.endpoint_version_id == v.id).delete()
        session.delete(v)

    session.delete(endpoint)

    audit = AuditEvent(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        actor_type="user",
        event_category="api_registry",
        severity="WARNING",
        action="delete_endpoint",
        details={"endpoint_id": str(endpoint_id), "name": endpoint_name},
    )
    session.add(audit)
    session.commit()
    return {"status": "deleted", "endpoint_id": str(endpoint_id), "name": endpoint_name}


@router.put(
    "/endpoints/{endpoint_id}",
    response_model=EndpointItemResponse,
    status_code=status.HTTP_200_OK,
)
def update_endpoint(
    endpoint_id: uuid.UUID,
    payload: UpdateEndpointRequest,
    session: Session = Depends(get_db_session),
) -> EndpointItemResponse:
    """Update an existing API endpoint, its active version path/method, and parameters."""
    endpoint = session.scalars(select(APIEndpoint).where(APIEndpoint.id == endpoint_id)).first()
    if not endpoint:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Endpoint '{endpoint_id}' not found.",
        )

    if payload.name is not None:
        endpoint.name = payload.name.strip()
    if payload.operation_key is not None:
        endpoint.operation_key = payload.operation_key.strip()
    if payload.description is not None:
        endpoint.description = payload.description.strip()
    if payload.is_enabled is not None:
        endpoint.is_enabled = payload.is_enabled

    repo = EndpointRepository(session)
    active_version = repo.get_active_version(endpoint.id)
    if active_version:
        if payload.http_method is not None:
            m = payload.http_method.upper().strip()
            if m in ("GET", "POST", "PUT", "PATCH", "DELETE"):
                active_version.http_method = m
        if payload.path is not None:
            p = payload.path.strip()
            active_version.path = p if p.startswith("/") else f"/{p}"

        if payload.parameters is not None:
            session.query(APIParameter).filter(APIParameter.endpoint_version_id == active_version.id).delete()
            for param in payload.parameters:
                p_rec = APIParameter(
                    id=uuid.uuid4(),
                    endpoint_version_id=active_version.id,
                    name=param.name.strip(),
                    location=param.location,
                    data_type=param.data_type,
                    is_required=param.is_required,
                    default_value=param.default_value,
                    description=param.description,
                )
                session.add(p_rec)

    # Record Audit Event
    source = session.scalars(select(APISource).where(APISource.id == endpoint.api_source_id)).first()
    workspace_id = source.workspace_id if source else None

    audit = AuditEvent(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        actor_type="user",
        event_category="api_registry",
        severity="INFO",
        action="update_endpoint",
        details={"endpoint_id": str(endpoint_id), "name": endpoint.name, "operation_key": endpoint.operation_key},
    )
    session.add(audit)
    session.commit()

    return EndpointItemResponse(
        id=endpoint.id,
        api_source_id=endpoint.api_source_id,
        operation_key=endpoint.operation_key,
        name=endpoint.name,
        description=endpoint.description,
        http_method=active_version.http_method if active_version else "GET",
        path=active_version.path if active_version else "/",
        is_enabled=endpoint.is_enabled,
    )



@router.get("/rules", response_model=list[RuleItemResponse])
def list_safety_rules(
    safety_rules: dict[str, Sequence[RuleDefinition]] = Depends(get_safety_rules),
    session: Session | None = Depends(get_db_session),
) -> list[RuleItemResponse]:
    """List declarative safety rules currently enforced on incoming tool telemetry."""
    from langgraph_project.database.models.api_field_mapping import APIFieldMapping

    mapping_meta_by_metric: dict[str, tuple[str | None, str | None, str | None]] = {}
    if session is not None and hasattr(session, "execute"):
        try:
            stmt = (
                select(
                    MetricDefinition.key,
                    MetricDefinition.unit,
                    APIFieldMapping.source_path,
                    APIEndpoint.operation_key,
                )
                .outerjoin(APIFieldMapping, APIFieldMapping.metric_definition_id == MetricDefinition.id)
                .outerjoin(APIEndpointVersion, APIFieldMapping.endpoint_version_id == APIEndpointVersion.id)
                .outerjoin(APIEndpoint, APIEndpointVersion.endpoint_id == APIEndpoint.id)
                .where(MetricDefinition.is_active.is_(True))
            )
            for m_key, m_unit, s_path, op_key in session.execute(stmt).all():
                if m_key not in mapping_meta_by_metric:
                    mapping_meta_by_metric[m_key] = (m_unit, s_path, op_key)
        except Exception:
            pass

    rule_items: list[RuleItemResponse] = []
    for metric_name, rules in safety_rules.items():
        m_unit, s_path, op_key = mapping_meta_by_metric.get(metric_name, (None, None, None))
        for r in rules:
            rule_items.append(
                RuleItemResponse(
                    rule_id=r.rule_id,
                    metric=metric_name,
                    operator=r.operator,
                    threshold=r.threshold,
                    severity=r.severity,
                    message=r.message,
                    unit=m_unit,
                    source_path=s_path,
                    endpoint_operation_key=op_key,
                    when_path=r.when_path,
                    when_equals=r.when_equals,
                    monitor_interval_seconds=r.monitor_interval_seconds,
                    monitor_parameters=r.monitor_parameters,
                    monitor_enabled=r.monitor_enabled,
                )
            )
    return rule_items


@router.delete("/rules/{metric_key}/{rule_id}", status_code=status.HTTP_200_OK)
def delete_safety_rule(
    metric_key: str,
    rule_id: str,
    session: Session = Depends(get_db_session),
) -> dict[str, str]:
    """Delete a declarative safety rule by metric key and rule ID."""
    try:
        return EndpointRuleService.delete_rule_by_id(session, metric_key, rule_id)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/workspaces/{workspace_id}/rules",
    response_model=RuleItemResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_workspace_rule(
    workspace_id: uuid.UUID,
    payload: RuleInput,
    session: Session = Depends(get_db_session),
) -> RuleItemResponse:
    """Register or append a safety rule for a metric within the workspace."""
    workspace = session.scalars(
        select(Workspace).where(Workspace.id == workspace_id)
    ).first()
    if not workspace:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Workspace '{workspace_id}' not found.",
        )

    existing_metric = session.scalars(
        select(MetricDefinition).where(
            MetricDefinition.workspace_id == workspace_id,
            MetricDefinition.key == payload.metric_key.strip(),
        )
    ).first()

    rule_id = f"{payload.metric_key}_rule_{uuid.uuid4().hex[:6]}"
    new_rule_item = {
        "id": rule_id,
        "operator": payload.operator,
        "threshold": payload.threshold,
        "severity": payload.severity,
        "message": payload.message,
    }

    if existing_metric:
        meta = dict(existing_metric.metadata_json or {})
        existing_rules = list(meta.get("rules", []))
        existing_rules.append(new_rule_item)
        meta["rules"] = existing_rules
        existing_metric.metadata_json = meta
        unit_str = existing_metric.unit
    else:
        metric = MetricDefinition(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            key=payload.metric_key.strip(),
            name=payload.name.strip(),
            description=payload.message,
            data_type="number",
            unit=payload.unit or "",
            aggregation_method="last",
            metadata_json={"rules": [new_rule_item]},
            is_active=True,
        )
        session.add(metric)
        unit_str = payload.unit

    session.commit()

    return RuleItemResponse(
        rule_id=rule_id,
        metric=payload.metric_key,
        operator=payload.operator,
        threshold=payload.threshold,
        severity=payload.severity,
        message=payload.message,
        unit=unit_str,
        metric_name=payload.name,
    )


@router.get("/audit-events", response_model=list[AuditEventItemResponse])
def list_audit_events(
    severity: str | None = None,
    session: Session = Depends(get_db_session),
) -> list[AuditEventItemResponse]:
    """Retrieve immutable security audit trail events."""
    statement = select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(50)
    if severity:
        statement = select(AuditEvent).where(AuditEvent.severity == severity.upper()).order_by(AuditEvent.created_at.desc()).limit(50)
    events = session.scalars(statement).all()
    return [
        AuditEventItemResponse(
            id=e.id,
            workspace_id=e.workspace_id,
            actor_type=e.actor_type,
            event_category=e.event_category,
            severity=e.severity,
            action=e.action,
            details=e.details or {},
            created_at=e.created_at.isoformat() if e.created_at else "",
        )
        for e in events
    ]


@router.get("/agent-runs", response_model=list[AgentRunItemResponse])
def list_agent_runs(
    session: Session = Depends(get_db_session),
) -> list[AgentRunItemResponse]:
    """Retrieve execution history of previous agent sessions."""
    statement = select(AgentRun).order_by(AgentRun.started_at.desc()).limit(30)
    runs = session.scalars(statement).all()
    return [
        AgentRunItemResponse(
            id=r.id,
            workspace_id=r.workspace_id,
            prompt=r.prompt,
            status=r.status,
            total_steps=r.total_steps,
            latency_ms=r.latency_ms,
            token_usage=r.token_usage or {},
            final_response=r.final_response,
            created_at=r.created_at.isoformat() if r.created_at else "",
        )
        for r in runs
    ]


@router.get(
    "/endpoints/{endpoint_id}/rules",
    response_model=list[EndpointRuleItemResponse],
)
def list_endpoint_rules(
    endpoint_id: uuid.UUID,
    session: Session = Depends(get_db_session),
) -> list[EndpointRuleItemResponse]:
    """List all dynamic JSON-path deterministic rules bound to an endpoint."""
    try:
        items = EndpointRuleService.list_endpoint_rules(session, endpoint_id)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return [
        EndpointRuleItemResponse(
            rule_id=item.rule_id,
            mapping_id=item.mapping_id,
            endpoint_id=item.endpoint_id,
            endpoint_version_id=item.endpoint_version_id,
            metric_definition_id=item.metric_definition_id,
            metric_key=item.metric_key,
            name=item.name,
            source_path=item.source_path,
            operator=item.operator,
            threshold=item.threshold,
            severity=item.severity,
            message=item.message,
            unit=item.unit,
            source_unit=item.source_unit,
            when_path=item.when_path,
            when_equals=item.when_equals,
            monitor_interval_seconds=item.monitor_interval_seconds,
            monitor_parameters=item.monitor_parameters,
            monitor_enabled=item.monitor_enabled,
            is_active=item.is_active,
        )
        for item in items
    ]


@router.post(
    "/endpoints/{endpoint_id}/rules",
    response_model=EndpointRuleItemResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_endpoint_rule(
    endpoint_id: uuid.UUID,
    payload: EndpointRuleCreateRequest,
    session: Session = Depends(get_db_session),
) -> EndpointRuleItemResponse:
    """Create a dynamic JSON-path deterministic rule bound to an endpoint's active version."""
    try:
        item = EndpointRuleService.create_endpoint_rule(
            session=session,
            endpoint_id=endpoint_id,
            source_path=payload.source_path,
            operator=payload.operator,
            threshold=payload.threshold,
            severity=payload.severity,
            message=payload.message,
            name=payload.name,
            metric_key=payload.metric_key,
            unit=payload.unit,
            source_unit=payload.source_unit,
            when_path=payload.when_path,
            when_equals=payload.when_equals,
            monitor_interval_seconds=payload.monitor_interval_seconds,
            monitor_parameters=payload.monitor_parameters,
            monitor_enabled=payload.monitor_enabled,
        )
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except EndpointRuleError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return EndpointRuleItemResponse(
        rule_id=item.rule_id,
        mapping_id=item.mapping_id,
        endpoint_id=item.endpoint_id,
        endpoint_version_id=item.endpoint_version_id,
        metric_definition_id=item.metric_definition_id,
        metric_key=item.metric_key,
        name=item.name,
        source_path=item.source_path,
        operator=item.operator,
        threshold=item.threshold,
        severity=item.severity,
        message=item.message,
        unit=item.unit,
        source_unit=item.source_unit,
        when_path=item.when_path,
        when_equals=item.when_equals,
        monitor_interval_seconds=item.monitor_interval_seconds,
        monitor_parameters=item.monitor_parameters,
        monitor_enabled=item.monitor_enabled,
        is_active=item.is_active,
    )


@router.delete(
    "/endpoints/{endpoint_id}/rules/{mapping_id}",
    status_code=status.HTTP_200_OK,
)
def delete_endpoint_rule(
    endpoint_id: uuid.UUID,
    mapping_id: uuid.UUID,
    session: Session = Depends(get_db_session),
) -> dict[str, str]:
    """Delete an endpoint-bound dynamic field mapping rule."""
    try:
        return EndpointRuleService.delete_endpoint_rule(session, endpoint_id, mapping_id)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/endpoints/{endpoint_id}/rules/test",
    response_model=EndpointRuleTestResponse,
)
def test_endpoint_rule(
    endpoint_id: uuid.UUID,
    payload: EndpointRuleTestRequest,
) -> EndpointRuleTestResponse:
    """Dry-run a JSON path extraction, unit conversion, and rule condition against a sample payload."""
    _ = endpoint_id
    res = EndpointRuleService.test_endpoint_rule(
        sample_payload=payload.sample_payload,
        source_path=payload.source_path,
        operator=payload.operator,
        threshold=payload.threshold,
        severity=payload.severity,
        message=payload.message,
        unit=payload.unit,
        source_unit=payload.source_unit,
        when_path=payload.when_path,
        when_equals=payload.when_equals,
    )
    return EndpointRuleTestResponse(
        extracted_raw_value=res.extracted_raw_value,
        evaluated_value=res.evaluated_value,
        unit=res.unit,
        triggered=res.triggered,
        severity=res.severity,
        message=res.message,
        error=res.error,
    )


@router.get(
    "/endpoints/{endpoint_id}/parameters",
    response_model=list[EndpointParameterItemResponse],
)
def list_endpoint_parameters(
    endpoint_id: uuid.UUID,
    session: Session = Depends(get_db_session),
) -> list[EndpointParameterItemResponse]:
    """List active version parameters for an endpoint."""
    try:
        params = EndpointRuleService.list_endpoint_parameters(session, endpoint_id)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return [
        EndpointParameterItemResponse(
            name=p.name,
            location=p.location,
            data_type=p.data_type,
            is_required=p.is_required,
            default_value=p.default_value,
            description=p.description,
        )
        for p in params
    ]


@router.post(
    "/endpoints/{endpoint_id}/discover-paths",
    response_model=EndpointDiscoverPathsResponse,
)
def discover_endpoint_paths(
    endpoint_id: uuid.UUID,
    payload: EndpointDiscoverPathsRequest,
    session: Session = Depends(get_db_session),
    execution_service: APIExecutionService = Depends(get_execution_service),
) -> EndpointDiscoverPathsResponse:
    """Execute a live probe call against an endpoint and return all discoverable JSON paths."""
    try:
        sample_payload, paths, err = EndpointRuleService.discover_endpoint_paths(
            session=session,
            endpoint_id=endpoint_id,
            execution_service=execution_service,
            parameters=payload.parameters,
            json_body=payload.json_body,
        )
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return EndpointDiscoverPathsResponse(
        sample_payload=sample_payload,
        paths=[
            DiscoveredPathItem(
                path=p.path,
                value_type=p.value_type,
                sample_value=p.sample_value,
            )
            for p in paths
        ],
        error=err,
    )


@router.get("/monitor/status", response_model=MonitorStatusResponse)
def get_monitor_status() -> MonitorStatusResponse:
    """Retrieve background rule monitor status, per-rule last check values, and live alerts."""
    st = monitor_service.get_status()
    return MonitorStatusResponse(
        running=st["running"],
        rule_states=st["rule_states"],
        recent_alerts=st["recent_alerts"],
    )


@router.post("/monitor/alerts/clear", status_code=status.HTTP_200_OK)
def clear_monitor_alerts() -> dict[str, Any]:
    """Clear active live alerts generated by the background rule monitor."""
    cleared = monitor_service.clear_alerts()
    return {"status": "cleared", "cleared_count": cleared}


@router.post("/monitor/rules/{metric_key}/{rule_id}/check-now", status_code=status.HTTP_200_OK)
def check_monitor_rule_now(
    metric_key: str,
    rule_id: str,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Run an immediate evaluation of a specific monitored rule."""
    try:
        res = monitor_service.check_rule_now(session, metric_key, rule_id)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return {k: v for k, v in res.items() if k != "last_checked_mono"}


@router.patch("/monitor/rules/{metric_key}/{rule_id}", status_code=status.HTTP_200_OK)
def update_monitor_rule(
    metric_key: str,
    rule_id: str,
    payload: MonitorUpdateRequest,
    session: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Pause, resume, or update polling interval/parameters for a rule."""
    try:
        updated = monitor_service.update_rule_monitor(
            session,
            metric_key,
            rule_id,
            monitor_enabled=payload.monitor_enabled,
            monitor_interval_seconds=payload.monitor_interval_seconds,
            monitor_parameters=payload.monitor_parameters,
        )
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return {"status": "updated", "rule": updated}

