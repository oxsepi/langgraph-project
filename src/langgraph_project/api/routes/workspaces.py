from __future__ import annotations

from collections.abc import Generator, Sequence
from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from langgraph_project.api.routes.agent import get_db_session, get_safety_rules
from langgraph_project.api.schemas import (
    CreateEndpointRequest,
    EndpointItemResponse,
    RuleItemResponse,
    WorkspaceItemResponse,
)
from langgraph_project.database.models.api_endpoint import (
    APIEndpoint,
    APIEndpointVersion,
)
from langgraph_project.database.models.api_source import APISource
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
            status=w.status,
        )
        for w in workspaces
    ]


@router.get(
    "/workspaces/{workspace_id}/endpoints",
    response_model=list[EndpointItemResponse],
)
def list_workspace_endpoints(
    workspace_id: uuid.UUID,
    session: Session = Depends(get_db_session),
) -> list[EndpointItemResponse]:
    """List all active API endpoints accessible within the specified workspace."""
    repo = EndpointRepository(session)
    endpoints = repo.list_available_by_workspace(workspace_id)

    results: list[EndpointItemResponse] = []
    for ep in endpoints:
        active_version = repo.get_active_version(ep.id)
        http_method = active_version.http_method if active_version else "GET"
        path = active_version.path if active_version else "/"
        results.append(
            EndpointItemResponse(
                id=ep.id,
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

    version = APIEndpointVersion(
        id=uuid.uuid4(),
        endpoint_id=ep_id,
        version_number=1,
        http_method=method,
        path=endpoint_path,
        is_active=True,
    )
    session.add(version)
    session.commit()

    return EndpointItemResponse(
        id=ep_id,
        operation_key=endpoint.operation_key,
        name=endpoint.name,
        description=endpoint.description,
        http_method=version.http_method,
        path=version.path,
        is_enabled=endpoint.is_enabled,
    )



@router.get("/rules", response_model=list[RuleItemResponse])
def list_safety_rules(
    safety_rules: dict[str, Sequence[RuleDefinition]] = Depends(get_safety_rules),
) -> list[RuleItemResponse]:
    """List declarative safety rules currently enforced on incoming tool telemetry."""
    rule_items: list[RuleItemResponse] = []
    for metric_name, rules in safety_rules.items():
        for r in rules:
            rule_items.append(
                RuleItemResponse(
                    rule_id=r.rule_id,
                    metric=metric_name,
                    operator=r.operator,
                    threshold=r.threshold,
                    severity=r.severity,
                    message=r.message,
                )
            )
    return rule_items
