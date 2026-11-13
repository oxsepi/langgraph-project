from __future__ import annotations

import uuid
import pytest

from langgraph_project.database.models.api_field_mapping import APIFieldMapping
from langgraph_project.database.models.metric_definition import MetricDefinition
from langgraph_project.processing.field_mapping import (
    FieldMappingService,
    MissingRequiredFieldError,
    apply_transformation,
    extract_value_by_path,
)


def test_extract_value_by_path_flat():
    payload = {"SPP": 3850.5, "WOB": 22.0}
    assert extract_value_by_path(payload, "SPP") == 3850.5
    assert extract_value_by_path(payload, "WOB") == 22.0
    assert extract_value_by_path(payload, "ROP") is None


def test_extract_value_by_path_nested():
    payload = {
        "status": "success",
        "data": {
            "telemetry": {
                "pressure_psi": 4200.0,
                "temperature_c": 89.2,
            }
        },
    }
    assert extract_value_by_path(payload, "data.telemetry.pressure_psi") == 4200.0
    assert extract_value_by_path(payload, "data.telemetry.temperature_c") == 89.2
    assert extract_value_by_path(payload, "data.invalid.path") is None


def test_extract_value_by_path_array():
    payload = {
        "wells": [
            {"id": "W-104", "pressure": 3120.0},
            {"id": "W-205", "pressure": 4500.0},
        ]
    }
    assert extract_value_by_path(payload, "wells[0].id") == "W-104"
    assert extract_value_by_path(payload, "wells[0].pressure") == 3120.0
    assert extract_value_by_path(payload, "wells[1].id") == "W-205"
    assert extract_value_by_path(payload, "wells.1.pressure") == 4500.0
    assert extract_value_by_path(payload, "wells[5].id") is None


def test_apply_transformation_scaling_and_rounding():
    # Value in bar transformed to PSI (1 bar ≈ 14.5038 PSI) with round
    config = {"multiplier": 14.5038, "round": 2}
    result = apply_transformation(100.0, config)
    assert result == 1450.38

    # Offset (Celsius to Kelvin: + 273.15)
    offset_config = {"offset": 273.15, "round": 2}
    assert apply_transformation(25.0, offset_config) == 298.15


def test_apply_transformation_default_fallback():
    config = {"default": 0.0}
    assert apply_transformation(None, config) == 0.0


def test_field_mapping_service_success():
    workspace_id = uuid.uuid4()
    endpoint_version_id = uuid.uuid4()

    metric_spp = MetricDefinition(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        key="standpipe_pressure",
        name="Standpipe Pressure",
        data_type="number",
        unit="psi",
        is_active=True,
    )
    mapping_spp = APIFieldMapping(
        id=uuid.uuid4(),
        endpoint_version_id=endpoint_version_id,
        metric_definition_id=metric_spp.id,
        source_path="raw_readings.spp",
        transform_config={"round": 1},
        is_required=True,
        is_active=True,
    )

    metric_temp = MetricDefinition(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        key="bottom_hole_temp",
        name="Bottom Hole Temperature",
        data_type="number",
        unit="celsius",
        is_active=True,
    )
    mapping_temp = APIFieldMapping(
        id=uuid.uuid4(),
        endpoint_version_id=endpoint_version_id,
        metric_definition_id=metric_temp.id,
        source_path="raw_readings.temp",
        transform_config=None,
        is_required=False,
        is_active=True,
    )

    payload = {
        "well_id": "W-104",
        "raw_readings": {
            "spp": 4125.666,
            "temp": 95.0,
        },
    }

    results = FieldMappingService.map_payload(
        payload=payload,
        mappings=[(mapping_spp, metric_spp), (mapping_temp, metric_temp)],
    )

    assert len(results) == 2
    assert results[0].metric_key == "standpipe_pressure"
    assert results[0].extracted_value == 4125.7
    assert results[0].unit == "psi"

    assert results[1].metric_key == "bottom_hole_temp"
    assert results[1].extracted_value == 95.0
    assert results[1].unit == "celsius"


def test_field_mapping_service_missing_required_raises():
    workspace_id = uuid.uuid4()
    endpoint_version_id = uuid.uuid4()

    metric_required = MetricDefinition(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        key="flow_rate",
        name="Mud Flow Rate",
        data_type="number",
        unit="gpm",
        is_active=True,
    )
    mapping_required = APIFieldMapping(
        id=uuid.uuid4(),
        endpoint_version_id=endpoint_version_id,
        metric_definition_id=metric_required.id,
        source_path="flow_rate_in",
        is_required=True,
        is_active=True,
    )

    payload = {"spp": 3000.0}  # Missing 'flow_rate_in'

    with pytest.raises(MissingRequiredFieldError) as exc_info:
        FieldMappingService.map_payload(
            payload=payload,
            mappings=[(mapping_required, metric_required)],
        )

    assert "flow_rate_in" in str(exc_info.value)


def test_field_mapping_service_skips_inactive():
    workspace_id = uuid.uuid4()
    endpoint_version_id = uuid.uuid4()

    metric_inactive = MetricDefinition(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        key="inactive_metric",
        name="Inactive",
        data_type="number",
        unit="psi",
        is_active=False,
    )
    mapping_active = APIFieldMapping(
        id=uuid.uuid4(),
        endpoint_version_id=endpoint_version_id,
        metric_definition_id=metric_inactive.id,
        source_path="pressure",
        is_required=True,
        is_active=True,
    )

    payload = {"pressure": 1200.0}
    results = FieldMappingService.map_payload(
        payload=payload,
        mappings=[(mapping_active, metric_inactive)],
    )
    assert len(results) == 0
