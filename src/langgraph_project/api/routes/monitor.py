from __future__ import annotations

from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from langgraph_project.api.deps.auth import (
    ADMIN_ROLES,
    ALL_ROLES,
    ensure_workspace_access,
    get_current_user,
    list_accessible_workspace_ids,
)
from langgraph_project.api.routes.agent import get_db_session
from langgraph_project.api.schemas import MonitorStatusResponse, MonitorUpdateRequest
from langgraph_project.application.exceptions import ResourceNotFoundError
from langgraph_project.application.monitor_service import monitor_service
from langgraph_project.database.models.metric_definition import MetricDefinition
from langgraph_project.database.models.user import User

router = APIRouter(tags=["Rule Monitor"])


def _ensure_metric_rule_access(
    session: Session,
    current_user: Any,
    metric_key: str,
    *,
    allowed_roles: tuple[str, ...],
) -> None:
    if not isinstance(current_user, User) or current_user.is_platform_admin:
        return
    metric = session.scalars(
        select(MetricDefinition).where(MetricDefinition.key == metric_key)
    ).first()
    if metric is not None and metric.workspace_id is not None:
        ensure_workspace_access(
            session, current_user, metric.workspace_id, allowed_roles=allowed_roles
        )


@router.get("/monitor/status", response_model=MonitorStatusResponse)
def get_monitor_status(
    workspace_id: uuid.UUID | None = None,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> MonitorStatusResponse:
    """Retrieve background rule monitor status, per-rule last check values, and live alerts scoped by workspace."""
    allowed_ids: set[uuid.UUID] | None = None
    if workspace_id is not None:
        ensure_workspace_access(session, current_user, workspace_id, allowed_roles=ALL_ROLES)
    elif isinstance(current_user, User):
        allowed_ids = list_accessible_workspace_ids(session, current_user)

    st = monitor_service.get_status(
        workspace_id=workspace_id,
        allowed_workspace_ids=allowed_ids,
    )
    return MonitorStatusResponse(
        running=st["running"],
        rule_states=st["rule_states"],
        recent_alerts=st["recent_alerts"],
    )


@router.post("/monitor/alerts/clear", status_code=status.HTTP_200_OK)
def clear_monitor_alerts(
    workspace_id: uuid.UUID | None = None,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Clear active live alerts for the target or accessible workspace(s)."""
    allowed_ids: set[uuid.UUID] | None = None
    if workspace_id is not None:
        ensure_workspace_access(session, current_user, workspace_id, allowed_roles=ADMIN_ROLES)
    elif isinstance(current_user, User):
        allowed_ids = list_accessible_workspace_ids(session, current_user)

    cleared = monitor_service.clear_alerts(
        workspace_id=workspace_id,
        allowed_workspace_ids=allowed_ids,
    )
    return {"status": "cleared", "cleared_count": cleared}


@router.post("/monitor/rules/{metric_key}/{rule_id}/check-now", status_code=status.HTTP_200_OK)
def check_monitor_rule_now(
    metric_key: str,
    rule_id: str,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Run an immediate evaluation of a specific monitored rule."""
    _ensure_metric_rule_access(session, current_user, metric_key, allowed_roles=ADMIN_ROLES)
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
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Pause, resume, or update polling interval/parameters for a rule."""
    _ensure_metric_rule_access(session, current_user, metric_key, allowed_roles=ADMIN_ROLES)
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
