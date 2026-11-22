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
        name="crypto",
        location="query",
        data_type="string",
        is_required=True,
        default_value=None,
        validation_rules={"aliases": {"eth": "ETHUSDT", "اتریوم": "ETHUSDT"}},
    )
    assert APIExecutionService._normalize_and_validate_parameter_value(spec, "eth") == "ETHUSDT"
    assert APIExecutionService._normalize_and_validate_parameter_value(spec, "اتریوم") == "ETHUSDT"


def test_parameter_symbol_smart_fallback():
    spec = _ParameterSpec(
        name="symbol",
        location="query",
        data_type="string",
        is_required=True,
        default_value=None,
        validation_rules={},
    )
    assert APIExecutionService._normalize_and_validate_parameter_value(spec, "eth") == "ETHUSDT"
    assert APIExecutionService._normalize_and_validate_parameter_value(spec, "btc") == "BTCUSDT"
    assert APIExecutionService._normalize_and_validate_parameter_value(spec, "bnb") == "BNBUSDT"
    assert APIExecutionService._normalize_and_validate_parameter_value(spec, "customticker") == "CUSTOMTICKER"
