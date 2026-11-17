from __future__ import annotations

from unittest.mock import patch

from langgraph_project.api.app import app
from langgraph_project.api.routes.health import get_health


def test_health_route_success():
    """Verify health route returns healthy status when database is reachable."""
    with patch("langgraph_project.api.routes.health.session_scope") as mock_scope:
        mock_session = mock_scope.return_value.__enter__.return_value
        mock_session.execute.return_value = None

        res = get_health()
        assert res.status == "healthy"
        assert res.database_connected is True
        assert res.version == "0.1.0"


def test_health_route_db_failure_returns_degraded():
    """Verify health route returns degraded status when database is unreachable."""
    with patch("langgraph_project.api.routes.health.session_scope") as mock_scope:
        mock_scope.side_effect = Exception("DB connection error")

        res = get_health()
        assert res.status == "degraded"
        assert res.database_connected is False


def test_app_openapi_schema():
    """Verify FastAPI application and OpenAPI documentation specification."""
    schema = app.openapi()
    assert schema["info"]["title"] == "Agentic AI Drilling & Telemetry Platform"
    assert schema["info"]["version"] == "0.1.0"
    assert "/api/health" in schema["paths"]
    assert "get" in schema["paths"]["/api/health"]
