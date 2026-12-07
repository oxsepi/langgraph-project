from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from typing import Any
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from langgraph_project.database.models.user import User
from langgraph_project.database.models.workspace import Role, Workspace, WorkspaceMembership

_JWT_DEFAULT_SECRET = "dev-local-jwt-secret-change-in-production"
_ROLE_DESCRIPTIONS = {
    "owner": "Full workspace ownership and administration",
    "admin": "Manage API sources, endpoints, rules, and workspace settings",
    "operator": "Execute agent missions and inspect workspace telemetry",
    "viewer": "Read-only access to workspace dashboards and logs",
}


class AuthError(Exception):
    """Raised when authentication or token validation fails."""


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + padding).encode("ascii"))


def _jwt_secret() -> bytes:
    raw = os.getenv("JWT_SECRET_KEY") or _JWT_DEFAULT_SECRET
    return raw.encode("utf-8")


def hash_password(password: str) -> str:
    """Hash a plaintext password using scrypt with a random 16-byte salt."""
    if not password or len(password) < 4:
        raise AuthError("Password must be at least 4 characters.")
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored scrypt hash."""
    if not password or not stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 3 or parts[0] != "scrypt":
        return False
    try:
        salt = bytes.fromhex(parts[1])
        expected = bytes.fromhex(parts[2])
    except ValueError:
        return False
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=len(expected))
    return hmac.compare_digest(derived, expected)


def create_access_token(
    user_id: uuid.UUID,
    email: str,
    *,
    is_platform_admin: bool = False,
    expires_seconds: int = 60 * 60 * 24,
) -> str:
    """Issue an RFC 7519 HS256 JWT access token."""
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": str(user_id),
        "email": email,
        "admin": is_platform_admin,
        "iat": now,
        "exp": now + max(60, expires_seconds),
    }
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = hmac.new(_jwt_secret(), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(signature)}"


def decode_access_token(token: str) -> dict[str, Any]:
    """Validate an HS256 JWT token and return its claims payload."""
    if not token or not isinstance(token, str):
        raise AuthError("Missing authentication token.")
    parts = token.strip().split(".")
    if len(parts) != 3:
        raise AuthError("Malformed authentication token.")

    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(_jwt_secret(), signing_input, hashlib.sha256).digest()
    try:
        actual_sig = _b64url_decode(sig_b64)
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception:
        raise AuthError("Invalid authentication token encoding.") from None

    if not hmac.compare_digest(expected_sig, actual_sig):
        raise AuthError("Invalid authentication token signature.")

    if not isinstance(payload, dict) or not payload.get("sub"):
        raise AuthError("Invalid authentication token payload.")

    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or time.time() >= exp:
        raise AuthError("Authentication token has expired.")

    return payload


def ensure_default_roles(session: Session) -> dict[str, Role]:
    """Ensure the four canonical RBAC roles exist in the roles table."""
    existing = {r.name: r for r in session.scalars(select(Role)).all()}
    for name, desc in _ROLE_DESCRIPTIONS.items():
        if name not in existing:
            role = Role(id=uuid.uuid4(), name=name, description=desc)
            session.add(role)
            existing[name] = role
    session.flush()
    return existing


def _make_unique_slug(session: Session, raw_name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", raw_name.strip().lower()).strip("-") or "workspace"
    base = base[:80]
    candidate = base
    suffix = 2
    while session.scalars(select(Workspace.id).where(Workspace.slug == candidate)).first() is not None:
        candidate = f"{base[:72]}-{suffix}"
        suffix += 1
    return candidate


def create_user_workspace(
    session: Session,
    *,
    user: User,
    name: str,
    description: str | None = None,
) -> Workspace:
    """Create a new workspace owned by the given user with an active owner membership."""
    clean_name = name.strip()
    if len(clean_name) < 2:
        raise AuthError("Workspace name must be at least 2 characters.")

    roles = ensure_default_roles(session)
    ws = Workspace(
        id=uuid.uuid4(),
        name=clean_name[:150],
        slug=_make_unique_slug(session, clean_name),
        description=description.strip() if description else None,
        status="active",
        created_by=user.id,
        llm_config={},
    )
    session.add(ws)
    session.flush()

    membership = WorkspaceMembership(
        id=uuid.uuid4(),
        workspace_id=ws.id,
        user_id=user.id,
        role_id=roles["owner"].id,
        status="active",
        joined_at=datetime.now(timezone.utc),
    )
    session.add(membership)
    session.flush()
    return ws


def register_user(
    session: Session,
    *,
    email: str,
    password: str,
    full_name: str,
    workspace_name: str | None = None,
) -> tuple[User, Workspace, str]:
    """Register a new user, provision their personal workspace, and issue a JWT."""
    clean_email = email.strip().lower()
    clean_name = full_name.strip()
    if "@" not in clean_email or len(clean_email) < 5:
        raise AuthError("A valid email address is required.")
    if len(clean_name) < 2:
        raise AuthError("Full name must be at least 2 characters.")

    existing = session.scalars(
        select(User).where(func.lower(User.email) == clean_email)
    ).first()
    if existing is not None:
        raise AuthError("An account with this email already exists.")

    user = User(
        id=uuid.uuid4(),
        email=clean_email,
        password_hash=hash_password(password),
        full_name=clean_name[:150],
        is_active=True,
        is_platform_admin=False,
        last_login_at=datetime.now(timezone.utc),
    )
    session.add(user)
    session.flush()

    ws_title = (workspace_name or "").strip() or f"{clean_name}'s Workspace"
    workspace = create_user_workspace(
        session,
        user=user,
        name=ws_title,
        description=f"Personal isolated workspace for {clean_name}.",
    )
    session.commit()

    token = create_access_token(
        user.id,
        user.email,
        is_platform_admin=user.is_platform_admin,
    )
    return user, workspace, token


def authenticate_user(
    session: Session,
    *,
    email: str,
    password: str,
) -> tuple[User, str]:
    """Authenticate an existing user by email and password and issue a JWT."""
    clean_email = email.strip().lower()
    user = session.scalars(
        select(User).where(func.lower(User.email) == clean_email)
    ).first()
    if user is None or not verify_password(password, user.password_hash):
        raise AuthError("Invalid email or password.")
    if not user.is_active:
        raise AuthError("This user account is inactive.")

    user.last_login_at = datetime.now(timezone.utc)
    session.commit()

    token = create_access_token(
        user.id,
        user.email,
        is_platform_admin=user.is_platform_admin,
    )
    return user, token
