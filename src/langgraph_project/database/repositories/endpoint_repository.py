from __future__ import annotations

import uuid

from sqlalchemy import select

from langgraph_project.database.models.api_endpoint import (
    APIEndpoint,
    APIEndpointVersion,
    APIParameter,
)
from langgraph_project.database.models.api_source import APISource
from langgraph_project.database.repositories.api_source_repository import (
    _validate_pagination,
)
from langgraph_project.database.repositories.base import BaseRepository


class EndpointRepository(BaseRepository[APIEndpoint]):
    def __init__(self, session):
        super().__init__(session, APIEndpoint)

    def get_by_id(
        self,
        endpoint_id: uuid.UUID,
        *,
        api_source_id: uuid.UUID | None = None,
    ) -> APIEndpoint | None:
        statement = select(APIEndpoint).where(APIEndpoint.id == endpoint_id)
        if api_source_id is not None:
            statement = statement.where(
                APIEndpoint.api_source_id == api_source_id
            )
        return self.session.scalars(statement).one_or_none()

    def get_by_operation_key(
        self,
        api_source_id: uuid.UUID,
        operation_key: str,
    ) -> APIEndpoint | None:
        statement = select(APIEndpoint).where(
            APIEndpoint.api_source_id == api_source_id,
            APIEndpoint.operation_key == operation_key,
        )
        return self.session.scalars(statement).one_or_none()

    def list_by_source(
        self,
        api_source_id: uuid.UUID,
        *,
        enabled_only: bool = True,
        limit: int = 100,
        offset: int = 0,
    ) -> list[APIEndpoint]:
        _validate_pagination(limit, offset)
        statement = (
            select(APIEndpoint)
            .where(APIEndpoint.api_source_id == api_source_id)
            .order_by(APIEndpoint.name, APIEndpoint.id)
            .limit(limit)
            .offset(offset)
        )
        if enabled_only:
            statement = statement.where(APIEndpoint.is_enabled.is_(True))
        return list(self.session.scalars(statement).all())

    def get_active_version(
        self,
        endpoint_id: uuid.UUID,
    ) -> APIEndpointVersion | None:
        statement = (
            select(APIEndpointVersion)
            .where(
                APIEndpointVersion.endpoint_id == endpoint_id,
                APIEndpointVersion.is_active.is_(True),
            )
            .order_by(APIEndpointVersion.version_number.desc())
        )
        return self.session.scalars(statement).first()

    def list_versions(
        self,
        endpoint_id: uuid.UUID,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[APIEndpointVersion]:
        _validate_pagination(limit, offset)
        statement = (
            select(APIEndpointVersion)
            .where(APIEndpointVersion.endpoint_id == endpoint_id)
            .order_by(APIEndpointVersion.version_number.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(self.session.scalars(statement).all())

    def list_parameters(
        self,
        endpoint_version_id: uuid.UUID,
    ) -> list[APIParameter]:
        """Return parameter definitions for one endpoint version."""
        statement = (
            select(APIParameter)
            .where(APIParameter.endpoint_version_id == endpoint_version_id)
            .order_by(APIParameter.location, APIParameter.name)
        )
        return list(self.session.scalars(statement).all())

    def list_available_by_workspace(
        self,
        workspace_id: uuid.UUID,
    ) -> list[APIEndpoint]:
        """Return active endpoints from active sources in the workspace."""
        statement = (
            select(APIEndpoint)
            .join(
                APISource,
                APIEndpoint.api_source_id == APISource.id,
            )
            .where(
                APISource.workspace_id == workspace_id,
                APISource.status == "active",
                APIEndpoint.is_enabled.is_(True),
            )
            .order_by(APIEndpoint.name, APIEndpoint.id)
        )
        return list(self.session.scalars(statement).all())

    def list_all_by_workspace(
        self,
        workspace_id: uuid.UUID,
    ) -> list[APIEndpoint]:
        """Return all endpoints (both enabled and disabled) from active sources in the workspace."""
        statement = (
            select(APIEndpoint)
            .join(
                APISource,
                APIEndpoint.api_source_id == APISource.id,
            )
            .where(
                APISource.workspace_id == workspace_id,
                APISource.status == "active",
            )
            .order_by(APIEndpoint.name, APIEndpoint.id)
        )
        return list(self.session.scalars(statement).all())
