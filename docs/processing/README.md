# Processing Layer

`PROCESSING.md` in this folder is the behavioral reference. This file is the short map. `ARCHITECTURE.md` records the design choices, and `TESTING.md` records how the layer is tested.

## Purpose

The processing package converts units, extracts metric values from a JSON payload, and evaluates threshold rules. Each job is a pure function or class method. The package does not open a database session and does not write measurements.

The three modules are independent. Mapping does not call the unit converter. Rules do not read field paths.

## Layout

| Module | Responsibility |
|---|---|
| `unit_converter.py` | Pressure, temperature, flow, length, and weight conversions. |
| `field_mapping.py` | Path extraction, `transform_config`, and `MappedMetricValue`. |
| `rule_engine.py` | Operators, alerts, and rules stored on `metadata_json["rules"]`. |

Import the public names from `langgraph_project.processing`.

## Use the pieces

```python
from langgraph_project.processing import (
    FieldMappingService,
    RuleEvaluator,
    UnitConverter,
)

psi = UnitConverter.convert(100, "bar", "psi", round_digits=2)

mapped = FieldMappingService.map_payload(payload, [(mapping, metric)])

result = RuleEvaluator.evaluate(
    mapped[0].metric_key,
    mapped[0].extracted_value,
    RuleEvaluator.parse_rules_from_metric(metric),
)
```

`UnitConverter.convert` raises `UnknownUnitError` or `IncompatibleUnitError`. A required path that is missing raises `MissingRequiredFieldError` before any `default` in `transform_config` is used. `RuleEvaluator.evaluate` returns no alerts when the value is `None`. `between` includes both ends. `outside` does not.

`ton` and `tonne` share the metric-tonne factor. They are not a 2000-pound short ton.

## Boundaries

The graph guard calls `RuleEvaluator.evaluate` on a metric key found in the tool payload. It does not call `FieldMappingService` or `UnitConverter`. Workspace routes store the rule list on `MetricDefinition.metadata_json`. This package does not persist the alerts.
