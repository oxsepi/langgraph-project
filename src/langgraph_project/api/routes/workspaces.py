from __future__ import annotations

from collections.abc import Generator, Sequence
import json
import os
from pathlib import Path
from typing import Annotated, Any
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from langgraph_project.api.deps.auth import (
    ADMIN_ROLES,
    ALL_ROLES,
    ensure_endpoint_access,
    ensure_source_access,
    ensure_workspace_access,
    get_current_user,
    list_accessible_workspace_ids,
)
from langgraph_project.api.routes.agent import get_db_session, get_execution_service, get_safety_rules
from langgraph_project.api.schemas import (
    APISourceItemResponse,
    AgentRunItemResponse,
    AuditEventItemResponse,
    CreateAPISourceRequest,
    CreateEndpointRequest,
    CreateWorkspaceRequest,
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
    LLMConfigInput,
    LLMConfigResponse,
    LLMTestResponse,
    WorkspaceItemResponse,
    UpdateWorkspaceRequest,
)
from langgraph_project.graph.llm import (
    build_chat_model,
    has_configured_secret,
    normalize_llm_config,
)
from langgraph_project.application.api_execution_service import APIExecutionService
from langgraph_project.application.auth_service import create_user_workspace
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
from langgraph_project.database.models.user import User
from langgraph_project.database.models.workspace import Workspace
from langgraph_project.database.repositories.endpoint_repository import EndpointRepository
from langgraph_project.processing.rule_engine import RuleDefinition

router = APIRouter(tags=["Workspaces & Rules"])


def _write_secret_to_env(secret_ref: str, secret_value: str) -> None:
    clean_val = secret_value.strip()
    if not clean_val or not secret_ref:
        return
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


def _serialize_workspace_llm_config(raw: Any) -> LLMConfigResponse:
    norm = normalize_llm_config(raw if isinstance(raw, dict) else None)
    return LLMConfigResponse(
        provider=norm["provider"],
        model_name=norm["model_name"],
        base_url=norm["base_url"],
        temperature=norm["temperature"],
        api_key_secret_ref=norm["api_key_secret_ref"],
        has_api_key=has_configured_secret(norm["api_key_secret_ref"]),
    )


