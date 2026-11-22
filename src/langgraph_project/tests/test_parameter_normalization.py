from __future__ import annotations

import pytest

from langgraph_project.application.api_execution_service import APIExecutionService, _ParameterSpec


def test_parameter_auto_uppercase():
    spec = _ParameterSpec(
        name="code",
        location="query",
        data_type="string",
        is_required=True,
        default_value=None,
        validation_rules={"auto_uppercase": True},
    )
    val = APIExecutionService._normalize_and_validate_parameter_value(spec, "usd")
    assert val == "USD"


def test_parameter_alias_mapping():
    spec = _ParameterSpec(
        name="unit",
        location="query",
        data_type="string",
        is_required=True,
        default_value=None,
        validation_rules={"aliases": {"bar": "BAR_GAUGE", "psi": "PSI_ABSOLUTE"}},
    )
    assert APIExecutionService._normalize_and_validate_parameter_value(spec, "bar") == "BAR_GAUGE"
    assert APIExecutionService._normalize_and_validate_parameter_value(spec, "psi") == "PSI_ABSOLUTE"


def test_parameter_without_rules_leaves_value_unaltered():
    spec = _ParameterSpec(
        name="city",
        location="query",
        data_type="string",
        is_required=True,
        default_value=None,
        validation_rules={},
    )
    assert APIExecutionService._normalize_and_validate_parameter_value(spec, "Tehran") == "Tehran"
