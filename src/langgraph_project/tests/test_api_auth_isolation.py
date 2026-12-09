from __future__ import annotations

import asyncio
from unittest.mock import MagicMock
import uuid

from fastapi import HTTPException
import httpx
import pytest

from langgraph_project.api.app import app
from langgraph_project.api.deps.auth import (
    ADMIN_ROLES,
    ALL_ROLES,
    OPERATOR_ROLES,
    ensure_workspace_access,
    get_current_user,
    get_db_session,
)
from langgraph_project.application.auth_service import (
    AuthError,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from langgraph_project.database.models.user import User
from langgraph_project.database.models.workspace import Workspace


def _asgi_request(method: str, path: str, **kwargs) -> httpx.Response:
    """Execute a pure in-process ASGI request without opening sockets or lifespan threads."""
    async def _send() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(_send())


def test_password_hashing_and_verification() -> None:
    hashed = hash_password("super-secret-123")
    assert hashed.startswith("scrypt$")
    assert verify_password("super-secret-123", hashed) is True
    assert verify_password("wrong-password", hashed) is False
    assert verify_password("anything", "not-a-valid-hash") is False
    assert verify_password("anything", "") is False


def test_jwt_create_decode_and_tamper_rejection(monkeypatch: pytest.MonkeyPatch) -> None:
    user_id = uuid.uuid4()
    token = create_access_token(user_id=user_id, email="alice@example.com", expires_seconds=120)
    claims = decode_access_token(token)
    assert claims["sub"] == str(user_id)
    assert claims["email"] == "alice@example.com"

    # Tampered signature must fail
    parts = token.split(".")
    tampered = f"{parts[0]}.{parts[1]}.invalid_sig"
    with pytest.raises(AuthError):
        decode_access_token(tampered)

    # Expired token must fail when clock advances past exp
    import langgraph_project.application.auth_service as auth_mod

    monkeypatch.setattr(auth_mod.time, "time", lambda: claims["exp"] + 10)
    with pytest.raises(AuthError):
        decode_access_token(token)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/auth/me"),
        ("GET", "/api/workspaces"),
        ("POST", "/api/workspaces"),
        ("GET", "/api/rules"),
        ("GET", "/api/audit-events"),
        ("GET", "/api/agent-runs"),
        ("GET", "/api/monitor/status"),
        ("POST", "/api/agent/query"),
    ],
)
def test_protected_routes_require_bearer_token(method: str, path: str) -> None:
    mock_session = MagicMock()
    app.dependency_overrides[get_db_session] = lambda: mock_session
    try:
        resp = _asgi_request(method, path, json={} if method == "POST" else None)
        assert resp.status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_ensure_workspace_access_blocks_cross_tenant_user() -> None:
    user_a = User(
        id=uuid.uuid4(),
        email="alice@tenant-a.local",
        full_name="Alice",
        password_hash=hash_password("pass1234"),
        is_active=True,
        is_platform_admin=False,
    )
    ws_b_id = uuid.uuid4()

    mock_session = MagicMock()
    mock_session.execute.return_value.first.return_value = None
    mock_session.scalars.return_value.first.return_value = None

    with pytest.raises(HTTPException) as exc_info:
        ensure_workspace_access(mock_session, user_a, ws_b_id, allowed_roles=ALL_ROLES)
    assert exc_info.value.status_code == 403


def test_ensure_workspace_access_enforces_rbac_roles() -> None:
    viewer_user = User(
        id=uuid.uuid4(),
        email="viewer@tenant-a.local",
        full_name="Viewer User",
        password_hash=hash_password("pass1234"),
        is_active=True,
        is_platform_admin=False,
    )
    ws_id = uuid.uuid4()

    mock_session = MagicMock()
    mock_session.execute.return_value.first.return_value = ("viewer",)

    # Read allowed for viewer
    ensure_workspace_access(mock_session, viewer_user, ws_id, allowed_roles=ALL_ROLES)

    # Admin mutation blocked for viewer
    with pytest.raises(HTTPException) as exc_admin:
        ensure_workspace_access(mock_session, viewer_user, ws_id, allowed_roles=ADMIN_ROLES)
    assert exc_admin.value.status_code == 403

    # Operator execution blocked for viewer
    with pytest.raises(HTTPException) as exc_op:
        ensure_workspace_access(mock_session, viewer_user, ws_id, allowed_roles=OPERATOR_ROLES)
    assert exc_op.value.status_code == 403


def test_platform_admin_has_unrestricted_workspace_access() -> None:
    admin = User(
        id=uuid.uuid4(),
        email="admin@platform.local",
        full_name="Platform Admin",
        password_hash=hash_password("admin123"),
        is_active=True,
        is_platform_admin=True,
    )
    mock_session = MagicMock()
    ensure_workspace_access(mock_session, admin, uuid.uuid4(), allowed_roles=ADMIN_ROLES)


def test_http_cross_tenant_isolation_returns_403() -> None:
    user_a = User(
        id=uuid.uuid4(),
        email="alice@tenant-a.local",
        full_name="Alice",
        password_hash=hash_password("pass1234"),
        is_active=True,
        is_platform_admin=False,
    )
    ws_b_id = uuid.uuid4()

    mock_session = MagicMock()
    mock_session.execute.return_value.first.return_value = None
    mock_session.scalars.return_value.first.return_value = None

    app.dependency_overrides[get_db_session] = lambda: mock_session
    app.dependency_overrides[get_current_user] = lambda: user_a
    try:
        assert _asgi_request("GET", f"/api/workspaces/{ws_b_id}/sources").status_code == 403
        assert _asgi_request("GET", f"/api/workspaces/{ws_b_id}/endpoints").status_code == 403
        assert _asgi_request("PATCH", f"/api/workspaces/{ws_b_id}", json={"name": "Hijacked"}).status_code == 403
        assert _asgi_request("GET", f"/api/workspaces/{ws_b_id}/measurements").status_code == 403
        assert (
            _asgi_request(
                "POST",
                "/api/agent/query",
                json={"workspace_id": str(ws_b_id), "prompt": "List secrets"},
            ).status_code
            == 403
        )
    finally:
        app.dependency_overrides.clear()


