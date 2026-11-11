import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, ForeignKey, Index, Numeric,
    String, Text, UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from langgraph_project.database.base import Base


class MetricDefinition(Base):
    __tablename__ = "metric_definitions"

    __table_args__ = (
        UniqueConstraint("workspace_id", "key", name="uq_metric_definition_workspace_key"),
        UniqueConstraint("id", "workspace_id", name="uq_metric_definition_id_workspace"),
        CheckConstraint(
            "data_type IN ('number', 'integer', 'boolean', 'string', 'json')",
            name="valid_data_type",
        ),
        CheckConstraint(
            "aggregation_method IN ('none', 'sum', 'avg', 'min', 'max', 'count', 'last')",
            name="valid_aggregation_method",
        ),
        Index("ix_metric_definitions_workspace_active", "workspace_id", "is_active"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    key: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="number", server_default="number"
    )
    unit: Mapped[str | None] = mapped_column(String(50), nullable=True)
    aggregation_method: Mapped[str] = mapped_column(
        String(20), nullable=False, default="last", server_default="last"
    )
    metadata_json: Mapped[dict] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict,
        server_default=text("'{}'::jsonb"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
        server_default=func.now(), onupdate=func.now(),
    )