@router.get("/workspaces", response_model=list[WorkspaceItemResponse])
def list_workspaces(
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> list[WorkspaceItemResponse]:
    """Retrieve active workspaces accessible to the authenticated user."""
    statement = select(Workspace).where(Workspace.status == "active")
    if isinstance(current_user, User):
        accessible_ids = list_accessible_workspace_ids(session, current_user)
        if accessible_ids is not None:
            if not accessible_ids:
                return []
            statement = statement.where(Workspace.id.in_(accessible_ids))
    statement = statement.order_by(Workspace.name)
    workspaces = session.scalars(statement).all()
    return [
        WorkspaceItemResponse(
            id=w.id,
            name=w.name,
            slug=w.slug,
            description=w.description,
            system_prompt=w.system_prompt,
            llm_config=_serialize_workspace_llm_config(getattr(w, "llm_config", None)),
            status=w.status,
        )
        for w in workspaces
    ]


@router.post(
    "/workspaces",
    response_model=WorkspaceItemResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_workspace(
    payload: CreateWorkspaceRequest,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> WorkspaceItemResponse:
    """Create a new isolated workspace (platform administrators only)."""
    if isinstance(current_user, User) and not current_user.is_platform_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only platform administrators can create additional workspaces.",
        )
    workspace = create_user_workspace(
        session,
        user=current_user,
        name=payload.name.strip(),
        description=payload.description.strip() if payload.description else None,
    )
    session.commit()
    return WorkspaceItemResponse(
        id=workspace.id,
        name=workspace.name,
        slug=workspace.slug,
        description=workspace.description,
        system_prompt=workspace.system_prompt,
        llm_config=_serialize_workspace_llm_config(getattr(workspace, "llm_config", None)),
        status=workspace.status,
    )


@router.patch("/workspaces/{workspace_id}", response_model=WorkspaceItemResponse)
def update_workspace(
    workspace_id: uuid.UUID,
    payload: UpdateWorkspaceRequest,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> WorkspaceItemResponse:
    """Update workspace properties including name, description, custom system prompt, and LLM provider."""
    ensure_workspace_access(session, current_user, workspace_id, allowed_roles=ADMIN_ROLES)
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
    if payload.llm_config is not None:
        norm = normalize_llm_config(
            {
                "provider": payload.llm_config.provider,
                "model_name": payload.llm_config.model_name,
                "base_url": payload.llm_config.base_url,
                "temperature": payload.llm_config.temperature,
                "api_key_secret_ref": payload.llm_config.api_key_secret_ref,
            }
        )
        if payload.llm_config.api_key_value and payload.llm_config.api_key_value.strip():
            secret_ref = norm["api_key_secret_ref"] or f"{norm['provider'].upper()}_API_KEY"
            norm["api_key_secret_ref"] = secret_ref
            _write_secret_to_env(secret_ref, payload.llm_config.api_key_value)
        workspace.llm_config = norm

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
            "llm_provider": (workspace.llm_config or {}).get("provider", "lm_studio"),
            "llm_model": (workspace.llm_config or {}).get("model_name"),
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
        llm_config=_serialize_workspace_llm_config(getattr(workspace, "llm_config", None)),
        status=workspace.status,
    )


@router.post("/workspaces/{workspace_id}/llm/test", response_model=LLMTestResponse)
def test_workspace_llm(
    workspace_id: uuid.UUID,
    payload: LLMConfigInput,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> LLMTestResponse:
    """Test connectivity and credentials for a candidate LLM configuration before saving."""
    ensure_workspace_access(session, current_user, workspace_id, allowed_roles=ADMIN_ROLES)
    import time
    from langchain_core.messages import HumanMessage

    workspace = session.scalars(select(Workspace).where(Workspace.id == workspace_id)).first()
    if not workspace:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Workspace '{workspace_id}' not found.",
        )

    norm = normalize_llm_config(
        {
            "provider": payload.provider,
            "model_name": payload.model_name,
            "base_url": payload.base_url,
            "temperature": payload.temperature,
            "api_key_secret_ref": payload.api_key_secret_ref,
        }
    )
    started = time.perf_counter()
    try:
        model = build_chat_model(
            norm,
            api_key_override=payload.api_key_value,
        )
        reply = model.invoke([HumanMessage(content="Reply with OK.")])
        latency = round((time.perf_counter() - started) * 1000.0, 1)
        preview = str(getattr(reply, "content", "") or "").strip()[:120]
        return LLMTestResponse(
            ok=True,
            provider=norm["provider"],
            model_name=norm["model_name"],
            latency_ms=latency,
            reply_preview=preview or "OK",
        )
    except Exception as exc:
        latency = round((time.perf_counter() - started) * 1000.0, 1)
        return LLMTestResponse(
            ok=False,
            provider=norm["provider"],
            model_name=norm["model_name"],
            latency_ms=latency,
            error=str(exc)[:300],
        )


@router.get(
    "/workspaces/{workspace_id}/sources",
    response_model=list[APISourceItemResponse],
)
def list_workspace_sources(
    workspace_id: uuid.UUID,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> list[APISourceItemResponse]:
    """List all API Sources configured within the specified workspace with auth metadata."""
    ensure_workspace_access(session, current_user, workspace_id, allowed_roles=ALL_ROLES)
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
    current_user: User = Depends(get_current_user),
) -> APISourceItemResponse:
    """Register a new API Source with credentials/auth, optional endpoints, and safety rules."""
    ensure_workspace_access(session, current_user, workspace_id, allowed_roles=ADMIN_ROLES)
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
    current_user: User = Depends(get_current_user),
) -> OpenAPIPreviewResponse:
    """Dry-run preview of an OpenAPI/Swagger JSON or YAML file before registering endpoints."""
    ensure_workspace_access(session, current_user, workspace_id, allowed_roles=ADMIN_ROLES)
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
    current_user: User = Depends(get_current_user),
) -> APISourceItemResponse:
    """Import an OpenAPI/Swagger JSON or YAML file as an APISource with selected endpoints."""
    ensure_workspace_access(session, current_user, workspace_id, allowed_roles=ADMIN_ROLES)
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
    current_user: User = Depends(get_current_user),
) -> OpenAPIPreviewResponse:
    """Dry-run preview of a remote OpenAPI/Swagger/Postman specification fetched from a URL."""
    ensure_workspace_access(session, current_user, workspace_id, allowed_roles=ADMIN_ROLES)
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
    current_user: User = Depends(get_current_user),
) -> APISourceItemResponse:
    """Import an OpenAPI/Swagger/Postman specification directly from an HTTP(S) URL."""
    ensure_workspace_access(session, current_user, workspace_id, allowed_roles=ADMIN_ROLES)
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
    current_user: User = Depends(get_current_user),
) -> list[EndpointItemResponse]:
    """List all API endpoints (both enabled and disabled) configured for this workspace."""
    ensure_workspace_access(session, current_user, workspace_id, allowed_roles=ALL_ROLES)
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
                retry_config=(dict(active_version.retry_config) if active_version and active_version.retry_config else {}),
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
    current_user: User = Depends(get_current_user),
) -> EndpointItemResponse:
    """Register a new API endpoint dynamically within the specified workspace."""
    ensure_workspace_access(session, current_user, workspace_id, allowed_roles=ADMIN_ROLES)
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
    current_user: User = Depends(get_current_user),
) -> EndpointItemResponse:
    """Register a new API endpoint directly under a specific API source."""
    ensure_source_access(session, current_user, source_id, allowed_roles=ADMIN_ROLES)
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


