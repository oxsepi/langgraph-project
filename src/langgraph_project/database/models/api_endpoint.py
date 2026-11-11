import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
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
from sqlalchemy.orm import Mapped, mapped_column

from langgraph_project.database.base import Base


class APIEndpoint(Base):
    __tablename__ = "api_endpoints"

    __table_args__ = (
        UniqueConstraint(
            "api_source_id",
            "operation_key",
            name="uq_api_endpoint_source_operation",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4,
    )

    api_source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("api_sources.id", ondelete="RESTRICT"),
        nullable=False,
    )

    operation_key: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    is_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class APIEndpointVersion(Base):
    __tablename__ = "api_endpoint_versions"

    __table_args__ = (
        UniqueConstraint(
            "endpoint_id",
            "version_number",
            name="uq_api_endpoint_version_number",
        ),
        CheckConstraint(
            "http_method IN ('GET', 'POST', 'PUT', 'PATCH', 'DELETE')",
            name="valid_http_method",
        ),
        CheckConstraint(
            "timeout_seconds > 0",
            name="positive_timeout",
        ),
        Index(
            "uq_active_endpoint_version",
            "endpoint_id",
            unique=True,
            postgresql_where=text("is_active = true"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4,
    )

    endpoint_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("api_endpoints.id", ondelete="RESTRICT"),
        nullable=False,
    )

    version_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    http_method: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
    )

    path: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    timeout_seconds: Mapped[Decimal] = mapped_column(
        Numeric(6, 2),
        nullable=False,
        default=Decimal("10.00"),
        server_default=text("10.00"),
    )

    retry_config: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )

    pagination_config: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    request_body_schema: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    response_schema: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class APIParameter(Base):
    __tablename__ = "api_parameters"

    __table_args__ = (
        UniqueConstraint(
            "endpoint_version_id",
            "location",
            "name",
            name="uq_api_parameter_version_location_name",
        ),
        CheckConstraint(
            "location IN ('query', 'path', 'header')",
            name="valid_parameter_location",
        ),
        CheckConstraint(
            "data_type IN ('string', 'integer', 'number', 'boolean', 'array', 'object')",
            name="valid_parameter_data_type",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4,
    )

    endpoint_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(
            "api_endpoint_versions.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    location: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    data_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    is_required: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )

    default_value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    validation_rules: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )