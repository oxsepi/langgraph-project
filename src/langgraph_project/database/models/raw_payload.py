import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from langgraph_project.database.base import Base


class RawPayload(Base):
    __tablename__ = "raw_payloads"

    __table_args__ = (
        CheckConstraint(
            "(payload_json IS NOT NULL AND payload_text IS NULL) OR "
            "(payload_json IS NULL AND payload_text IS NOT NULL)",
            name="exactly_one_payload_representation",
        ),
        CheckConstraint(
            "size_bytes IS NULL OR size_bytes >= 0", name="nonnegative_size"
        ),
        Index("ix_raw_payloads_execution_received", "api_execution_id", "received_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    api_execution_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("api_executions.id", ondelete="RESTRICT"), nullable=False
    )
    payload_json: Mapped[dict | list | None] = mapped_column(JSONB, nullable=True)
    payload_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_type: Mapped[str | None] = mapped_column(String(150), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    checksum_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
