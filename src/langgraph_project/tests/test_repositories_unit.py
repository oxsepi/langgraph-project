from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock
import uuid

import pytest

from langgraph_project.database.models.api_execution import APIExecution
from langgraph_project.database.repositories.base import (
    BaseRepository,
    InvalidStateTransitionError,
)
from langgraph_project.database.repositories.execution_repository import (
    ExecutionRepository,
)


class ExampleModel:
    __tablename__ = "examples"

    def __init__(self, id=None, name=None):
        self.id = id
        self.name = name


class ExampleRepository(BaseRepository):
    pass


def test_base_repository_add_does_not_commit_or_close_session():
    session = MagicMock()
    entity = ExampleModel(name="sample")
    repository = ExampleRepository(session, ExampleModel)

    returned = repository.add(entity)

    assert returned is entity
    session.add.assert_called_once_with(entity)
    session.commit.assert_not_called()
    session.close.assert_not_called()
    session.flush.assert_not_called()


def test_base_repository_create_can_flush_without_committing():
    session = MagicMock()
    repository = ExampleRepository(session, ExampleModel)

    entity = repository.create(name="sample", flush=True)

    assert entity.name == "sample"
    session.add.assert_called_once_with(entity)
    session.flush.assert_called_once()
    session.commit.assert_not_called()


def test_base_repository_update_rejects_unknown_fields():
    session = MagicMock()
    repository = BaseRepository(session, APIExecution)
    entity = APIExecution(
        workspace_id=uuid.uuid4(),
        endpoint_version_id=uuid.uuid4(),
        status="queued",
        attempt_number=1,
        request_metadata={},
    )

    with pytest.raises(ValueError, match="Unknown mapped fields"):
        repository.update(entity, {"not_a_column": "value"})


def test_base_repository_update_rejects_primary_key_changes():
    session = MagicMock()
    repository = BaseRepository(session, APIExecution)
    entity = APIExecution(
        workspace_id=uuid.uuid4(),
        endpoint_version_id=uuid.uuid4(),
        status="queued",
        attempt_number=1,
        request_metadata={},
    )

    with pytest.raises(ValueError, match="Primary-key fields"):
        repository.update(entity, {"id": uuid.uuid4()})


def test_execution_repository_create_starts_in_queued_state():
    session = MagicMock()
    repository = ExecutionRepository(session)

    execution = repository.create_execution(
        workspace_id=uuid.uuid4(),
        endpoint_version_id=uuid.uuid4(),
        request_metadata={"source": "unit-test"},
    )

    assert isinstance(execution, APIExecution)
    assert execution.status == "queued"
    assert execution.attempt_number == 1
    assert execution.request_metadata == {"source": "unit-test"}
    assert execution.started_at.tzinfo is not None
    session.add.assert_called_once_with(execution)
    session.flush.assert_called_once()
    session.commit.assert_not_called()


def test_execution_repository_mark_succeeded_calculates_duration():
    session = MagicMock()
    repository = ExecutionRepository(session)
    started = datetime(2026, 1, 1, tzinfo=timezone.utc)
    finished = started + timedelta(milliseconds=1250)
    execution = SimpleNamespace(
        id=uuid.uuid4(),
        status="running",
        started_at=started,
        completed_at=None,
        duration_ms=None,
        http_status=None,
        error_code="OLD",
        error_message="old error",
    )
    session.scalars.return_value.one_or_none.return_value = execution

    result = repository.mark_succeeded(
        execution.id,
        http_status=200,
        completed_at=finished,
    )

    assert result is execution
    assert execution.status == "succeeded"
    assert execution.completed_at == finished
    assert execution.duration_ms == 1250
    assert execution.http_status == 200
    assert execution.error_code is None
    assert execution.error_message is None
    session.flush.assert_called_once()


def test_execution_repository_rejects_invalid_transition():
    session = MagicMock()
    repository = ExecutionRepository(session)
    execution = SimpleNamespace(
        id=uuid.uuid4(),
        status="succeeded",
        started_at=datetime.now(timezone.utc),
    )
    session.scalars.return_value.one_or_none.return_value = execution

    with pytest.raises(InvalidStateTransitionError):
        repository.mark_running(execution.id)

    session.flush.assert_not_called()


def test_execution_repository_rejects_invalid_http_status():
    session = MagicMock()
    repository = ExecutionRepository(session)
    execution = SimpleNamespace(
        id=uuid.uuid4(),
        status="running",
        started_at=datetime.now(timezone.utc),
    )
    session.scalars.return_value.one_or_none.return_value = execution

    with pytest.raises(ValueError, match="http_status"):
        repository.mark_succeeded(execution.id, http_status=99)

    session.flush.assert_not_called()


def test_endpoint_repository_lists_parameters_for_version():
    from langgraph_project.database.repositories.endpoint_repository import EndpointRepository

    session = MagicMock()
    expected = [object(), object()]
    session.scalars.return_value.all.return_value = expected
    repository = EndpointRepository(session)
    version_id = uuid.uuid4()

    result = repository.list_parameters(version_id)

    assert result == expected
    statement = session.scalars.call_args.args[0]
    assert "api_parameters.endpoint_version_id" in str(statement)

def test_endpoint_repository_lists_available_endpoints_for_workspace():
    from langgraph_project.database.repositories.endpoint_repository import EndpointRepository

    session = MagicMock()
    expected_endpoints = [object(), object()]
    session.scalars.return_value.all.return_value = expected_endpoints
    repository = EndpointRepository(session)
    workspace_id = uuid.uuid4()

    result = repository.list_available_by_workspace(workspace_id)

    assert result == expected_endpoints
    statement = session.scalars.call_args.args[0]
    compiled_query = str(statement)
    assert "api_endpoints.api_source_id = api_sources.id" in compiled_query
    assert "api_sources.workspace_id =" in compiled_query    
