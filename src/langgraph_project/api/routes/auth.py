from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from langgraph_project.api.deps.auth import get_current_user
from langgraph_project.api.routes.agent import get_db_session
from langgraph_project.application.auth_service import (
    AuthError,
    authenticate_user,
    register_user,
)
from langgraph_project.database.models.api_source import APISource
from langgraph_project.database.models.user import User
from langgraph_project.database.models.workspace import Workspace, WorkspaceMembership

router = APIRouter(prefix="/auth", tags=["Authentication"])
admin_router = APIRouter(prefix="/admin", tags=["Admin Users"])


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=4, max_length=128)
    full_name: str = Field(..., min_length=2, max_length=150)
    workspace_name: str | None = Field(default=None, max_length=150)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class UserProfileResponse(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    is_platform_admin: bool = False


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserProfileResponse
    default_workspace_id: uuid.UUID | None = None


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    session: Session = Depends(get_db_session),
) -> AuthTokenResponse:
    """Register a new user account and provision an isolated personal workspace."""
    try:
        user, workspace, token = register_user(
            session,
            email=payload.email,
            password=payload.password,
            full_name=payload.full_name,
            workspace_name=payload.workspace_name,
        )
    except AuthError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return AuthTokenResponse(
        access_token=token,
        user=UserProfileResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            is_platform_admin=user.is_platform_admin,
        ),
        default_workspace_id=workspace.id,
    )


@router.post("/login", response_model=AuthTokenResponse)
def login(
    payload: LoginRequest,
    session: Session = Depends(get_db_session),
) -> AuthTokenResponse:
    """Authenticate with email and password and return a JWT access token."""
    try:
        user, token = authenticate_user(
            session,
            email=payload.email,
            password=payload.password,
        )
    except AuthError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc

    return AuthTokenResponse(
        access_token=token,
        user=UserProfileResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            is_platform_admin=user.is_platform_admin,
        ),
    )


@router.get("/me", response_model=UserProfileResponse)
def get_me(current_user: User = Depends(get_current_user)) -> UserProfileResponse:
    """Return the profile of the currently authenticated user."""
    return UserProfileResponse(
        id=current_user.id,
        email=current_user.email,
        full_name=current_user.full_name,
        is_platform_admin=current_user.is_platform_admin,
    )


class AdminUserItemResponse(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    is_active: bool = True
    is_platform_admin: bool = False
    workspaces_count: int = 0
    created_at: str = ""


class AdminCreateUserRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=4, max_length=128)
    full_name: str = Field(..., min_length=2, max_length=150)
    is_platform_admin: bool = False
    workspace_name: str | None = Field(default=None, max_length=150)


class AdminUpdateUserRequest(BaseModel):
    is_platform_admin: bool | None = None
    is_active: bool | None = None


def _require_platform_admin(current_user: User) -> None:
    if not current_user.is_platform_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Platform administrator privileges required.",
        )


def _serialize_admin_user(session: Session, user: User) -> AdminUserItemResponse:
    ws_count = (
        session.scalars(
            select(func.count(WorkspaceMembership.id)).where(
                WorkspaceMembership.user_id == user.id,
                WorkspaceMembership.status == "active",
            )
        ).first()
        or 0
    )
    return AdminUserItemResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_active=user.is_active,
        is_platform_admin=user.is_platform_admin,
        workspaces_count=int(ws_count),
        created_at=user.created_at.isoformat() if user.created_at else "",
    )


@admin_router.get("/users", response_model=list[AdminUserItemResponse])
def list_platform_users(
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> list[AdminUserItemResponse]:
    """List all platform user accounts (platform administrators only)."""
    _require_platform_admin(current_user)
    users = session.scalars(select(User).order_by(User.created_at.desc())).all()
    return [_serialize_admin_user(session, u) for u in users]


@admin_router.post(
    "/users",
    response_model=AdminUserItemResponse,
    status_code=status.HTTP_201_CREATED,
)
def admin_create_user(
    payload: AdminCreateUserRequest,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> AdminUserItemResponse:
    """Create a new user or platform administrator account."""
    _require_platform_admin(current_user)
    try:
        user, _workspace, _token = register_user(
            session,
            email=payload.email,
            password=payload.password,
            full_name=payload.full_name,
            workspace_name=payload.workspace_name,
        )
    except AuthError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if payload.is_platform_admin:
        user.is_platform_admin = True
        session.commit()
    return _serialize_admin_user(session, user)


@admin_router.patch("/users/{user_id}", response_model=AdminUserItemResponse)
def admin_update_user(
    user_id: uuid.UUID,
    payload: AdminUpdateUserRequest,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> AdminUserItemResponse:
    """Promote/demote platform admin role or enable/disable a user account."""
    _require_platform_admin(current_user)
    target = session.scalars(select(User).where(User.id == user_id)).first()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if target.id == current_user.id:
        if payload.is_platform_admin is False or payload.is_active is False:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="You cannot demote or disable your own administrator account.",
            )

    if payload.is_platform_admin is not None:
        target.is_platform_admin = payload.is_platform_admin
    if payload.is_active is not None:
        target.is_active = payload.is_active

    session.commit()
    return _serialize_admin_user(session, target)


@admin_router.delete("/users/{user_id}", status_code=status.HTTP_200_OK)
def admin_delete_user(
    user_id: uuid.UUID,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    """Delete a user account and reassign created_by references safely."""
    _require_platform_admin(current_user)
    if user_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot delete your own administrator account.",
        )

    target = session.scalars(select(User).where(User.id == user_id)).first()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    # Safely detach RESTRICT foreign keys before deleting the user row
    session.execute(
        delete(WorkspaceMembership).where(WorkspaceMembership.user_id == target.id)
    )
    session.execute(
        update(Workspace)
        .where(Workspace.created_by == target.id)
        .values(created_by=current_user.id)
    )
    session.execute(
        update(APISource)
        .where(APISource.created_by == target.id)
        .values(created_by=current_user.id)
    )
    session.execute(delete(User).where(User.id == target.id))
    session.commit()
    return {"status": "deleted", "user_id": str(user_id)}
