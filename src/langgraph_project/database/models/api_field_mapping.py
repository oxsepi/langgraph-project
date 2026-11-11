import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, ForeignKey, Index, String, Text,
    UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from langgraph_project.database.base import Base


class APIFieldMapping(Base):
    __tablename__ = "api_field_mappings"

    __table_args__ = (
        UniqueConstraint(
            "endpoint_version_id", "source_path", "metric_definition_id",
            name="uq_api_field_mapping_version_path_metric",
        ),
        CheckConstraint("length(source_path) > 0", name="nonempty_source_path"),
        Index("ix_api_field_mappings_metric", "metric_definition_id"),
        Index("ix_api_field_mappings_version_active", "endpoint_version_id", "is_active"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    endpoint_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("api_endpoint_versions.id", ondelete="RESTRICT"), nullable=False
    )
    metric_definition_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("metric_definitions.id", ondelete="RESTRICT"), nullable=False
    )
    source_path: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    transform_config: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    is_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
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
