from __future__ import annotations

from typing import Any, Generic, TypeVar

from sqlalchemy import exists, func, select
from sqlalchemy.inspection import inspect
from sqlalchemy.orm import Session

from langgraph_project.database.base import Base

ModelT = TypeVar("ModelT", bound=Base)


class RepositoryError(Exception):
    """Base exception for repository-layer errors."""


class EntityNotFoundError(RepositoryError):
    """Raised when a requested database entity does not exist."""


class InvalidStateTransitionError(RepositoryError):
    """Raised when an entity cannot move to the requested state."""


class BaseRepository(Generic[ModelT]):
    """Small SQLAlchemy repository base.

    A repository uses a caller-owned Session. It never commits or closes that
    Session; transaction boundaries belong to the application/service layer.
    """

    def __init__(self, session: Session, model: type[ModelT]) -> None:
        self.session = session
        self.model = model

    def get(self, entity_id: Any) -> ModelT | None:
        return self.session.get(self.model, entity_id)

    def add(self, entity: ModelT, *, flush: bool = False) -> ModelT:
        self.session.add(entity)
        if flush:
            self.session.flush()
        return entity

    def create(self, *, flush: bool = False, **values: Any) -> ModelT:
        entity = self.model(**values)
        return self.add(entity, flush=flush)

    def update(
        self,
        entity: ModelT,
        values: dict[str, Any],
        *,
        flush: bool = False,
    ) -> ModelT:
        """Update mapped non-primary-key columns only."""
        mapper = inspect(self.model)
        mapped_columns = {attribute.key for attribute in mapper.column_attrs}
        primary_keys = {column.key for column in mapper.primary_key}

        unknown = set(values) - mapped_columns
        protected = set(values) & primary_keys
        if unknown:
            raise ValueError(f"Unknown mapped fields: {sorted(unknown)}")
        if protected:
            raise ValueError(
                f"Primary-key fields cannot be updated: {sorted(protected)}"
            )

        for field, value in values.items():
            setattr(entity, field, value)

        if flush:
            self.session.flush()
        return entity

    def delete(self, entity: ModelT, *, flush: bool = False) -> None:
        self.session.delete(entity)
        if flush:
            self.session.flush()

    def delete_by_id(self, entity_id: Any, *, flush: bool = False) -> bool:
        entity = self.get(entity_id)
        if entity is None:
            return False
        self.delete(entity, flush=flush)
        return True

    def count(self, **filters: Any) -> int:
        statement = select(func.count()).select_from(self.model)
        if filters:
            statement = statement.filter_by(**filters)
        return int(self.session.scalar(statement) or 0)

    def exists(self, **filters: Any) -> bool:
        mapped_columns = {attribute.key for attribute in inspect(self.model).column_attrs}
        unknown = set(filters) - mapped_columns
        if unknown:
            raise ValueError(f"Unknown mapped fields: {sorted(unknown)}")

        criteria = [getattr(self.model, key) == value for key, value in filters.items()]
        statement = select(
            exists(select(1).select_from(self.model).where(*criteria))
        )
        return bool(self.session.scalar(statement))
