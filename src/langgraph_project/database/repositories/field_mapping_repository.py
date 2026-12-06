from __future__ import annotations

import uuid
from typing import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from langgraph_project.database.models.api_endpoint import APIEndpoint, APIEndpointVersion
from langgraph_project.database.models.api_field_mapping import APIFieldMapping
from langgraph_project.database.models.api_source import APISource
from langgraph_project.database.models.metric_definition import MetricDefinition
from langgraph_project.database.repositories.base import BaseRepository


class FieldMappingRepository(BaseRepository[APIFieldMapping]):
    """Data-access layer for endpoint-scoped field mappings and their metric definitions."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, APIFieldMapping)

    def list_by_endpoint_version(
        self,
        endpoint_version_id: uuid.UUID,
        *,
        active_only: bool = True,
    ) -> list[tuple[APIFieldMapping, MetricDefinition]]:
        """Return (APIFieldMapping, MetricDefinition) pairs for an endpoint version."""
        stmt = (
            select(APIFieldMapping, MetricDefinition)
            .join(MetricDefinition, APIFieldMapping.metric_definition_id == MetricDefinition.id)
            .where(APIFieldMapping.endpoint_version_id == endpoint_version_id)
            .order_by(APIFieldMapping.created_at.asc())
        )
        if active_only:
            stmt = stmt.where(
                APIFieldMapping.is_active.is_(True),
                MetricDefinition.is_active.is_(True),
            )
        rows = self.session.execute(stmt).all()
        return [(row[0], row[1]) for row in rows]

    def list_active_by_workspace_grouped(
        self,
        workspace_id: uuid.UUID,
    ) -> dict[str, list[tuple[APIFieldMapping, MetricDefinition]]]:
        """Load all active endpoint field mappings for a workspace grouped by endpoint operation_key."""
        stmt = (
            select(APIEndpoint.operation_key, APIFieldMapping, MetricDefinition)
            .join(APIEndpointVersion, APIFieldMapping.endpoint_version_id == APIEndpointVersion.id)
            .join(APIEndpoint, APIEndpointVersion.endpoint_id == APIEndpoint.id)
            .join(APISource, APIEndpoint.api_source_id == APISource.id)
            .join(MetricDefinition, APIFieldMapping.metric_definition_id == MetricDefinition.id)
            .where(
                APISource.workspace_id == workspace_id,
                APISource.status == "active",
                APIEndpoint.is_enabled.is_(True),
                APIEndpointVersion.is_active.is_(True),
                APIFieldMapping.is_active.is_(True),
                MetricDefinition.is_active.is_(True),
            )
            .order_by(APIFieldMapping.created_at.asc())
        )
        grouped: dict[str, list[tuple[APIFieldMapping, MetricDefinition]]] = {}
        for op_key, mapping, metric in self.session.execute(stmt).all():
            grouped.setdefault(op_key, []).append((mapping, metric))
        return grouped

    def get_with_metric(
        self,
        mapping_id: uuid.UUID,
    ) -> tuple[APIFieldMapping, MetricDefinition] | None:
        """Fetch a single field mapping together with its MetricDefinition."""
        stmt = (
            select(APIFieldMapping, MetricDefinition)
            .join(MetricDefinition, APIFieldMapping.metric_definition_id == MetricDefinition.id)
            .where(APIFieldMapping.id == mapping_id)
        )
        row = self.session.execute(stmt).first()
        if row is None:
            return None
        return (row[0], row[1])