def test_auth_me_returns_authenticated_user_profile() -> None:
    user = User(
        id=uuid.uuid4(),
        email="ops@example.com",
        full_name="Ops Engineer",
        password_hash=hash_password("secret123"),
        is_active=True,
        is_platform_admin=False,
    )
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        resp = _asgi_request("GET", "/api/auth/me")
        assert resp.status_code == 200
        body = resp.json()
        assert body["email"] == "ops@example.com"
        assert body["full_name"] == "Ops Engineer"
        assert body["is_platform_admin"] is False
    finally:
        app.dependency_overrides.clear()


def test_list_workspaces_filters_to_accessible_workspaces() -> None:
    user = User(
        id=uuid.uuid4(),
        email="tenant@example.com",
        full_name="Tenant User",
        password_hash=hash_password("secret123"),
        is_active=True,
        is_platform_admin=False,
    )
    ws_own = Workspace(
        id=uuid.uuid4(),
        name="Tenant A Ops",
        slug="tenant-a-ops",
        status="active",
        created_by=user.id,
    )

    mock_session = MagicMock()
    mock_session.scalars.return_value.all.side_effect = [
        [ws_own.id],
        [ws_own.id],
        [ws_own],
    ]

    app.dependency_overrides[get_db_session] = lambda: mock_session
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        resp = _asgi_request("GET", "/api/workspaces")
        assert resp.status_code == 200
        items = resp.json()
        assert len(items) == 1
        assert items[0]["id"] == str(ws_own.id)
        assert items[0]["name"] == "Tenant A Ops"
    finally:
        app.dependency_overrides.clear()


def test_non_admin_cannot_create_additional_workspace() -> None:
    regular_user = User(
        id=uuid.uuid4(),
        email="regular@example.com",
        full_name="Regular User",
        password_hash=hash_password("secret123"),
        is_active=True,
        is_platform_admin=False,
    )
    mock_session = MagicMock()
    app.dependency_overrides[get_db_session] = lambda: mock_session
    app.dependency_overrides[get_current_user] = lambda: regular_user
    try:
        resp = _asgi_request(
            "POST",
            "/api/workspaces",
            json={"name": "Unauthorized Extra Workspace"},
        )
        assert resp.status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_monitor_status_isolates_alerts_by_workspace() -> None:
    from langgraph_project.application.monitor_service import RuleMonitorService

    svc = RuleMonitorService()
    ws_a = uuid.uuid4()
    ws_b = uuid.uuid4()

    svc._recent_alerts.appendleft(
        {
            "id": "a1",
            "workspace_id": str(ws_a),
            "rule_id": "r1",
            "metric": "price",
            "endpoint_operation_key": "get_stock",
            "source_path": "price",
            "observed_value": 450,
            "threshold": 451,
            "severity": "WARNING",
            "message": "WS A alert",
            "triggered_at": "2026-12-07T00:00:00Z",
        }
    )
    svc._recent_alerts.appendleft(
        {
            "id": "b1",
            "workspace_id": str(ws_b),
            "rule_id": "r2",
            "metric": "temp",
            "endpoint_operation_key": "get_weather",
            "source_path": "temp",
            "observed_value": 45,
            "threshold": 40,
            "severity": "CRITICAL",
            "message": "WS B alert",
            "triggered_at": "2026-12-07T00:00:00Z",
        }
    )

    st_a = svc.get_status(workspace_id=ws_a)
    assert [a["id"] for a in st_a["recent_alerts"]] == ["a1"]

    st_b = svc.get_status(allowed_workspace_ids={ws_b})
    assert [a["id"] for a in st_b["recent_alerts"]] == ["b1"]

    # Clearing WS A alerts must leave WS B alerts untouched
    cleared = svc.clear_alerts(workspace_id=ws_a)
    assert cleared == 1
    assert [a["id"] for a in svc.get_status(workspace_id=ws_b)["recent_alerts"]] == ["b1"]


def test_admin_users_routes_require_platform_admin() -> None:
    regular_user = User(
        id=uuid.uuid4(),
        email="regular@example.com",
        full_name="Regular User",
        password_hash=hash_password("secret123"),
        is_active=True,
        is_platform_admin=False,
    )
    mock_session = MagicMock()
    app.dependency_overrides[get_db_session] = lambda: mock_session
    app.dependency_overrides[get_current_user] = lambda: regular_user
    try:
        assert _asgi_request("GET", "/api/admin/users").status_code == 403
        assert _asgi_request("DELETE", f"/api/admin/users/{uuid.uuid4()}").status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_admin_cannot_delete_or_demote_self() -> None:
    admin = User(
        id=uuid.uuid4(),
        email="admin@platform.local",
        full_name="Platform Admin",
        password_hash=hash_password("admin123"),
        is_active=True,
        is_platform_admin=True,
    )
    mock_session = MagicMock()
    mock_session.scalars.return_value.first.return_value = admin
    app.dependency_overrides[get_db_session] = lambda: mock_session
    app.dependency_overrides[get_current_user] = lambda: admin
    try:
        assert _asgi_request("DELETE", f"/api/admin/users/{admin.id}").status_code == 400
        assert (
            _asgi_request(
                "PATCH",
                f"/api/admin/users/{admin.id}",
                json={"is_platform_admin": False},
            ).status_code
            == 400
        )
    finally:
        app.dependency_overrides.clear()

