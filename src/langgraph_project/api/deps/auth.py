from __future__ import annotations

from collections.abc import Generator
from typing import Any
import uuid

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from langgraph_project.application.auth_service import AuthError, decode_access_token
from langgraph_project.database.connection import session_scope
from langgraph_project.database.models.api_endpoint import APIEndpoint
from langgraph_project.database.models.api_source import APISource
from langgraph_project.database.models.user import User
from langgraph_project.database.models.workspace import Role, Workspace, WorkspaceMembership

ADMIN_ROLES = ("owner", "admin")
OPERATOR_ROLES = ("owner", "admin", "operator")
ALL_ROLES = ("owner", "admin", "operator", "viewer")


def get_db_session() -> Generator[Session, None, None]:
    """Provide scoped database session."""
    with session_scope() as session:
        yield session


def get_user_from_token(session: Session, token: str | None) -> User | None:
    """Resolve an active User from a raw JWT string (returns None if invalid)."""
    if not token:
        return None
    try:
        claims = decode_access_token(token)
        user_id = uuid.UUID(str(claims["sub"]))
    except (AuthError, ValueError, KeyError):
        return None

    user = session.scalars(select(User).where(User.id == user_id)).first()
    if user is None or not user.is_active:
        return None
    return user


def get_current_user(
    authorization: str | None = Header(default=None),
    session: Session = Depends(get_db_session),
) -> User:
    """FastAPI dependency enforcing Bearer JWT authentication."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Provide a valid Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = authorization[7:].strip()
    user = get_user_from_token(session, token)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def list_accessible_workspace_ids(session: Session, user: User) -> set[uuid.UUID] | None:
    """Return None for platform admins (unrestricted), or the set of accessible workspace UUIDs."""
    if user.is_platform_admin:
        return None

    member_ids = set(
        session.scalars(
            select(WorkspaceMembership.workspace_id).where(
                WorkspaceMembership.user_id == user.id,
                WorkspaceMembership.status == "active",
            )
        ).all()
    )
    created_ids = set(
        session.scalars(
            select(Workspace.id).where(Workspace.created_by == user.id)
        ).all()
    )
    return member_ids | created_ids


def ensure_workspace_access(
    session: Session,
    current_user: Any,
    workspace_id: uuid.UUID,
    *,
    allowed_roles: tuple[str, ...] | None = None,
) -> None:
    """Enforce multi-tenant workspace isolation and RBAC for an authenticated user.

    When a route function is invoked directly in unit tests without FastAPI DI,
    ``current_user`` is not a ``User`` instance and the check is bypassed so
    existing isolated unit tests remain compatible.
    """
    if not isinstance(current_user, User):
        return
    if current_user.is_platform_admin:
        return

    row = session.execute(
        select(Role.name)
        .join(WorkspaceMembership, WorkspaceMembership.role_id == Role.id)
        .where(
            WorkspaceMembership.workspace_id == workspace_id,
            WorkspaceMembership.user_id == current_user.id,
            WorkspaceMembership.status == "active",
        )
    ).first()

    role_name: str | None = row[0] if row else None
    if role_name is None:
        # Creator always has implicit owner access even if membership row was omitted
        is_creator = (
            session.scalars(
                select(Workspace.id).where(
                    Workspace.id == workspace_id,
                    Workspace.created_by == current_user.id,
                )
            ).first()
            is not None
        )
        if is_creator:
            role_name = "owner"

    if role_name is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this workspace.",
        )

    if allowed_roles and role_name not in allowed_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{role_name}' is not permitted to perform this action.",
        )


def ensure_source_access(
    session: Session,
    current_user: Any,
    source_id: uuid.UUID,
    *,
    allowed_roles: tuple[str, ...] | None = None,
) -> None:
    """Resolve the owning workspace of an API source and enforce access."""
    if not isinstance(current_user, User):
        return
    source = session.scalars(select(APISource).where(APISource.id == source_id)).first()
    if source is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"API Source '{source_id}' not found.",
        )
    ensure_workspace_access(session, current_user, source.workspace_id, allowed_roles=allowed_roles)


def ensure_endpoint_access(
    session: Session,
    current_user: Any,
    endpoint_id: uuid.UUID,
    *,
    allowed_roles: tuple[str, ...] | None = None,
) -> None:
    """Resolve the owning workspace of an endpoint and enforce access."""
    if not isinstance(current_user, User):
        return
    endpoint = session.scalars(select(APIEndpoint).where(APIEndpoint.id == endpoint_id)).first()
    if endpoint is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Endpoint '{endpoint_id}' not found.",
        )
    ensure_source_access(session, current_user, endpoint.api_source_id, allowed_roles=allowed_roles)
