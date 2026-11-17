import uuid
from datetime import datetime, timezone
import pytest
from sqlalchemy import inspect

from langgraph_project.database.models.agent_run import AgentRun, AgentRunStep
from langgraph_project.database.models.audit_event import AuditEvent
from langgraph_project.database.models.api_execution import APIExecution


def test_agent_run_model_attributes_and_defaults():
    run_id = uuid.uuid4()
    ws_id = uuid.uuid4()
    user_id = uuid.uuid4()

    run = AgentRun(
        id=run_id,
        workspace_id=ws_id,
        user_id=user_id,
        prompt="Find coordinates and weather of Ilam",
        status="running",
        total_steps=3,
        latency_ms=1240.5,
        token_usage={"prompt_tokens": 120, "completion_tokens": 85, "total_tokens": 205},
        final_response="Coordinates and weather retrieved.",
    )

    assert run.id == run_id
    assert run.workspace_id == ws_id
    assert run.user_id == user_id
    assert run.prompt == "Find coordinates and weather of Ilam"
    assert run.status == "running"
    assert run.total_steps == 3
    assert run.latency_ms == 1240.5
    assert run.token_usage["total_tokens"] == 205
    assert run.final_response == "Coordinates and weather retrieved."
    assert run.__tablename__ == "agent_runs"


def test_agent_run_table_constraints_and_indexes():
    table = AgentRun.__table__
    constraint_names = {c.name for c in table.constraints}
    index_names = {ix.name for ix in table.indexes}

    assert "ck_agent_runs_valid_agent_run_status" in constraint_names
    assert "ck_agent_runs_nonnegative_agent_run_latency" in constraint_names
    assert "ck_agent_runs_valid_agent_run_time" in constraint_names

    assert "ix_agent_runs_workspace_started" in index_names
    assert "ix_agent_runs_workspace_status" in index_names
    assert "ix_agent_runs_user_started" in index_names


def test_agent_run_step_model_and_constraints():
    step_id = uuid.uuid4()
    run_id = uuid.uuid4()

    step = AgentRunStep(
        id=step_id,
        agent_run_id=run_id,
        step_index=1,
        node_name="tools",
        step_type="tool_call",
        tool_name="search_city_coordinates",
        tool_args={"name": "Ilam"},
        tool_output={"latitude": 33.63, "longitude": 46.42},
        alerts=[],
        has_critical_violation=False,
        latency_ms=310.2,
    )

    assert step.id == step_id
    assert step.agent_run_id == run_id
    assert step.step_index == 1
    assert step.node_name == "tools"
    assert step.tool_name == "search_city_coordinates"
    assert step.has_critical_violation is False
    assert step.latency_ms == 310.2

    table = AgentRunStep.__table__
    constraint_names = {c.name for c in table.constraints}
    index_names = {ix.name for ix in table.indexes}

    assert "uq_agent_run_step_index" in constraint_names
    assert "ck_agent_run_steps_positive_step_index" in constraint_names
    assert "ck_agent_run_steps_nonnegative_step_latency" in constraint_names
    assert "ix_agent_run_steps_run_step" in index_names
    assert "ix_agent_run_steps_node_name" in index_names


def test_audit_event_model_and_constraints():
    event_id = uuid.uuid4()
    ws_id = uuid.uuid4()

    event = AuditEvent(
        id=event_id,
        workspace_id=ws_id,
        actor_type="agent",
        event_category="GUARD_BLOCK",
        severity="CRITICAL",
        action="HYDRAULIC_PRESSURE_THRESHOLD_BREACHED",
        details={"pressure_psi": 5200, "threshold_psi": 5000, "blocked": True},
        ip_address="10.0.0.42",
    )

    assert event.id == event_id
    assert event.workspace_id == ws_id
    assert event.actor_type == "agent"
    assert event.event_category == "GUARD_BLOCK"
    assert event.severity == "CRITICAL"
    assert event.action == "HYDRAULIC_PRESSURE_THRESHOLD_BREACHED"
    assert event.details["pressure_psi"] == 5200
    assert event.ip_address == "10.0.0.42"

    table = AuditEvent.__table__
    constraint_names = {c.name for c in table.constraints}
    index_names = {ix.name for ix in table.indexes}

    assert "ck_audit_events_valid_audit_severity" in constraint_names
    assert "ck_audit_events_valid_audit_actor_type" in constraint_names
    assert "ix_audit_events_workspace_created" in index_names
    assert "ix_audit_events_severity" in index_names
    assert "ix_audit_events_category" in index_names
    assert "ix_audit_events_actor" in index_names


def test_api_execution_agent_run_relationship():
    exec_id = uuid.uuid4()
    run_id = uuid.uuid4()
    ws_id = uuid.uuid4()
    ep_ver_id = uuid.uuid4()

    execution = APIExecution(
        id=exec_id,
        workspace_id=ws_id,
        endpoint_version_id=ep_ver_id,
        agent_run_id=run_id,
        status="succeeded",
        attempt_number=1,
    )

    assert execution.id == exec_id
    assert execution.agent_run_id == run_id

    table = APIExecution.__table__
    index_names = {ix.name for ix in table.indexes}
    assert "ix_api_executions_agent_run" in index_names
