import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint, DateTime, ForeignKey, Index, Numeric, String, Text,
    UniqueConstraint, func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from langgraph_project.database.base import Base


class Measurement(Base):
    __tablename__ = "measurements"

    __table_args__ = (
        CheckConstraint(
            "quality IN ('good', 'uncertain', 'bad', 'missing')",
            name="valid_quality",
        ),
        CheckConstraint(
            "(value_numeric IS NOT NULL)::int + "
            "(value_text IS NOT NULL)::int + "
            "(value_boolean IS NOT NULL)::int + "
            "(value_json IS NOT NULL)::int = 1",
            name="exactly_one_measurement_value",
        ),
        Index("ix_measurements_workspace_observed", "workspace_id", "observed_at"),
        Index(
            "ix_measurements_entity_metric_observed",
            "entity_id", "metric_definition_id", "observed_at",
        ),
        Index("ix_measurements_execution", "api_execution_id"),
        Index("ix_measurements_raw_payload", "raw_payload_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False
    )
    entity_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("domain_entities.id", ondelete="RESTRICT"), nullable=False
    )
    metric_definition_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("metric_definitions.id", ondelete="RESTRICT"), nullable=False
    )
    api_execution_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("api_executions.id", ondelete="RESTRICT"), nullable=False
    )
    raw_payload_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("raw_payloads.id", ondelete="SET NULL"), nullable=True
    )
    value_numeric: Mapped[Decimal | None] = mapped_column(Numeric(24, 8), nullable=True)
    value_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    value_boolean: Mapped[bool | None] = mapped_column(nullable=True)
    value_json: Mapped[dict | list | None] = mapped_column(JSONB, nullable=True)
    quality: Mapped[str] = mapped_column(
        String(20), nullable=False, default="good", server_default="good"
    )
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
