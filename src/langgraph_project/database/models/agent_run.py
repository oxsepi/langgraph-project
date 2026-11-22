from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from langgraph_project.database.base import Base

if TYPE_CHECKING:
    from langgraph_project.database.models.api_execution import APIExecution
    from langgraph_project.database.models.user import User
    from langgraph_project.database.models.workspace import Workspace


class AgentRun(Base):
    __tablename__ = "agent_runs"

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed', 'blocked_by_guard')",
            name="valid_agent_run_status",
        ),
        CheckConstraint(
            "latency_ms IS NULL OR latency_ms >= 0",
            name="nonnegative_agent_run_latency",
        ),
        CheckConstraint(
            "completed_at IS NULL OR completed_at >= started_at",
            name="valid_agent_run_time",
        ),
        Index("ix_agent_runs_workspace_started", "workspace_id", "started_at"),
        Index("ix_agent_runs_workspace_session_started", "workspace_id", "session_id", "started_at"),
        Index("ix_agent_runs_workspace_status", "workspace_id", "status"),
        Index("ix_agent_runs_user_started", "user_id", "started_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        nullable=True, index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending", server_default="pending"
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    total_steps: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    token_usage: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    final_response: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    # Relationships
    workspace: Mapped[Workspace] = relationship("Workspace")
    user: Mapped[User | None] = relationship("User")
    steps: Mapped[list[AgentRunStep]] = relationship(
        "AgentRunStep",
        back_populates="agent_run",
        cascade="all, delete-orphan",
        order_by="AgentRunStep.step_index",
    )
    api_executions: Mapped[list[APIExecution]] = relationship(
        "APIExecution", back_populates="agent_run"
    )


class AgentRunStep(Base):
    __tablename__ = "agent_run_steps"

    __table_args__ = (
        UniqueConstraint("agent_run_id", "step_index", name="uq_agent_run_step_index"),
        CheckConstraint("step_index >= 1", name="positive_step_index"),
        CheckConstraint(
            "latency_ms IS NULL OR latency_ms >= 0",
            name="nonnegative_step_latency",
        ),
        Index("ix_agent_run_steps_run_step", "agent_run_id", "step_index"),
        Index("ix_agent_run_steps_node_name", "node_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    agent_run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False
    )
    step_index: Mapped[int] = mapped_column(Integer, nullable=False)
    node_name: Mapped[str] = mapped_column(String(64), nullable=False)
    step_type: Mapped[str] = mapped_column(String(32), nullable=False)
    tool_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    tool_args: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    tool_output: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True
    )
    alerts: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    has_critical_violation: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    # Relationships
    agent_run: Mapped[AgentRun] = relationship("AgentRun", back_populates="steps")