def _purge_endpoints(session: Session, endpoint_ids: Sequence[uuid.UUID]) -> None:
    """Delete endpoints and every RESTRICT child row in foreign-key order.

    ORM ``session.delete`` cannot order these rows because the models do not
    declare relationships, so a flush deletes parents before versions and
    PostgreSQL rejects the statement.
    """
    from langgraph_project.database.models.api_execution import APIExecution
    from langgraph_project.database.models.api_field_mapping import APIFieldMapping
    from langgraph_project.database.models.measurement import Measurement
    from langgraph_project.database.models.raw_payload import RawPayload

    if not endpoint_ids:
        return

    version_ids = select(APIEndpointVersion.id).where(
        APIEndpointVersion.endpoint_id.in_(endpoint_ids)
    )
    execution_ids = select(APIExecution.id).where(
        APIExecution.endpoint_version_id.in_(version_ids)
    )
    session.execute(delete(Measurement).where(Measurement.api_execution_id.in_(execution_ids)))
    session.execute(delete(RawPayload).where(RawPayload.api_execution_id.in_(execution_ids)))
    session.execute(delete(APIExecution).where(APIExecution.id.in_(execution_ids)))
    session.execute(delete(APIFieldMapping).where(APIFieldMapping.endpoint_version_id.in_(version_ids)))
    session.execute(delete(APIParameter).where(APIParameter.endpoint_version_id.in_(version_ids)))
    session.execute(delete(APIEndpointVersion).where(APIEndpointVersion.endpoint_id.in_(endpoint_ids)))
    session.execute(delete(APIEndpoint).where(APIEndpoint.id.in_(endpoint_ids)))


@router.delete(
    "/sources/{source_id}",
    status_code=status.HTTP_200_OK,
)
def delete_api_source(
    source_id: uuid.UUID,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Delete an API source, its endpoints, auth configs, and executions."""
    ensure_source_access(session, current_user, source_id, allowed_roles=ADMIN_ROLES)
    source = session.scalars(select(APISource).where(APISource.id == source_id)).first()
    if not source:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"API Source '{source_id}' not found.",
        )

    workspace_id = source.workspace_id
    source_name = source.name

    endpoint_ids = list(
        session.scalars(select(APIEndpoint.id).where(APIEndpoint.api_source_id == source_id)).all()
    )
    _purge_endpoints(session, endpoint_ids)
    session.execute(delete(APIAuthConfig).where(APIAuthConfig.api_source_id == source_id))
    session.execute(delete(APISource).where(APISource.id == source_id))
    session.expunge_all()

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
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Delete a specific API endpoint and its versions/parameters."""
    ensure_endpoint_access(session, current_user, endpoint_id, allowed_roles=ADMIN_ROLES)
    endpoint = session.scalars(select(APIEndpoint).where(APIEndpoint.id == endpoint_id)).first()
    if not endpoint:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Endpoint '{endpoint_id}' not found.",
        )

    endpoint_name = endpoint.name
    source = session.scalars(select(APISource).where(APISource.id == endpoint.api_source_id)).first()
    workspace_id = source.workspace_id if source else None

    _purge_endpoints(session, [endpoint.id])
    session.expunge_all()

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
    current_user: User = Depends(get_current_user),
) -> EndpointItemResponse:
    """Update an existing API endpoint, its active version path/method, and parameters."""
    ensure_endpoint_access(session, current_user, endpoint_id, allowed_roles=ADMIN_ROLES)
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

        if payload.retry_config is not None:
            active_version.retry_config = dict(payload.retry_config)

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
        retry_config=(dict(active_version.retry_config) if active_version and active_version.retry_config else {}),
    )



