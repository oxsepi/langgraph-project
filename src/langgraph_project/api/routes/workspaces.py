from __future__ import annotations

from collections.abc import Generator, Sequence
from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from langgraph_project.api.routes.agent import get_db_session, get_safety_rules
from langgraph_project.api.schemas import (
    EndpointItemResponse,
    RuleItemResponse,
    WorkspaceItemResponse,
)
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
