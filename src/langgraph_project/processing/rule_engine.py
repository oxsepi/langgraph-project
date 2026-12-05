from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Sequence

from langgraph_project.database.models.metric_definition import MetricDefinition
from langgraph_project.processing.field_mapping import MappedMetricValue

Severity = Literal["INFO", "WARNING", "CRITICAL"]


class RuleEvaluationError(Exception):
    """Raised when rule structure or evaluation parameters are invalid."""


@dataclass(frozen=True, slots=True)
class RuleDefinition:
    """Represents a single declarative threshold rule."""
    rule_id: str
    operator: str  # '>', '<', '>=', '<=', '==', '!=', 'between', 'outside'
    threshold: Any
    severity: Severity = "WARNING"
    message: str = "Metric threshold condition triggered."
    when_path: str | None = None
    when_equals: Any = None
    monitor_interval_seconds: int | None = None
    monitor_parameters: dict[str, Any] | None = None
    monitor_enabled: bool = False


@dataclass(frozen=True, slots=True)
class RuleAlert:
    """Represents an alert triggered by a rule evaluation."""
    rule_id: str
    metric_key: str
    observed_value: Any
    threshold: Any
    severity: Severity
    message: str


@dataclass(frozen=True, slots=True)
class MetricEvaluationResult:
    """Aggregated evaluation results for a single metric."""
    metric_key: str
    observed_value: Any
    has_violation: bool
    alerts: tuple[RuleAlert, ...]


class RuleEvaluator:
    """Evaluates declarative safety and business rules on numeric and categorical telemetry."""

    @staticmethod
    def _coerce_numeric_if_needed(value: Any, threshold: Any) -> Any:
        """Convert numeric strings (e.g. '46696.89') to float when compared against numeric thresholds."""
        if not isinstance(value, str):
            return value
        is_numeric_threshold = (
            (isinstance(threshold, (int, float)) and not isinstance(threshold, bool))
            or (
                isinstance(threshold, (list, tuple))
                and len(threshold) == 2
                and all(isinstance(t, (int, float)) and not isinstance(t, bool) for t in threshold)
            )
        )
        if not is_numeric_threshold:
            return value
        try:
            return float(value.strip())
        except ValueError:
            return value

    @classmethod
    def evaluate_condition(cls, value: Any, operator: str, threshold: Any) -> bool:
        """Evaluate if value triggers the condition operator against threshold."""
        op = operator.strip().lower()
        value = cls._coerce_numeric_if_needed(value, threshold)

        try:
            if op in (">", "gt"):
                return bool(value > threshold)
            elif op in ("<", "lt"):
                return bool(value < threshold)
            elif op in (">=", "gte"):
                return bool(value >= threshold)
            elif op in ("<=", "lte"):
                return bool(value <= threshold)
            elif op in ("==", "eq"):
                return bool(value == threshold)
            elif op in ("!=", "ne"):
                return bool(value != threshold)
            elif op == "between":
                if not isinstance(threshold, (list, tuple)) or len(threshold) != 2:
                    raise RuleEvaluationError("Operator 'between' requires threshold as [min, max].")
                return bool(threshold[0] <= value <= threshold[1])
            elif op == "outside":
                if not isinstance(threshold, (list, tuple)) or len(threshold) != 2:
                    raise RuleEvaluationError("Operator 'outside' requires threshold as [min, max].")
                return bool(value < threshold[0] or value > threshold[1])
            else:
                raise RuleEvaluationError(f"Unsupported rule operator '{operator}'.")
        except TypeError as exc:
            raise RuleEvaluationError(
                f"Cannot compare value '{value}' ({type(value).__name__}) with threshold '{threshold}'."
            ) from exc

    @classmethod
    def evaluate(
        cls,
        metric_key: str,
        value: Any,
        rules: Sequence[RuleDefinition],
    ) -> MetricEvaluationResult:
        """Evaluate a sequence of rules against an observed value."""
        alerts: list[RuleAlert] = []

        if value is None:
            return MetricEvaluationResult(
                metric_key=metric_key,
                observed_value=value,
                has_violation=False,
                alerts=(),
            )

        for rule in rules:
            triggered = cls.evaluate_condition(value, rule.operator, rule.threshold)
            if triggered:
                alerts.append(
                    RuleAlert(
                        rule_id=rule.rule_id,
                        metric_key=metric_key,
                        observed_value=value,
                        threshold=rule.threshold,
                        severity=rule.severity,
                        message=rule.message,
                    )
                )

        return MetricEvaluationResult(
            metric_key=metric_key,
            observed_value=value,
            has_violation=len(alerts) > 0,
            alerts=tuple(alerts),
        )

    @classmethod
    def parse_rules_from_metric(cls, metric: MetricDefinition) -> list[RuleDefinition]:
        """Extract declarative rule definitions from a MetricDefinition metadata field."""
        if not metric.metadata_json or not isinstance(metric.metadata_json, dict):
            return []

        rules_raw = metric.metadata_json.get("rules", [])
        if not isinstance(rules_raw, list):
            return []

        rules: list[RuleDefinition] = []
        for i, item in enumerate(rules_raw, start=1):
            if not isinstance(item, dict):
                continue
            rule_id = str(item.get("id") or f"{metric.key}_rule_{i}")
            operator = str(item.get("operator") or ">")
            threshold = item.get("threshold")
            severity: Severity = item.get("severity", "WARNING")
            message = str(item.get("message") or f"{metric.name or metric.key} condition triggered.")

            when_path = str(item.get("when_path")).strip() if item.get("when_path") else None
            when_equals = item.get("when_equals") if when_path else None
            raw_interval = item.get("monitor_interval_seconds")
            monitor_interval = int(raw_interval) if isinstance(raw_interval, (int, float)) and int(raw_interval) > 0 else None
            raw_params = item.get("monitor_parameters")
            monitor_params = dict(raw_params) if isinstance(raw_params, dict) else None
            monitor_enabled = bool(item.get("monitor_enabled", monitor_interval is not None))

            rules.append(
                RuleDefinition(
                    rule_id=rule_id,
                    operator=operator,
                    threshold=threshold,
                    severity=severity,
                    message=message,
                    when_path=when_path,
                    when_equals=when_equals,
                    monitor_interval_seconds=monitor_interval,
                    monitor_parameters=monitor_params,
                    monitor_enabled=monitor_enabled,
                )
            )

        return rules

    @classmethod
    def evaluate_mapped_metrics(
        cls,
        mapped_values: Sequence[MappedMetricValue],
        rules_by_key: dict[str, Sequence[RuleDefinition]],
    ) -> list[MetricEvaluationResult]:
        """Convenience method to evaluate rules across multiple mapped metric results."""
        evaluations: list[MetricEvaluationResult] = []

        for item in mapped_values:
            rules = rules_by_key.get(item.metric_key, ())
            result = cls.evaluate(item.metric_key, item.extracted_value, rules)
            evaluations.append(result)

        return evaluations
