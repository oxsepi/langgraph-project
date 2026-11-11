from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from langgraph_project.database.models.api_execution import APIExecution
from langgraph_project.database.repositories.api_source_repository import (
    _validate_pagination,
)
from langgraph_project.database.repositories.base import (
    BaseRepository,
    EntityNotFoundError,
    InvalidStateTransitionError,
)


class ExecutionRepository(BaseRepository[APIExecution]):
    TERMINAL_STATUSES = {"succeeded", "failed", "timeout", "cancelled"}

    def __init__(self, session):
        super().__init__(session, APIExecution)

    def get_by_id(
        self,
        execution_id: uuid.UUID,
        *,
        workspace_id: uuid.UUID | None = None,
    ) -> APIExecution | None:
        statement = select(APIExecution).where(APIExecution.id == execution_id)
        if workspace_id is not None:
            statement = statement.where(
                APIExecution.workspace_id == workspace_id
            )
        return self.session.scalars(statement).one_or_none()

    def list_by_workspace(
        self,
        workspace_id: uuid.UUID,
        *,
        status: str | None = None,
        endpoint_version_id: uuid.UUID | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[APIExecution]:
        _validate_pagination(limit, offset)
        statement = select(APIExecution).where(
            APIExecution.workspace_id == workspace_id
        )
        if status is not None:
            statement = statement.where(APIExecution.status == status)
        if endpoint_version_id is not None:
            statement = statement.where(
                APIExecution.endpoint_version_id == endpoint_version_id
            )
        statement = (
            statement.order_by(APIExecution.started_at.desc(), APIExecution.id)
            .limit(limit)
            .offset(offset)
        )
        return list(self.session.scalars(statement).all())

    def create_execution(
        self,
        *,
        workspace_id: uuid.UUID,
        endpoint_version_id: uuid.UUID,
        attempt_number: int = 1,
        request_metadata: dict[str, Any] | None = None,
        flush: bool = True,
    ) -> APIExecution:
        if attempt_number < 1:
            raise ValueError("attempt_number must be at least 1")
        if request_metadata is not None and not isinstance(request_metadata, dict):
            raise TypeError("request_metadata must be a dictionary")

        execution = APIExecution(
            workspace_id=workspace_id,
            endpoint_version_id=endpoint_version_id,
            status="queued",
            attempt_number=attempt_number,
            started_at=datetime.now(timezone.utc),
            request_metadata=request_metadata or {},
        )
        return self.add(execution, flush=flush)

    def mark_running(
        self,
        execution_id: uuid.UUID,
        *,
        started_at: datetime | None = None,
        flush: bool = True,
    ) -> APIExecution:
        execution = self._get_for_update(execution_id)
        self._require_status(execution, {"queued"}, "running")
        execution.status = "running"
        execution.started_at = started_at or datetime.now(timezone.utc)
        if flush:
            self.session.flush()
        return execution

    def mark_succeeded(
        self,
        execution_id: uuid.UUID,
        *,
        http_status: int | None = None,
        completed_at: datetime | None = None,
        flush: bool = True,
    ) -> APIExecution:
        execution = self._get_for_update(execution_id)
        self._require_status(execution, {"running"}, "succeeded")
        self._validate_http_status(http_status)
        self._finish(execution, "succeeded", completed_at=completed_at)
        execution.http_status = http_status
        execution.error_code = None
        execution.error_message = None
        if flush:
            self.session.flush()
        return execution

    def mark_failed(
        self,
        execution_id: uuid.UUID,
        *,
        error_code: str,
        error_message: str,
        http_status: int | None = None,
        completed_at: datetime | None = None,
        flush: bool = True,
    ) -> APIExecution:
        execution = self._get_for_update(execution_id)
        self._require_status(execution, {"queued", "running"}, "failed")
        self._validate_http_status(http_status)
        self._finish(execution, "failed", completed_at=completed_at)
        execution.error_code = error_code
        execution.error_message = error_message
        execution.http_status = http_status
        if flush:
            self.session.flush()
        return execution

    def mark_timeout(
        self,
        execution_id: uuid.UUID,
        *,
        error_message: str | None = None,
        completed_at: datetime | None = None,
        flush: bool = True,
    ) -> APIExecution:
        execution = self._get_for_update(execution_id)
        self._require_status(execution, {"queued", "running"}, "timeout")
        self._finish(execution, "timeout", completed_at=completed_at)
        execution.error_code = "TIMEOUT"
        execution.error_message = error_message
        if flush:
            self.session.flush()
        return execution

    def mark_cancelled(
        self,
        execution_id: uuid.UUID,
        *,
        completed_at: datetime | None = None,
        flush: bool = True,
    ) -> APIExecution:
        execution = self._get_for_update(execution_id)
        self._require_status(execution, {"queued", "running"}, "cancelled")
        self._finish(execution, "cancelled", completed_at=completed_at)
        if flush:
            self.session.flush()
        return execution

    def _get_for_update(self, execution_id: uuid.UUID) -> APIExecution:
        statement = (
            select(APIExecution)
            .where(APIExecution.id == execution_id)
            .with_for_update()
        )
        execution = self.session.scalars(statement).one_or_none()
        if execution is None:
            raise EntityNotFoundError(
                f"APIExecution {execution_id} was not found"
            )
        return execution

    @staticmethod
    def _require_status(
        execution: APIExecution,
        allowed: set[str],
        target: str,
    ) -> None:
        if execution.status not in allowed:
            raise InvalidStateTransitionError(
                f"Cannot change execution from '{execution.status}' to '{target}'"
            )

    @staticmethod
    def _finish(
        execution: APIExecution,
        status: str,
        *,
        completed_at: datetime | None,
    ) -> None:
        finished = completed_at or datetime.now(timezone.utc)
        started = execution.started_at

        # PostgreSQL returns timezone-aware values for these columns. Handling
        # naive values too keeps the method predictable in isolated unit tests.
        if started.tzinfo is None and finished.tzinfo is not None:
            finished = finished.replace(tzinfo=None)
        elif started.tzinfo is not None and finished.tzinfo is None:
            finished = finished.replace(tzinfo=started.tzinfo)

        if finished < started:
            raise ValueError("completed_at cannot be earlier than started_at")

        execution.status = status
        execution.completed_at = finished
        execution.duration_ms = int((finished - started).total_seconds() * 1000)

    @staticmethod
    def _validate_http_status(http_status: int | None) -> None:
        if http_status is not None and not 100 <= http_status <= 599:
            raise ValueError("http_status must be between 100 and 599")
