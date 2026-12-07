from __future__ import annotations

from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from langgraph_project.api.deps.auth import (
    ALL_ROLES,
    ensure_workspace_access,
    get_current_user,
)
from langgraph_project.api.routes.agent import get_db_session
from langgraph_project.database.models.user import User
from langgraph_project.database.models.workspace import Workspace
from langgraph_project.database.repositories.measurement_repository import MeasurementRepository

router = APIRouter(tags=["Measurements"])


class MeasurementMetricSummaryResponse(BaseModel):
    metric_key: str
    metric_name: str
    unit: str | None = None
    entity_type: str
    entity_key: str
    point_count: int
    latest_at: str


class MeasurementPointResponse(BaseModel):
    id: str
    observed_at: str
    value: Any
    unit: str | None = None
    metric_key: str
    metric_name: str
    entity_type: str
    entity_key: str
    quality: str


@router.get(
    "/workspaces/{workspace_id}/measurements/metrics",
    response_model=list[MeasurementMetricSummaryResponse],
)
def list_workspace_measurement_metrics(
    workspace_id: uuid.UUID,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> list[MeasurementMetricSummaryResponse]:
    """List distinct metrics and entities that have recorded historical measurements."""
    ensure_workspace_access(session, current_user, workspace_id, allowed_roles=ALL_ROLES)
    ws = session.scalars(select(Workspace).where(Workspace.id == workspace_id)).first()
    if not ws:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Workspace '{workspace_id}' not found.",
        )

    items = MeasurementRepository(session).list_available_metrics(workspace_id)
    return [MeasurementMetricSummaryResponse(**item) for item in items]


@router.get(
    "/workspaces/{workspace_id}/measurements",
    response_model=list[MeasurementPointResponse],
)
def list_workspace_measurements(
    workspace_id: uuid.UUID,
    metric_key: str | None = None,
    entity_key: str | None = None,
    hours: int = 24,
    limit: int = 500,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> list[MeasurementPointResponse]:
    """Retrieve historical time-series measurement points for charting and trend analysis."""
    ensure_workspace_access(session, current_user, workspace_id, allowed_roles=ALL_ROLES)
    ws = session.scalars(select(Workspace).where(Workspace.id == workspace_id)).first()
    if not ws:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Workspace '{workspace_id}' not found.",
        )

    points = MeasurementRepository(session).list_series(
        workspace_id,
        metric_key=metric_key,
        entity_key=entity_key,
        hours=hours,
        limit=limit,
    )
    return [MeasurementPointResponse(**pt) for pt in points]
