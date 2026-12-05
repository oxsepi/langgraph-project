from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from langgraph_project.application.api_execution_service import APIExecutionService
from langgraph_project.application.exceptions import (
    ApplicationServiceError,
    ParameterValidationError,
    ResourceNotActiveError,
    ResourceNotFoundError,
)
from langgraph_project.database.models.api_endpoint import APIEndpoint, APIParameter
from langgraph_project.database.models.api_field_mapping import APIFieldMapping
from langgraph_project.database.models.api_source import APISource
from langgraph_project.database.models.audit_event import AuditEvent
from langgraph_project.database.models.metric_definition import MetricDefinition
from langgraph_project.database.repositories.endpoint_repository import EndpointRepository
from langgraph_project.database.repositories.field_mapping_repository import FieldMappingRepository
from langgraph_project.processing.field_mapping import (
    DiscoveredJSONPath,
    FieldMappingError,
    apply_transformation,
    extract_json_paths,
    extract_value_by_path,
)
from langgraph_project.processing.rule_engine import (
    RuleDefinition,
    RuleEvaluationError,
    RuleEvaluator,
    Severity,
)
from langgraph_project.processing.unit_converter import UnitConversionError, UnitConverter

VALID_OPERATORS = {">", "<", ">=", "<=", "==", "!=", "between", "outside"}
VALID_SEVERITIES = {"INFO", "WARNING", "CRITICAL"}


class EndpointRuleError(ApplicationServiceError):
    """Raised when an endpoint rule configuration or dry-run evaluation is invalid."""


@dataclass(frozen=True, slots=True)
class EndpointRuleItem:
    rule_id: str
    mapping_id: uuid.UUID
    endpoint_id: uuid.UUID
    endpoint_version_id: uuid.UUID
    metric_definition_id: uuid.UUID
    metric_key: str
    name: str
    source_path: str
    operator: str
    threshold: Any
    severity: str
    message: str
    unit: str | None = None
    source_unit: str | None = None
    when_path: str | None = None
    when_equals: Any = None
    monitor_interval_seconds: int | None = None
    monitor_parameters: dict[str, Any] | None = None
    monitor_enabled: bool = False
    is_active: bool = True


@dataclass(frozen=True, slots=True)
class EndpointRuleTestResult:
    extracted_raw_value: Any
    evaluated_value: Any
    unit: str | None
    triggered: bool
    severity: str
    message: str | None = None
    error: str | None = None


def _slugify_metric_key(operation_key: str, source_path: str) -> str:
    raw = f"{operation_key}_{source_path}".lower()
    cleaned = re.sub(r"[^a-z0-9_]+", "_", raw).strip("_")
    return (cleaned or "endpoint_metric")[:100]


