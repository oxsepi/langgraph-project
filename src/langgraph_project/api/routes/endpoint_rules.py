from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from langgraph_project.api.deps.auth import (
    ADMIN_ROLES,
    ALL_ROLES,
    ensure_endpoint_access,
    get_current_user,
)
from langgraph_project.api.routes.agent import get_db_session, get_execution_service
from langgraph_project.database.models.user import User
from langgraph_project.api.schemas import (
    DiscoveredPathItem,
    EndpointDiscoverPathsRequest,
    EndpointDiscoverPathsResponse,
    EndpointParameterItemResponse,
    EndpointRuleCreateRequest,
    EndpointRuleItemResponse,
    EndpointRuleTestRequest,
    EndpointRuleTestResponse,
)
from langgraph_project.application.api_execution_service import APIExecutionService
from langgraph_project.application.endpoint_rule_service import (
    EndpointRuleError,
    EndpointRuleService,
)
from langgraph_project.application.exceptions import ResourceNotFoundError

router = APIRouter(tags=["Endpoint Rules"])


@router.get(
    "/endpoints/{endpoint_id}/rules",
    response_model=list[EndpointRuleItemResponse],
)
def list_endpoint_rules(
    endpoint_id: uuid.UUID,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> list[EndpointRuleItemResponse]:
    """List all dynamic JSON-path deterministic rules bound to an endpoint."""
    ensure_endpoint_access(session, current_user, endpoint_id, allowed_roles=ALL_ROLES)
    try:
        items = EndpointRuleService.list_endpoint_rules(session, endpoint_id)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return [
        EndpointRuleItemResponse(
            rule_id=item.rule_id,
            mapping_id=item.mapping_id,
            endpoint_id=item.endpoint_id,
            endpoint_version_id=item.endpoint_version_id,
            metric_definition_id=item.metric_definition_id,
            metric_key=item.metric_key,
            name=item.name,
            source_path=item.source_path,
            operator=item.operator,
            threshold=item.threshold,
            severity=item.severity,
            message=item.message,
            unit=item.unit,
            source_unit=item.source_unit,
            when_path=item.when_path,
            when_equals=item.when_equals,
            monitor_interval_seconds=item.monitor_interval_seconds,
            monitor_parameters=item.monitor_parameters,
            monitor_enabled=item.monitor_enabled,
            is_active=item.is_active,
        )
        for item in items
    ]


@router.post(
    "/endpoints/{endpoint_id}/rules",
    response_model=EndpointRuleItemResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_endpoint_rule(
    endpoint_id: uuid.UUID,
    payload: EndpointRuleCreateRequest,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> EndpointRuleItemResponse:
    """Create a dynamic JSON-path deterministic rule bound to an endpoint's active version."""
    ensure_endpoint_access(session, current_user, endpoint_id, allowed_roles=ADMIN_ROLES)
    try:
        item = EndpointRuleService.create_endpoint_rule(
            session=session,
            endpoint_id=endpoint_id,
            source_path=payload.source_path,
            operator=payload.operator,
            threshold=payload.threshold,
            severity=payload.severity,
            message=payload.message,
            name=payload.name,
            metric_key=payload.metric_key,
            unit=payload.unit,
            source_unit=payload.source_unit,
            when_path=payload.when_path,
            when_equals=payload.when_equals,
            monitor_interval_seconds=payload.monitor_interval_seconds,
            monitor_parameters=payload.monitor_parameters,
            monitor_enabled=payload.monitor_enabled,
        )
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except EndpointRuleError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return EndpointRuleItemResponse(
        rule_id=item.rule_id,
        mapping_id=item.mapping_id,
        endpoint_id=item.endpoint_id,
        endpoint_version_id=item.endpoint_version_id,
        metric_definition_id=item.metric_definition_id,
        metric_key=item.metric_key,
        name=item.name,
        source_path=item.source_path,
        operator=item.operator,
        threshold=item.threshold,
        severity=item.severity,
        message=item.message,
        unit=item.unit,
        source_unit=item.source_unit,
        when_path=item.when_path,
        when_equals=item.when_equals,
        monitor_interval_seconds=item.monitor_interval_seconds,
        monitor_parameters=item.monitor_parameters,
        monitor_enabled=item.monitor_enabled,
        is_active=item.is_active,
    )


@router.delete(
    "/endpoints/{endpoint_id}/rules/{mapping_id}",
    status_code=status.HTTP_200_OK,
)
def delete_endpoint_rule(
    endpoint_id: uuid.UUID,
    mapping_id: uuid.UUID,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    """Delete an endpoint-bound dynamic field mapping rule."""
    ensure_endpoint_access(session, current_user, endpoint_id, allowed_roles=ADMIN_ROLES)
    try:
        return EndpointRuleService.delete_endpoint_rule(session, endpoint_id, mapping_id)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post(
    "/endpoints/{endpoint_id}/rules/test",
    response_model=EndpointRuleTestResponse,
)
def test_endpoint_rule(
    endpoint_id: uuid.UUID,
    payload: EndpointRuleTestRequest,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> EndpointRuleTestResponse:
    """Dry-run a JSON path extraction, unit conversion, and rule condition against a sample payload."""
    ensure_endpoint_access(session, current_user, endpoint_id, allowed_roles=ALL_ROLES)
    res = EndpointRuleService.test_endpoint_rule(
        sample_payload=payload.sample_payload,
        source_path=payload.source_path,
        operator=payload.operator,
        threshold=payload.threshold,
        severity=payload.severity,
        message=payload.message,
        unit=payload.unit,
        source_unit=payload.source_unit,
        when_path=payload.when_path,
        when_equals=payload.when_equals,
    )
    return EndpointRuleTestResponse(
        extracted_raw_value=res.extracted_raw_value,
        evaluated_value=res.evaluated_value,
        unit=res.unit,
        triggered=res.triggered,
        severity=res.severity,
        message=res.message,
        error=res.error,
    )


@router.get(
    "/endpoints/{endpoint_id}/parameters",
    response_model=list[EndpointParameterItemResponse],
)
def list_endpoint_parameters(
    endpoint_id: uuid.UUID,
    session: Session = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> list[EndpointParameterItemResponse]:
    """List active version parameters for an endpoint."""
    ensure_endpoint_access(session, current_user, endpoint_id, allowed_roles=ALL_ROLES)
    try:
        params = EndpointRuleService.list_endpoint_parameters(session, endpoint_id)
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return [
        EndpointParameterItemResponse(
            name=p.name,
            location=p.location,
            data_type=p.data_type,
            is_required=p.is_required,
            default_value=p.default_value,
            description=p.description,
        )
        for p in params
    ]


@router.post(
    "/endpoints/{endpoint_id}/discover-paths",
    response_model=EndpointDiscoverPathsResponse,
)
def discover_endpoint_paths(
    endpoint_id: uuid.UUID,
    payload: EndpointDiscoverPathsRequest,
    session: Session = Depends(get_db_session),
    execution_service: APIExecutionService = Depends(get_execution_service),
    current_user: User = Depends(get_current_user),
) -> EndpointDiscoverPathsResponse:
    """Execute a live probe call against an endpoint and return all discoverable JSON paths."""
    ensure_endpoint_access(session, current_user, endpoint_id, allowed_roles=ALL_ROLES)
    try:
        sample_payload, paths, err = EndpointRuleService.discover_endpoint_paths(
            session=session,
            endpoint_id=endpoint_id,
            execution_service=execution_service,
            parameters=payload.parameters,
            json_body=payload.json_body,
        )
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return EndpointDiscoverPathsResponse(
        sample_payload=sample_payload,
        paths=[
            DiscoveredPathItem(
                path=p.path,
                value_type=p.value_type,
                sample_value=p.sample_value,
            )
            for p in paths
        ],
        error=err,
    )
