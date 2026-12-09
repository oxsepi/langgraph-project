from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
import logging
import threading
import time
from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from langgraph_project.application.api_execution_service import APIExecutionService
from langgraph_project.application.exceptions import ApplicationServiceError, ResourceNotFoundError
from langgraph_project.database.connection import session_scope
from langgraph_project.database.models.api_endpoint import APIEndpoint, APIEndpointVersion
from langgraph_project.database.models.api_field_mapping import APIFieldMapping
from langgraph_project.database.models.api_source import APISource
from langgraph_project.database.models.audit_event import AuditEvent
from langgraph_project.database.models.metric_definition import MetricDefinition
from langgraph_project.database.repositories.measurement_repository import MeasurementRepository
from langgraph_project.processing.guard_pipeline import DataGuardPipeline
from langgraph_project.processing.rule_engine import RuleEvaluator

logger = logging.getLogger(__name__)

MIN_MONITOR_INTERVAL_SECONDS = 10


class RuleMonitorService:
    """Modular background scheduler that polls endpoints on user-defined intervals and evaluates deterministic rules."""

    def __init__(self, execution_service: APIExecutionService | None = None) -> None:
        self._execution_service = execution_service or APIExecutionService()
        self._lock = threading.Lock()
        self._rule_state: dict[str, dict[str, Any]] = {}
        self._recent_alerts: deque[dict[str, Any]] = deque(maxlen=50)
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    @staticmethod
    def _state_key(metric_key: str, rule_id: str) -> str:
        return f"{metric_key}::{rule_id}"

    def start(self, tick_seconds: float = 5.0) -> None:
        """Start the background monitoring loop in a daemon thread."""
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()

        def _loop() -> None:
            while not self._stop_event.is_set():
                try:
                    with session_scope() as session:
                        self.run_due_checks(session)
                except Exception as exc:
                    logger.debug("Monitor tick skipped: %s", exc)
                self._stop_event.wait(tick_seconds)

        self._thread = threading.Thread(target=_loop, name="rule-monitor-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Gracefully stop the background monitoring thread."""
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _load_monitored_entries(
        self,
        session: Session,
    ) -> list[tuple[APISource, APIEndpoint, APIFieldMapping, MetricDefinition]]:
        stmt = (
            select(APISource, APIEndpoint, APIFieldMapping, MetricDefinition)
            .join(APIEndpoint, APIEndpoint.api_source_id == APISource.id)
            .join(APIEndpointVersion, APIEndpointVersion.endpoint_id == APIEndpoint.id)
            .join(APIFieldMapping, APIFieldMapping.endpoint_version_id == APIEndpointVersion.id)
            .join(MetricDefinition, APIFieldMapping.metric_definition_id == MetricDefinition.id)
            .where(
                APISource.status == "active",
                APIEndpoint.is_enabled.is_(True),
                APIEndpointVersion.is_active.is_(True),
                APIFieldMapping.is_active.is_(True),
                MetricDefinition.is_active.is_(True),
            )
        )
        return [(row[0], row[1], row[2], row[3]) for row in session.execute(stmt).all()]

    def _execute_and_evaluate(
        self,
        session: Session,
        source: APISource,
        endpoint: APIEndpoint,
        mapping: APIFieldMapping,
        metric: MetricDefinition,
        rule_id: str,
        monitor_params: dict[str, Any] | None,
    ) -> dict[str, Any]:
        now_iso = datetime.now(timezone.utc).isoformat()
        now_mono = time.monotonic()
        skey = self._state_key(metric.key, rule_id)

        try:
            exec_result = self._execution_service.execute(
                workspace_id=source.workspace_id,
                endpoint_id=endpoint.id,
                parameters=monitor_params or {},
            )
        except ApplicationServiceError as exc:
            status_entry = {
                "workspace_id": str(source.workspace_id),
                "metric_key": metric.key,
                "rule_id": rule_id,
                "endpoint_operation_key": endpoint.operation_key,
                "last_checked_at": now_iso,
                "last_checked_mono": now_mono,
                "last_status": "error",
                "last_value": None,
                "last_error": str(exc),
            }
            with self._lock:
                self._rule_state[skey] = status_entry
            return status_entry

        if exec_result.status != "succeeded" or not isinstance(exec_result.data, dict):
            err_msg = exec_result.error_message or f"Execution status: {exec_result.status}"
            status_entry = {
                "workspace_id": str(source.workspace_id),
                "metric_key": metric.key,
                "rule_id": rule_id,
                "endpoint_operation_key": endpoint.operation_key,
                "last_checked_at": now_iso,
                "last_checked_mono": now_mono,
                "last_status": "error",
                "last_value": None,
                "last_error": err_msg,
            }
            with self._lock:
                self._rule_state[skey] = status_entry
            return status_entry

        all_rules = RuleEvaluator.parse_rules_from_metric(metric)
        target_rules = [r for r in all_rules if r.rule_id == rule_id]

        guard_out = DataGuardPipeline.evaluate_payload(
            {"status": "success", "data": exec_result.data},
            tool_name=endpoint.operation_key,
            rules_by_metric={metric.key: target_rules},
            mappings_by_operation={endpoint.operation_key: [(mapping, metric)]},
        )

        observed_val = (
            guard_out.mapped_metrics[0]["value"]
            if guard_out.mapped_metrics
            else None
        )

        # Persist time-series measurement into PostgreSQL measurements table
        # (deduplicating stagnant simulation polls where step_number has not advanced)
        current_step_number = exec_result.data.get("step_number")
        with self._lock:
            prev_step_number = (self._rule_state.get(skey) or {}).get("last_step_number")
        is_duplicate_step = (
            current_step_number is not None
            and prev_step_number is not None
            and current_step_number == prev_step_number
        )

        if observed_val is not None and exec_result.execution_id is not None and not is_duplicate_step:
            try:
                entity_key = endpoint.operation_key
                if target_rules and target_rules[0].when_equals is not None:
                    entity_key = str(target_rules[0].when_equals)
                elif monitor_params:
                    first_val = next(iter(monitor_params.values()), None)
                    if first_val is not None:
                        entity_key = str(first_val)
                MeasurementRepository(session).record_measurement(
                    workspace_id=source.workspace_id,
                    entity_type=endpoint.operation_key,
                    entity_key=entity_key,
                    metric_definition_id=metric.id,
                    api_execution_id=exec_result.execution_id,
                    value=observed_val,
                )
                session.commit()
            except Exception as exc:
                logger.warning("Failed to persist measurement from monitor: %s", exc)
                session.rollback()

        if guard_out.alerts:
            alert = guard_out.alerts[0]
            alert_record = {
                "id": str(uuid.uuid4()),
                "workspace_id": str(source.workspace_id),
                "rule_id": alert["rule_id"],
                "metric": alert["metric"],
                "endpoint_operation_key": endpoint.operation_key,
                "source_path": mapping.source_path,
                "observed_value": alert["observed_value"],
                "threshold": alert["threshold"],
                "severity": alert["severity"],
                "message": alert["message"],
                "triggered_at": now_iso,
            }
            with self._lock:
                self._recent_alerts.appendleft(alert_record)

            try:
                session.add(
                    AuditEvent(
                        id=uuid.uuid4(),
                        workspace_id=source.workspace_id,
                        actor_type="system",
                        event_category="scheduled_monitor",
                        severity=alert["severity"],
                        action="threshold_breach",
                        details=alert_record,
                    )
                )
                session.commit()
            except Exception as exc:
                logger.warning("Failed to persist scheduled monitor alert: %s", exc)
                session.rollback()

            status_entry = {
                "workspace_id": str(source.workspace_id),
                "metric_key": metric.key,
                "rule_id": rule_id,
                "endpoint_operation_key": endpoint.operation_key,
                "last_checked_at": now_iso,
                "last_checked_mono": now_mono,
                "last_step_number": current_step_number,
                "last_status": "triggered",
                "last_value": observed_val,
                "last_error": None,
            }
        else:
            status_entry = {
                "workspace_id": str(source.workspace_id),
                "metric_key": metric.key,
                "rule_id": rule_id,
                "endpoint_operation_key": endpoint.operation_key,
                "last_checked_at": now_iso,
                "last_checked_mono": now_mono,
                "last_step_number": current_step_number,
                "last_status": "ok",
                "last_value": observed_val,
                "last_error": None,
            }

        with self._lock:
            self._rule_state[skey] = status_entry
        return status_entry

    def run_due_checks(
        self,
        session: Session,
        *,
        now_monotonic: float | None = None,
    ) -> list[dict[str, Any]]:
        """Evaluate all monitored rules whose configured interval has elapsed."""
        now_mono = now_monotonic if now_monotonic is not None else time.monotonic()
        entries = self._load_monitored_entries(session)
        results: list[dict[str, Any]] = []

        for source, endpoint, mapping, metric in entries:
            for rule in RuleEvaluator.parse_rules_from_metric(metric):
                if not rule.monitor_enabled or not rule.monitor_interval_seconds:
                    continue
                interval = max(MIN_MONITOR_INTERVAL_SECONDS, rule.monitor_interval_seconds)
                skey = self._state_key(metric.key, rule.rule_id)
                with self._lock:
                    prev = self._rule_state.get(skey)
                if prev and (now_mono - prev.get("last_checked_mono", 0.0)) < interval:
                    continue

                res = self._execute_and_evaluate(
                    session=session,
                    source=source,
                    endpoint=endpoint,
                    mapping=mapping,
                    metric=metric,
                    rule_id=rule.rule_id,
                    monitor_params=rule.monitor_parameters,
                )
                results.append(res)

        return results

    def check_rule_now(
        self,
        session: Session,
        metric_key: str,
        rule_id: str,
    ) -> dict[str, Any]:
        """Trigger an immediate out-of-band check for a specific monitored rule."""
        entries = self._load_monitored_entries(session)
        for source, endpoint, mapping, metric in entries:
            if metric.key != metric_key:
                continue
            for rule in RuleEvaluator.parse_rules_from_metric(metric):
                if rule.rule_id == rule_id:
                    return self._execute_and_evaluate(
                        session=session,
                        source=source,
                        endpoint=endpoint,
                        mapping=mapping,
                        metric=metric,
                        rule_id=rule.rule_id,
                        monitor_params=rule.monitor_parameters,
                    )
        raise ResourceNotFoundError(f"Monitored rule '{rule_id}' on metric '{metric_key}' not found.")

    def update_rule_monitor(
        self,
        session: Session,
        metric_key: str,
        rule_id: str,
        *,
        monitor_enabled: bool | None = None,
        monitor_interval_seconds: int | None = None,
        monitor_parameters: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Enable, pause, or update timer settings for a specific rule."""
        metrics = session.scalars(
            select(MetricDefinition).where(MetricDefinition.key == metric_key)
        ).all()
        updated_rule: dict[str, Any] | None = None

        for metric in metrics:
            meta = dict(metric.metadata_json or {})
            rules_list = list(meta.get("rules", []))
            changed = False
            for idx, r in enumerate(rules_list):
                if str(r.get("id")) == rule_id:
                    entry = dict(r)
                    if monitor_enabled is not None:
                        entry["monitor_enabled"] = bool(monitor_enabled)
                    if monitor_interval_seconds is not None:
                        entry["monitor_interval_seconds"] = max(
                            MIN_MONITOR_INTERVAL_SECONDS, int(monitor_interval_seconds)
                        )
                    if monitor_parameters is not None:
                        entry["monitor_parameters"] = monitor_parameters
                    rules_list[idx] = entry
                    updated_rule = entry
                    changed = True
            if changed:
                meta["rules"] = rules_list
                metric.metadata_json = meta

        if updated_rule is None:
            raise ResourceNotFoundError(f"Rule '{rule_id}' on metric '{metric_key}' not found.")

        session.commit()
        return updated_rule

    def get_status(
        self,
        *,
        workspace_id: uuid.UUID | None = None,
        allowed_workspace_ids: set[uuid.UUID] | None = None,
    ) -> dict[str, Any]:
        """Return current monitor runtime state and active triggered alerts scoped by workspace."""
        target_ws = str(workspace_id) if workspace_id is not None else None
        allowed_ws = (
            {str(w) for w in allowed_workspace_ids}
            if allowed_workspace_ids is not None
            else None
        )

        def _is_visible(record: dict[str, Any]) -> bool:
            rec_ws = record.get("workspace_id")
            if target_ws is not None:
                return rec_ws == target_ws
            if allowed_ws is not None:
                return rec_ws in allowed_ws
            return True

        with self._lock:
            states = {
                k: {field: val for field, val in v.items() if field != "last_checked_mono"}
                for k, v in self._rule_state.items()
                if _is_visible(v)
            }
            alerts = [a for a in self._recent_alerts if _is_visible(a)]
        return {
            "running": bool(self._thread and self._thread.is_alive()),
            "rule_states": states,
            "recent_alerts": alerts,
        }

    def clear_alerts(
        self,
        *,
        workspace_id: uuid.UUID | None = None,
        allowed_workspace_ids: set[uuid.UUID] | None = None,
    ) -> int:
        """Clear in-memory live monitor alerts scoped to the target/accessible workspace(s)."""
        target_ws = str(workspace_id) if workspace_id is not None else None
        allowed_ws = (
            {str(w) for w in allowed_workspace_ids}
            if allowed_workspace_ids is not None
            else None
        )

        with self._lock:
            if target_ws is None and allowed_ws is None:
                count = len(self._recent_alerts)
                self._recent_alerts.clear()
                return count

            kept = deque(maxlen=self._recent_alerts.maxlen)
            cleared = 0
            for alert in self._recent_alerts:
                rec_ws = alert.get("workspace_id")
                should_clear = (
                    (rec_ws == target_ws)
                    if target_ws is not None
                    else (rec_ws in (allowed_ws or set()))
                )
                if should_clear:
                    cleared += 1
                else:
                    kept.append(alert)
            self._recent_alerts = kept
        return cleared


# Shared singleton instance managed by FastAPI lifespan
monitor_service = RuleMonitorService()
