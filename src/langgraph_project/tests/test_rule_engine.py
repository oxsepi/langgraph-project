from __future__ import annotations

import uuid
import pytest

from langgraph_project.database.models.metric_definition import MetricDefinition
from langgraph_project.processing.field_mapping import MappedMetricValue
from langgraph_project.processing.rule_engine import (
    RuleDefinition,
    RuleEvaluationError,
    RuleEvaluator,
)


def test_evaluate_condition_operators():
    # Greater than
    assert RuleEvaluator.evaluate_condition(4500, ">", 4000) is True
    assert RuleEvaluator.evaluate_condition(3500, ">", 4000) is False

    # Less than
    assert RuleEvaluator.evaluate_condition(10, "<", 20) is True
    assert RuleEvaluator.evaluate_condition(30, "<", 20) is False

    # Between
    assert RuleEvaluator.evaluate_condition(50, "between", [40, 60]) is True
    assert RuleEvaluator.evaluate_condition(30, "between", [40, 60]) is False

    # Outside
    assert RuleEvaluator.evaluate_condition(75, "outside", [20, 70]) is True
    assert RuleEvaluator.evaluate_condition(50, "outside", [20, 70]) is False

    # Equals
    assert RuleEvaluator.evaluate_condition("active", "==", "active") is True
    assert RuleEvaluator.evaluate_condition("stopped", "==", "active") is False


def test_evaluate_condition_errors():
    with pytest.raises(RuleEvaluationError):
        RuleEvaluator.evaluate_condition(100, "unsupported_op", 50)

    with pytest.raises(RuleEvaluationError):
        RuleEvaluator.evaluate_condition(50, "between", "invalid_threshold")


def test_evaluate_single_metric_with_thresholds():
    warning_rule = RuleDefinition(
        rule_id="spp_warn",
        operator=">",
        threshold=4000.0,
        severity="WARNING",
        message="Standpipe pressure is elevated.",
    )
    critical_rule = RuleDefinition(
        rule_id="spp_crit",
        operator=">",
        threshold=4500.0,
        severity="CRITICAL",
        message="Standpipe pressure exceeded maximum safe limit!",
    )

    # 1. Normal value (3500 PSI) -> No alerts
    res_normal = RuleEvaluator.evaluate("standpipe_pressure", 3500.0, [warning_rule, critical_rule])
    assert res_normal.has_violation is False
    assert len(res_normal.alerts) == 0

    # 2. Elevated value (4200 PSI) -> Warning triggered
    res_warn = RuleEvaluator.evaluate("standpipe_pressure", 4200.0, [warning_rule, critical_rule])
    assert res_warn.has_violation is True
    assert len(res_warn.alerts) == 1
    assert res_warn.alerts[0].severity == "WARNING"
    assert res_warn.alerts[0].rule_id == "spp_warn"

    # 3. Critical value (4600 PSI) -> Both Warning and Critical triggered
    res_crit = RuleEvaluator.evaluate("standpipe_pressure", 4600.0, [warning_rule, critical_rule])
    assert res_crit.has_violation is True
    assert len(res_crit.alerts) == 2
    assert {a.severity for a in res_crit.alerts} == {"WARNING", "CRITICAL"}


def test_parse_rules_from_metric():
    metric = MetricDefinition(
        id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        key="well_pressure",
        name="Well Pressure",
        data_type="number",
        unit="psi",
        metadata_json={
            "rules": [
                {
                    "id": "r1",
                    "operator": ">",
                    "threshold": 5000,
                    "severity": "CRITICAL",
                    "message": "Dangerous pressure detected.",
                }
            ]
        },
    )

    rules = RuleEvaluator.parse_rules_from_metric(metric)
    assert len(rules) == 1
    assert rules[0].rule_id == "r1"
    assert rules[0].operator == ">"
    assert rules[0].threshold == 5000
    assert rules[0].severity == "CRITICAL"


def test_evaluate_mapped_metrics_batch():
    m1 = MappedMetricValue(
        metric_key="pressure",
        metric_definition_id=uuid.uuid4(),
        extracted_value=4800,
        data_type="number",
        unit="psi",
        source_path="spp",
    )
    m2 = MappedMetricValue(
        metric_key="temperature",
        metric_definition_id=uuid.uuid4(),
        extracted_value=75,
        data_type="number",
        unit="celsius",
        source_path="temp",
    )

    rules = {
        "pressure": [RuleDefinition("p_high", ">", 4000, "CRITICAL", "High pressure")],
        "temperature": [RuleDefinition("t_high", ">", 100, "WARNING", "High temp")],
    }

    results = RuleEvaluator.evaluate_mapped_metrics([m1, m2], rules)
    assert len(results) == 2

    # Pressure violated (4800 > 4000)
    assert results[0].metric_key == "pressure"
    assert results[0].has_violation is True
    assert results[0].alerts[0].severity == "CRITICAL"

    # Temperature normal (75 not > 100)
    assert results[1].metric_key == "temperature"
    assert results[1].has_violation is False
