from __future__ import annotations

import uuid

from sqlalchemy import select

from langgraph_project.database.models.api_source import APIAuthConfig, APISource
from langgraph_project.database.repositories.base import BaseRepository


class APISourceRepository(BaseRepository[APISource]):
    def __init__(self, session):
        super().__init__(session, APISource)

    def get_by_id(
        self,
        source_id: uuid.UUID,
        *,
        workspace_id: uuid.UUID | None = None,
    ) -> APISource | None:
        statement = select(APISource).where(APISource.id == source_id)
        if workspace_id is not None:
            statement = statement.where(APISource.workspace_id == workspace_id)
        return self.session.scalars(statement).one_or_none()

    def get_by_name(
        self,
        workspace_id: uuid.UUID,
        name: str,
    ) -> APISource | None:
        statement = select(APISource).where(
            APISource.workspace_id == workspace_id,
            APISource.name == name,
        )
        return self.session.scalars(statement).one_or_none()

    def list_by_workspace(
        self,
        workspace_id: uuid.UUID,
        *,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[APISource]:
        _validate_pagination(limit, offset)
        statement = (
            select(APISource)
            .where(APISource.workspace_id == workspace_id)
            .order_by(APISource.created_at.desc(), APISource.id)
            .limit(limit)
            .offset(offset)
        )
        if status is not None:
            statement = statement.where(APISource.status == status)
        return list(self.session.scalars(statement).all())

    def get_auth_config(
        self,
        source_id: uuid.UUID,
        *,
        active_only: bool = True,
    ) -> APIAuthConfig | None:
        statement = select(APIAuthConfig).where(
            APIAuthConfig.api_source_id == source_id
        )
        if active_only:
            statement = statement.where(APIAuthConfig.is_active.is_(True))
        return self.session.scalars(statement).one_or_none()


def _validate_pagination(limit: int, offset: int) -> None:
    if limit < 1:
        raise ValueError("limit must be greater than zero")
    if offset < 0:
        raise ValueError("offset cannot be negative")
