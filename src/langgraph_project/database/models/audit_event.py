from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from langgraph_project.database.base import Base

if TYPE_CHECKING:
    from langgraph_project.database.models.workspace import Workspace


class AuditEvent(Base):
    """Immutable audit trail for security events, safety guard blocks, and configuration changes."""

    __tablename__ = "audit_events"

    __table_args__ = (
        CheckConstraint(
            "severity IN ('INFO', 'WARNING', 'CRITICAL')",
            name="valid_audit_severity",
        ),
        CheckConstraint(
            "actor_type IN ('user', 'agent', 'system')",
            name="valid_audit_actor_type",
        ),
        Index("ix_audit_events_workspace_created", "workspace_id", "created_at"),
        Index("ix_audit_events_severity", "severity"),
        Index("ix_audit_events_category", "event_category"),
        Index("ix_audit_events_actor", "actor_type", "actor_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workspaces.id", ondelete="SET NULL"), nullable=True
    )
    actor_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="system", server_default="system"
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    event_category: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(
        String(16), nullable=False, default="INFO", server_default="INFO"
    )
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    # Relationships
    workspace: Mapped[Workspace | None] = relationship("Workspace")
