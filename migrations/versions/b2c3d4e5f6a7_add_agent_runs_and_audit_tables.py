"""add agent runs, steps, and audit events tables

Revision ID: b2c3d4e5f6a7
Revises: 0f7b7d532e02
Create Date: 2026-11-17 21:35:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, Sequence[str], None] = "0f7b7d532e02"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. agent_runs table
    op.create_table(
        "agent_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=32), server_default="pending", nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("total_steps", sa.Integer(), server_default="0", nullable=False),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column(
            "token_usage",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("final_response", sa.Text(), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed', 'blocked_by_guard')",
            name="valid_agent_run_status",
        ),
        sa.CheckConstraint(
            "latency_ms IS NULL OR latency_ms >= 0",
            name="nonnegative_agent_run_latency",
        ),
        sa.CheckConstraint(
            "completed_at IS NULL OR completed_at >= started_at",
            name="valid_agent_run_time",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_agent_runs_user_started", "agent_runs", ["user_id", "started_at"], unique=False
    )
    op.create_index(
        "ix_agent_runs_workspace_started",
        "agent_runs",
        ["workspace_id", "started_at"],
        unique=False,
    )
    op.create_index(
        "ix_agent_runs_workspace_status",
        "agent_runs",
        ["workspace_id", "status"],
        unique=False,
    )

    # 2. agent_run_steps table
    op.create_table(
        "agent_run_steps",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agent_run_id", sa.Uuid(), nullable=False),
        sa.Column("step_index", sa.Integer(), nullable=False),
        sa.Column("node_name", sa.String(length=64), nullable=False),
        sa.Column("step_type", sa.String(length=32), nullable=False),
        sa.Column("tool_name", sa.String(length=128), nullable=True),
        sa.Column(
            "tool_args",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "tool_output",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "alerts",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "has_critical_violation",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "latency_ms IS NULL OR latency_ms >= 0",
            name="nonnegative_step_latency",
        ),
        sa.CheckConstraint("step_index >= 1", name="positive_step_index"),
        sa.ForeignKeyConstraint(["agent_run_id"], ["agent_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("agent_run_id", "step_index", name="uq_agent_run_step_index"),
    )
    op.create_index(
        "ix_agent_run_steps_node_name", "agent_run_steps", ["node_name"], unique=False
    )
    op.create_index(
        "ix_agent_run_steps_run_step",
        "agent_run_steps",
        ["agent_run_id", "step_index"],
        unique=False,
    )

    # 3. audit_events table
    op.create_table(
        "audit_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=True),
        sa.Column("actor_type", sa.String(length=32), server_default="system", nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("event_category", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=16), server_default="INFO", nullable=False),
        sa.Column("action", sa.String(length=128), nullable=False),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "actor_type IN ('user', 'agent', 'system')",
            name="valid_audit_actor_type",
        ),
        sa.CheckConstraint(
            "severity IN ('INFO', 'WARNING', 'CRITICAL')",
            name="valid_audit_severity",
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_audit_events_actor", "audit_events", ["actor_type", "actor_id"], unique=False
    )
    op.create_index(
        "ix_audit_events_category", "audit_events", ["event_category"], unique=False
    )
    op.create_index(
        "ix_audit_events_severity", "audit_events", ["severity"], unique=False
    )
    op.create_index(
        "ix_audit_events_workspace_created",
        "audit_events",
        ["workspace_id", "created_at"],
        unique=False,
    )

    # 4. link api_executions to agent_runs
    op.add_column("api_executions", sa.Column("agent_run_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_api_executions_agent_run_id",
        "api_executions",
        "agent_runs",
        ["agent_run_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_api_executions_agent_run", "api_executions", ["agent_run_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_api_executions_agent_run", table_name="api_executions")
    op.drop_constraint("fk_api_executions_agent_run_id", "api_executions", type_="foreignkey")
    op.drop_column("api_executions", "agent_run_id")
    op.drop_table("audit_events")
    op.drop_table("agent_run_steps")
    op.drop_table("agent_runs")