@router.get("/rules", response_model=list[RuleItemResponse])
def list_safety_rules(
    workspace_id: uuid.UUID | None = None,
    safety_rules: dict[str, Sequence[RuleDefinition]] = Depends(get_safety_rules),
    session: Session | None = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> list[RuleItemResponse]:
    """List declarative safety rules currently enforced on incoming tool telemetry."""
    from langgraph_project.database.models.api_field_mapping import APIFieldMapping

    accessible_ids: set[uuid.UUID] | None = None
    if isinstance(current_user, User) and session is not None:
        if workspace_id is not None:
            ensure_workspace_access(session, current_user, workspace_id, allowed_roles=ALL_ROLES)
        else:
            accessible_ids = list_accessible_workspace_ids(session, current_user)
            if accessible_ids is not None and not accessible_ids:
                return []

    mapping_meta_by_metric: dict[str, tuple[str | None, str | None, str | None]] = {}
    metric_workspaces: dict[str, set[uuid.UUID]] = {}
    if session is not None and hasattr(session, "execute"):
        try:
            stmt = (
                select(
                    MetricDefinition.key,
                    MetricDefinition.unit,
                    MetricDefinition.workspace_id,
                    APIFieldMapping.source_path,
                    APIEndpoint.operation_key,
                    APISource.workspace_id,
                )
                .outerjoin(APIFieldMapping, APIFieldMapping.metric_definition_id == MetricDefinition.id)
                .outerjoin(APIEndpointVersion, APIFieldMapping.endpoint_version_id == APIEndpointVersion.id)
                .outerjoin(APIEndpoint, APIEndpointVersion.endpoint_id == APIEndpoint.id)
                .outerjoin(APISource, APIEndpoint.api_source_id == APISource.id)
                .where(MetricDefinition.is_active.is_(True))
            )
            for m_key, m_unit, m_ws_id, s_path, op_key, ws_id in session.execute(stmt).all():
                if m_key not in mapping_meta_by_metric:
                    mapping_meta_by_metric[m_key] = (m_unit, s_path, op_key)
                if m_ws_id is not None:
                    metric_workspaces.setdefault(m_key, set()).add(m_ws_id)
                if ws_id is not None:
                    metric_workspaces.setdefault(m_key, set()).add(ws_id)
        except Exception:
            pass

    rule_items: list[RuleItemResponse] = []
    for metric_name, rules in safety_rules.items():
        ws_set = metric_workspaces.get(metric_name)
        if workspace_id is not None:
            if ws_set is not None and workspace_id not in ws_set:
                continue
        elif accessible_ids is not None:
            if ws_set is not None and not (ws_set & accessible_ids):
                continue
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
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    """Delete a declarative safety rule by metric key and rule ID."""
    if isinstance(current_user, User) and not current_user.is_platform_admin:
        metric = session.scalars(
            select(MetricDefinition).where(MetricDefinition.key == metric_key)
        ).first()
        if metric is not None and metric.workspace_id is not None:
            ensure_workspace_access(session, current_user, metric.workspace_id, allowed_roles=ADMIN_ROLES)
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
    current_user: User = Depends(get_current_user),
) -> RuleItemResponse:
    """Register or append a safety rule for a metric within the workspace."""
    ensure_workspace_access(session, current_user, workspace_id, allowed_roles=ADMIN_ROLES)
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
    workspace_id: uuid.UUID | None = None,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> list[AuditEventItemResponse]:
    """Retrieve immutable security audit trail events."""
    statement = select(AuditEvent)
    if severity:
        statement = statement.where(AuditEvent.severity == severity.upper())
    if workspace_id is not None:
        ensure_workspace_access(session, current_user, workspace_id, allowed_roles=ALL_ROLES)
        statement = statement.where(AuditEvent.workspace_id == workspace_id)
    elif isinstance(current_user, User):
        accessible_ids = list_accessible_workspace_ids(session, current_user)
        if accessible_ids is not None:
            if not accessible_ids:
                return []
            statement = statement.where(AuditEvent.workspace_id.in_(accessible_ids))
    statement = statement.order_by(AuditEvent.created_at.desc()).limit(50)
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
    workspace_id: uuid.UUID | None = None,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> list[AgentRunItemResponse]:
    """Retrieve execution history of previous agent sessions."""
    statement = select(AgentRun)
    if workspace_id is not None:
        ensure_workspace_access(session, current_user, workspace_id, allowed_roles=ALL_ROLES)
        statement = statement.where(AgentRun.workspace_id == workspace_id)
    elif isinstance(current_user, User):
        accessible_ids = list_accessible_workspace_ids(session, current_user)
        if accessible_ids is not None:
            if not accessible_ids:
                return []
            statement = statement.where(AgentRun.workspace_id.in_(accessible_ids))
    statement = statement.order_by(AgentRun.started_at.desc()).limit(30)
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


# Include modular sub-routers and re-export handlers for backwards-compatible imports
from langgraph_project.api.routes.endpoint_rules import (  # noqa: E402
    create_endpoint_rule,
    delete_endpoint_rule,
    discover_endpoint_paths,
    list_endpoint_parameters,
    list_endpoint_rules,
    router as endpoint_rules_router,
    test_endpoint_rule,
)
from langgraph_project.api.routes.monitor import (  # noqa: E402
    check_monitor_rule_now,
    clear_monitor_alerts,
    get_monitor_status,
    router as monitor_router,
    update_monitor_rule,
)
from langgraph_project.api.routes.measurements import (  # noqa: E402
    list_workspace_measurement_metrics,
    list_workspace_measurements,
    router as measurements_router,
)

router.include_router(endpoint_rules_router)
router.include_router(monitor_router)
router.include_router(measurements_router)


