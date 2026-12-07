"""add session_id column and indexes to agent_runs

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-07 11:48:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, Sequence[str], None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_columns = {col["name"] for col in inspector.get_columns("agent_runs")}
    existing_indexes = {idx["name"] for idx in inspector.get_indexes("agent_runs")}

    if "session_id" not in existing_columns:
        op.add_column("agent_runs", sa.Column("session_id", sa.Uuid(), nullable=True))

    if "ix_agent_runs_session_id" not in existing_indexes:
        op.create_index(
            "ix_agent_runs_session_id",
            "agent_runs",
            ["session_id"],
            unique=False,
        )

    if "ix_agent_runs_workspace_session_started" not in existing_indexes:
        op.create_index(
            "ix_agent_runs_workspace_session_started",
            "agent_runs",
            ["workspace_id", "session_id", "started_at"],
            unique=False,
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_columns = {col["name"] for col in inspector.get_columns("agent_runs")}
    existing_indexes = {idx["name"] for idx in inspector.get_indexes("agent_runs")}

    if "ix_agent_runs_workspace_session_started" in existing_indexes:
        op.drop_index("ix_agent_runs_workspace_session_started", table_name="agent_runs")

    if "ix_agent_runs_session_id" in existing_indexes:
        op.drop_index("ix_agent_runs_session_id", table_name="agent_runs")

    if "session_id" in existing_columns:
        op.drop_column("agent_runs", "session_id")
