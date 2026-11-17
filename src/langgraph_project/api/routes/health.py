from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import text

from langgraph_project.api.schemas import HealthResponse
from langgraph_project.database.connection import session_scope

router = APIRouter(prefix="/health", tags=["Health"])


@router.get("", response_model=HealthResponse)
def get_health() -> HealthResponse:
    """Return health status of API and underlying database connectivity."""
    db_ok = False
    try:
        with session_scope() as session:
            session.execute(text("SELECT 1"))
            db_ok = True
    except Exception:
        db_ok = False

    return HealthResponse(
        status="healthy" if db_ok else "degraded",
        version="0.1.0",
        database_connected=db_ok,
        details={"environment": "development"},
    )