class EndpointRuleService:
    """Modular application service managing dynamic JSON-path deterministic rules per endpoint."""

    @staticmethod
    def list_endpoint_rules(
        session: Session,
        endpoint_id: uuid.UUID,
    ) -> list[EndpointRuleItem]:
        endpoint = session.scalars(select(APIEndpoint).where(APIEndpoint.id == endpoint_id)).first()
        if not endpoint:
            raise ResourceNotFoundError(f"Endpoint '{endpoint_id}' not found.")

        ep_repo = EndpointRepository(session)
        active_version = ep_repo.get_active_version(endpoint.id)
        if not active_version:
            return []

        mapping_repo = FieldMappingRepository(session)
        pairs = mapping_repo.list_by_endpoint_version(active_version.id, active_only=True)

        items: list[EndpointRuleItem] = []
        for mapping, metric in pairs:
            parsed_rules = RuleEvaluator.parse_rules_from_metric(metric)
            source_unit = (
                mapping.transform_config.get("source_unit")
                if isinstance(mapping.transform_config, dict)
                else None
            )
            for rule in parsed_rules:
                items.append(
                    EndpointRuleItem(
                        rule_id=rule.rule_id,
                        mapping_id=mapping.id,
                        endpoint_id=endpoint.id,
                        endpoint_version_id=active_version.id,
                        metric_definition_id=metric.id,
                        metric_key=metric.key,
                        name=metric.name,
                        source_path=mapping.source_path,
                        operator=rule.operator,
                        threshold=rule.threshold,
                        severity=rule.severity,
                        message=rule.message,
                        unit=metric.unit,
                        source_unit=str(source_unit) if source_unit else None,
                        when_path=rule.when_path,
                        when_equals=rule.when_equals,
                        monitor_interval_seconds=rule.monitor_interval_seconds,
                        monitor_parameters=rule.monitor_parameters,
                        monitor_enabled=rule.monitor_enabled,
                        is_active=mapping.is_active and metric.is_active,
                    )
                )
        return items

    @staticmethod
    def create_endpoint_rule(
        session: Session,
        endpoint_id: uuid.UUID,
        *,
        source_path: str,
        operator: str,
        threshold: Any,
        severity: str,
        message: str,
        name: str | None = None,
        metric_key: str | None = None,
        unit: str | None = None,
        source_unit: str | None = None,
        when_path: str | None = None,
        when_equals: Any = None,
        monitor_interval_seconds: int | None = None,
        monitor_parameters: dict[str, Any] | None = None,
        monitor_enabled: bool | None = None,
    ) -> EndpointRuleItem:
        clean_path = source_path.strip()
        if not clean_path:
            raise EndpointRuleError("source_path must not be empty.")

        clean_op = operator.strip().lower()
        if clean_op not in VALID_OPERATORS:
            raise EndpointRuleError(f"Unsupported operator '{operator}'. Allowed: {sorted(VALID_OPERATORS)}.")

        if clean_op in ("between", "outside"):
            if not isinstance(threshold, list) or len(threshold) != 2:
                raise EndpointRuleError(f"Operator '{clean_op}' requires threshold as a 2-item list [min, max].")

        clean_sev = severity.strip().upper()
        if clean_sev not in VALID_SEVERITIES:
            raise EndpointRuleError(f"Invalid severity '{severity}'. Allowed: {sorted(VALID_SEVERITIES)}.")

        clean_unit = unit.strip() if unit and unit.strip() else None
        clean_source_unit = source_unit.strip() if source_unit and source_unit.strip() else None
        if clean_source_unit and clean_unit:
            try:
                UnitConverter.convert(1.0, clean_source_unit, clean_unit)
            except UnitConversionError as exc:
                raise EndpointRuleError(f"Incompatible unit conversion: {exc}") from exc

        endpoint = session.scalars(select(APIEndpoint).where(APIEndpoint.id == endpoint_id)).first()
        if not endpoint:
            raise ResourceNotFoundError(f"Endpoint '{endpoint_id}' not found.")

        source = session.scalars(select(APISource).where(APISource.id == endpoint.api_source_id)).first()
        if not source:
            raise ResourceNotFoundError(f"Parent API source for endpoint '{endpoint_id}' not found.")

        ep_repo = EndpointRepository(session)
        active_version = ep_repo.get_active_version(endpoint.id)
        if not active_version:
            raise EndpointRuleError(f"Endpoint '{endpoint.operation_key}' has no active version.")

        resolved_metric_key = (
            metric_key.strip()[:100]
            if metric_key and metric_key.strip()
            else _slugify_metric_key(endpoint.operation_key, clean_path)
        )
        resolved_name = (
            name.strip()[:150]
            if name and name.strip()
            else f"{endpoint.name} ({clean_path})"[:150]
        )

        clean_when_path = when_path.strip() if when_path and when_path.strip() else None
        clean_when_equals = when_equals if clean_when_path else None
        clean_interval = (
            max(10, int(monitor_interval_seconds))
            if monitor_interval_seconds is not None and int(monitor_interval_seconds) > 0
            else None
        )
        clean_monitor_params = dict(monitor_parameters) if isinstance(monitor_parameters, dict) and monitor_parameters else None
        clean_monitor_enabled = (
            bool(monitor_enabled)
            if monitor_enabled is not None
            else (clean_interval is not None)
        )

        new_rule_entry: dict[str, Any] = {
            "id": f"{resolved_metric_key}_{uuid.uuid4().hex[:6]}",
            "operator": clean_op,
            "threshold": threshold,
            "severity": clean_sev,
            "message": message.strip() or f"Rule triggered on {clean_path}",
        }
        if clean_when_path:
            new_rule_entry["when_path"] = clean_when_path
            new_rule_entry["when_equals"] = clean_when_equals
        if clean_interval is not None:
            new_rule_entry["monitor_interval_seconds"] = clean_interval
            new_rule_entry["monitor_enabled"] = clean_monitor_enabled
            if clean_monitor_params:
                new_rule_entry["monitor_parameters"] = clean_monitor_params

        existing_metric = session.scalars(
            select(MetricDefinition).where(
                MetricDefinition.workspace_id == source.workspace_id,
                MetricDefinition.key == resolved_metric_key,
            )
        ).first()

        if existing_metric:
            meta = dict(existing_metric.metadata_json or {})
            rules_list = list(meta.get("rules", []))
            rules_list.append(new_rule_entry)
            meta["rules"] = rules_list
            existing_metric.metadata_json = meta
            if clean_unit:
                existing_metric.unit = clean_unit
            existing_metric.is_active = True
            metric = existing_metric
        else:
            metric = MetricDefinition(
                id=uuid.uuid4(),
                workspace_id=source.workspace_id,
                key=resolved_metric_key,
                name=resolved_name,
                data_type="number" if isinstance(threshold, (int, float, list)) else "string",
                unit=clean_unit,
                metadata_json={"rules": [new_rule_entry]},
                is_active=True,
            )
            session.add(metric)
            session.flush()

        transform_cfg: dict[str, Any] = {}
        if clean_source_unit:
            transform_cfg["source_unit"] = clean_source_unit

        existing_mapping = session.scalars(
            select(APIFieldMapping).where(
                APIFieldMapping.endpoint_version_id == active_version.id,
                APIFieldMapping.source_path == clean_path,
                APIFieldMapping.metric_definition_id == metric.id,
            )
        ).first()

        if existing_mapping:
            if transform_cfg:
                existing_mapping.transform_config = {**(existing_mapping.transform_config or {}), **transform_cfg}
            existing_mapping.is_active = True
            mapping = existing_mapping
        else:
            mapping = APIFieldMapping(
                id=uuid.uuid4(),
                endpoint_version_id=active_version.id,
                metric_definition_id=metric.id,
                source_path=clean_path,
                description=f"Dynamic rule extraction for {clean_path}",
                transform_config=transform_cfg,
                is_required=False,
                is_active=True,
            )
            session.add(mapping)
            session.flush()

        session.add(
            AuditEvent(
                id=uuid.uuid4(),
                workspace_id=source.workspace_id,
                actor_type="user",
                event_category="safety_rules",
                severity="INFO",
                action="create_endpoint_rule",
                details={
                    "endpoint_id": str(endpoint.id),
                    "operation_key": endpoint.operation_key,
                    "mapping_id": str(mapping.id),
                    "source_path": clean_path,
                    "metric_key": metric.key,
                    "operator": clean_op,
                    "threshold": threshold,
                    "severity": clean_sev,
                },
            )
        )
        session.commit()

        return EndpointRuleItem(
            rule_id=new_rule_entry["id"],
            mapping_id=mapping.id,
            endpoint_id=endpoint.id,
            endpoint_version_id=active_version.id,
            metric_definition_id=metric.id,
            metric_key=metric.key,
            name=metric.name,
            source_path=mapping.source_path,
            operator=clean_op,
            threshold=threshold,
            severity=clean_sev,
            message=new_rule_entry["message"],
            unit=metric.unit,
            source_unit=clean_source_unit,
            when_path=clean_when_path,
            when_equals=clean_when_equals,
            monitor_interval_seconds=clean_interval,
            monitor_parameters=clean_monitor_params,
            monitor_enabled=clean_monitor_enabled,
            is_active=True,
        )

    @staticmethod
    def delete_endpoint_rule(
        session: Session,
        endpoint_id: uuid.UUID,
        mapping_id: uuid.UUID,
    ) -> dict[str, str]:
        endpoint = session.scalars(select(APIEndpoint).where(APIEndpoint.id == endpoint_id)).first()
        if not endpoint:
            raise ResourceNotFoundError(f"Endpoint '{endpoint_id}' not found.")

        mapping_repo = FieldMappingRepository(session)
        pair = mapping_repo.get_with_metric(mapping_id)
        if not pair:
            raise ResourceNotFoundError(f"Field mapping '{mapping_id}' not found.")

        mapping, metric = pair
        source_path = mapping.source_path
        session.delete(mapping)

        # Deactivate metric if no other active mappings reference it
        remaining = session.scalars(
            select(APIFieldMapping).where(
                APIFieldMapping.metric_definition_id == metric.id,
                APIFieldMapping.id != mapping_id,
            )
        ).first()
        if not remaining:
            metric.is_active = False

        source = session.scalars(select(APISource).where(APISource.id == endpoint.api_source_id)).first()
        session.add(
            AuditEvent(
                id=uuid.uuid4(),
                workspace_id=source.workspace_id if source else None,
                actor_type="user",
                event_category="safety_rules",
                severity="WARNING",
                action="delete_endpoint_rule",
                details={
                    "endpoint_id": str(endpoint_id),
                    "mapping_id": str(mapping_id),
                    "source_path": source_path,
                    "metric_key": metric.key,
                },
            )
        )
        session.commit()
        return {"status": "deleted", "mapping_id": str(mapping_id), "source_path": source_path}

    @staticmethod
    def delete_rule_by_id(
        session: Session,
        metric_key: str,
        rule_id: str,
    ) -> dict[str, str]:
        """Remove a single rule entry by metric_key + rule_id (and deactivate metric if no rules remain)."""
        metrics = session.scalars(
            select(MetricDefinition).where(MetricDefinition.key == metric_key)
        ).all()

        removed = False
        workspace_id: uuid.UUID | None = None
        for metric in metrics:
            meta = dict(metric.metadata_json or {})
            rules_list = list(meta.get("rules", []))
            filtered = [r for r in rules_list if str(r.get("id")) != rule_id]
            if len(filtered) != len(rules_list):
                removed = True
                workspace_id = metric.workspace_id
                meta["rules"] = filtered
                metric.metadata_json = meta
                if not filtered:
                    metric.is_active = False
                    mappings = session.scalars(
                        select(APIFieldMapping).where(APIFieldMapping.metric_definition_id == metric.id)
                    ).all()
                    for mp in mappings:
                        mp.is_active = False

        if not removed:
            raise ResourceNotFoundError(f"Rule '{rule_id}' on metric '{metric_key}' not found.")

        session.add(
            AuditEvent(
                id=uuid.uuid4(),
                workspace_id=workspace_id,
                actor_type="user",
                event_category="safety_rules",
                severity="WARNING",
                action="delete_safety_rule",
                details={"metric_key": metric_key, "rule_id": rule_id},
            )
        )
        session.commit()
        return {"status": "deleted", "metric_key": metric_key, "rule_id": rule_id}

    @staticmethod
    def test_endpoint_rule(
        *,
        sample_payload: Any,
        source_path: str,
        operator: str,
        threshold: Any,
        severity: str = "WARNING",
        message: str = "Rule condition triggered.",
        unit: str | None = None,
        source_unit: str | None = None,
        when_path: str | None = None,
        when_equals: Any = None,
    ) -> EndpointRuleTestResult:
        """Dry-run extraction, optional when-filter, unit conversion, and rule evaluation."""
        clean_path = source_path.strip()
        if not clean_path:
            return EndpointRuleTestResult(
                extracted_raw_value=None,
                evaluated_value=None,
                unit=unit,
                triggered=False,
                severity=severity,
                error="source_path is empty.",
            )

        data_layer = sample_payload.get("data") if isinstance(sample_payload, dict) else None

        # Check optional when_path == when_equals filter first
        clean_when_path = when_path.strip() if when_path and when_path.strip() else None
        if clean_when_path:
            when_obs = extract_value_by_path(sample_payload, clean_when_path)
            if when_obs is None and isinstance(data_layer, (dict, list)) and not clean_when_path.startswith("data."):
                when_obs = extract_value_by_path(data_layer, clean_when_path)
            matched = (
                when_obs is not None
                and (
                    (isinstance(when_obs, str) and isinstance(when_equals, str) and when_obs.strip().lower() == when_equals.strip().lower())
                    or when_obs == when_equals
                )
            )
            if not matched:
                return EndpointRuleTestResult(
                    extracted_raw_value=when_obs,
                    evaluated_value=when_obs,
                    unit=unit,
                    triggered=False,
                    severity=severity,
                    message=f"Skipped: filter '{clean_when_path} == {when_equals}' did not match observed '{when_obs}'.",
                )

        raw_val = extract_value_by_path(sample_payload, clean_path)
        if raw_val is None and isinstance(sample_payload, dict) and isinstance(sample_payload.get("data"), (dict, list)):
            if not clean_path.startswith("data."):
                raw_val = extract_value_by_path(sample_payload["data"], clean_path)

        if raw_val is None:
            return EndpointRuleTestResult(
                extracted_raw_value=None,
                evaluated_value=None,
                unit=unit,
                triggered=False,
                severity=severity,
                error=f"Path '{clean_path}' did not match any value in the sample payload.",
            )

        eval_val = apply_transformation(raw_val, None)
        clean_unit = unit.strip() if unit and unit.strip() else None
        clean_src_unit = source_unit.strip() if source_unit and source_unit.strip() else None

        if clean_src_unit and clean_unit and isinstance(eval_val, (int, float)) and not isinstance(eval_val, bool):
            try:
                eval_val = UnitConverter.convert(eval_val, clean_src_unit, clean_unit, round_digits=4)
            except UnitConversionError as exc:
                return EndpointRuleTestResult(
                    extracted_raw_value=raw_val,
                    evaluated_value=raw_val,
                    unit=clean_unit,
                    triggered=False,
                    severity=severity,
                    error=str(exc),
                )

        sev: Severity = severity.strip().upper() if severity.strip().upper() in VALID_SEVERITIES else "WARNING"  # type: ignore[assignment]
        rule_def = RuleDefinition(
            rule_id="dry_run_preview",
            operator=operator.strip().lower(),
            threshold=threshold,
            severity=sev,
            message=message,
        )
        try:
            res = RuleEvaluator.evaluate("dry_run", eval_val, [rule_def])
        except (RuleEvaluationError, FieldMappingError) as exc:
            return EndpointRuleTestResult(
                extracted_raw_value=raw_val,
                evaluated_value=eval_val,
                unit=clean_unit,
                triggered=False,
                severity=sev,
                error=str(exc),
            )

        return EndpointRuleTestResult(
            extracted_raw_value=raw_val,
            evaluated_value=eval_val,
            unit=clean_unit,
            triggered=res.has_violation,
            severity=sev,
            message=res.alerts[0].message if res.alerts else None,
        )

    @staticmethod
    def list_endpoint_parameters(
        session: Session,
        endpoint_id: uuid.UUID,
    ) -> list[APIParameter]:
        """Return active version parameters for an endpoint so UI can prompt for live probe values."""
        endpoint = session.scalars(select(APIEndpoint).where(APIEndpoint.id == endpoint_id)).first()
        if not endpoint:
            raise ResourceNotFoundError(f"Endpoint '{endpoint_id}' not found.")

        ep_repo = EndpointRepository(session)
        active_version = ep_repo.get_active_version(endpoint.id)
        if not active_version:
            return []
        return list(ep_repo.list_parameters(active_version.id))

    @staticmethod
    def discover_endpoint_paths(
        session: Session,
        endpoint_id: uuid.UUID,
        execution_service: APIExecutionService,
        *,
        parameters: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> tuple[Any, list[DiscoveredJSONPath], str | None]:
        """Execute a live probe call against an endpoint and extract all discoverable JSON leaf paths."""
        endpoint = session.scalars(select(APIEndpoint).where(APIEndpoint.id == endpoint_id)).first()
        if not endpoint:
            raise ResourceNotFoundError(f"Endpoint '{endpoint_id}' not found.")

        source = session.scalars(select(APISource).where(APISource.id == endpoint.api_source_id)).first()
        if not source:
            raise ResourceNotFoundError(f"Parent API source for endpoint '{endpoint_id}' not found.")

        try:
            result = execution_service.execute(
                workspace_id=source.workspace_id,
                endpoint_id=endpoint.id,
                parameters=parameters or {},
                json_body=json_body,
            )
        except (ParameterValidationError, ResourceNotActiveError, ApplicationServiceError) as exc:
            return None, [], str(exc)

        if result.status != "succeeded":
            err = result.error_message or f"Probe failed with status '{result.status}'."
            return result.data, [], err

        paths = extract_json_paths(result.data)
        return result.data, paths, None
