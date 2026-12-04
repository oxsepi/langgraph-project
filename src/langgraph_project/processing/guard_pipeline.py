from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from langgraph_project.database.models.api_field_mapping import APIFieldMapping
from langgraph_project.database.models.metric_definition import MetricDefinition
from langgraph_project.processing.field_mapping import (
    FieldMappingError,
    FieldMappingService,
    MappedMetricValue,
    extract_value_by_path,
)
from langgraph_project.processing.rule_engine import (
    RuleDefinition,
    RuleEvaluationError,
    RuleEvaluator,
)


@dataclass(frozen=True, slots=True)
class GuardEvaluationOutput:
    """Structured result of evaluating a tool payload through mapping, conversion, and rules."""
    alerts: list[dict[str, Any]]
    mapped_metrics: list[dict[str, Any]]
    has_critical_violation: bool


class DataGuardPipeline:
    """Modular processing pipeline: FieldMappingService -> UnitConverter -> RuleEvaluator.

    Supports both:
    1. Dynamic endpoint-scoped mappings (arbitrary nested JSON paths + optional unit conversion + when-filters).
    2. Workspace-level flat/data fallback rules for backward compatibility when no mapping exists.
    """

    @staticmethod
    def _matches_when_filter(
        payload: dict[str, Any],
        data_layer: Any,
        rule: RuleDefinition,
    ) -> bool:
        """Check whether an optional conditional scope filter (when_path == when_equals) matches the payload."""
        if not rule.when_path:
            return True
        observed = extract_value_by_path(payload, rule.when_path)
        if observed is None and isinstance(data_layer, (dict, list)) and not rule.when_path.startswith("data."):
            observed = extract_value_by_path(data_layer, rule.when_path)
        if observed is None:
            return False
        if isinstance(observed, str) and isinstance(rule.when_equals, str):
            return observed.strip().lower() == rule.when_equals.strip().lower()
        return observed == rule.when_equals

    @staticmethod
    def evaluate_payload(
        payload: dict[str, Any],
        *,
        tool_name: str | None = None,
        rules_by_metric: Mapping[str, Sequence[RuleDefinition]] | None = None,
        mappings_by_operation: Mapping[str, Sequence[tuple[APIFieldMapping, MetricDefinition]]] | None = None,
    ) -> GuardEvaluationOutput:
        rules_map = dict(rules_by_metric or {})
        mappings_map = mappings_by_operation or {}

        alerts: list[dict[str, Any]] = []
        mapped_summary: list[dict[str, Any]] = []
        evaluated_metric_keys: set[str] = set()

        # Stage 1: Endpoint-scoped dynamic JSON path extraction + unit conversion + rules
        endpoint_mappings = mappings_map.get(tool_name, ()) if tool_name else ()
        if endpoint_mappings:
            # Allow source_path to target either the outer envelope (e.g. "data.main.temp")
            # or directly inside payload["data"] (e.g. "main.temp") seamlessly.
            data_layer = payload.get("data") if isinstance(payload.get("data"), (dict, list)) else None

            mapped_items: list[MappedMetricValue] = []
            for mapping, metric in endpoint_mappings:
                if not mapping.is_active or not metric.is_active:
                    continue
                try:
                    extracted = FieldMappingService.map_payload(payload, [(mapping, metric)])
                except FieldMappingError:
                    extracted = []

                if not extracted and data_layer is not None and not mapping.source_path.startswith("data."):
                    try:
                        extracted = FieldMappingService.map_payload(data_layer, [(mapping, metric)])
                    except FieldMappingError:
                        extracted = []

                mapped_items.extend(extracted)

            for item in mapped_items:
                evaluated_metric_keys.add(item.metric_key)
                mapped_summary.append({
                    "metric": item.metric_key,
                    "source_path": item.source_path,
                    "value": item.extracted_value,
                    "unit": item.unit,
                })

                # Merge rules from rules_map with rules parsed directly from the mapped MetricDefinition
                metric_rules: list[RuleDefinition] = list(rules_map.get(item.metric_key, ()))
                if not metric_rules:
                    for _, m in endpoint_mappings:
                        if m.id == item.metric_definition_id:
                            metric_rules = RuleEvaluator.parse_rules_from_metric(m)
                            break

                if not metric_rules:
                    continue

                applicable_rules = [
                    r for r in metric_rules
                    if DataGuardPipeline._matches_when_filter(payload, data_layer, r)
                ]
                if not applicable_rules:
                    continue

                try:
                    eval_res = RuleEvaluator.evaluate(item.metric_key, item.extracted_value, applicable_rules)
                except RuleEvaluationError:
                    continue

                for alert in eval_res.alerts:
                    alerts.append({
                        "rule_id": alert.rule_id,
                        "metric": alert.metric_key,
                        "source_path": item.source_path,
                        "unit": item.unit,
                        "observed_value": alert.observed_value,
                        "threshold": alert.threshold,
                        "severity": alert.severity,
                        "message": alert.message,
                    })

        # Stage 2: Backward-compatible workspace-level flat/data fallback for unmapped metrics
        data_dict = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        for metric_key, metric_rules in rules_map.items():
            if metric_key in evaluated_metric_keys:
                continue
            val = None
            if metric_key in payload:
                val = payload[metric_key]
            elif metric_key in data_dict:
                val = data_dict[metric_key]

            if val is not None:
                try:
                    eval_res = RuleEvaluator.evaluate(metric_key, val, metric_rules)
                except RuleEvaluationError:
                    continue
                for alert in eval_res.alerts:
                    alerts.append({
                        "rule_id": alert.rule_id,
                        "metric": alert.metric_key,
                        "observed_value": alert.observed_value,
                        "threshold": alert.threshold,
                        "severity": alert.severity,
                        "message": alert.message,
                    })

        has_crit = any(a.get("severity") == "CRITICAL" for a in alerts)
        return GuardEvaluationOutput(
            alerts=alerts,
            mapped_metrics=mapped_summary,
            has_critical_violation=has_crit,
        )
