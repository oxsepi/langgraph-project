# Processing Test Strategy

`PROCESSING.md` describes the conversions, the path mapper, and the rule evaluator. This file describes which tests protect them and which command to run.

## Isolation rules

Processing unit tests must not require PostgreSQL, `DATABASE_URL`, or a live API.

They build `MetricDefinition`, `APIFieldMapping`, and `MappedMetricValue` objects in memory and call the functions directly. A test that loads mappings through a session, writes a `measurements` row, or runs the graph guard is not part of this command.

## Unit modules

Run these from the repository root:

```powershell
uv run pytest src/langgraph_project/tests/test_unit_converter.py src/langgraph_project/tests/test_field_mapping.py src/langgraph_project/tests/test_rule_engine.py -v
```

| Module | What it currently asserts |
|---|---|
| `src/langgraph_project/tests/test_unit_converter.py` | `100` bar is `1450.38` psi at 2 digits, and the reverse at 1 digit is `100.0`. `1` MPa and `1000` kPa are `145.04` psi at 2 digits. `100` Celsius is `212.0` Fahrenheit. `32` Fahrenheit is `0.0` Celsius. `25` `°C` is `298.15` Kelvin. `300` Kelvin is `26.85` Celsius. `100` gpm is `378.54` lpm. `10` `m3/hr` is `44.0` gpm at 1 digit. `100` m is `328.08` ft. `50` klbs is `50000` lbs at 0 digits. The same unit, including `BAR` to `bar`, does not change the value. `psi` to `celsius`, and `m` to `kg`, raise `IncompatibleUnitError`. An unknown unit raises `UnknownUnitError`. |
| `src/langgraph_project/tests/test_field_mapping.py` | Flat keys, a nested telemetry path, `wells[0]`, `wells.1`, and an out-of-range index. Multiplier plus `round`, and offset plus `round`. A null value uses `default`. A mapped payload rounds `4125.666` to `4125.7` and copies `unit`. A missing required path raises `MissingRequiredFieldError`. An inactive metric produces an empty list even when the mapping is required and the key is present. |
| `src/langgraph_project/tests/test_rule_engine.py` | `>` and `<` on numbers, inclusive `between`, exclusive-style `outside`, and string `==`. An unknown operator and a non-list `between` threshold raise `RuleEvaluationError`. `4200` triggers only the warning rule, and `4600` triggers both warning and critical. One metadata rule is parsed with its id, operator, threshold, and severity. In a two-metric batch, only the metric above its threshold has a violation. |

Graph tests that construct `RuleDefinition` and run the guard node are not part of this command. They do not exercise `FieldMappingService` or `UnitConverter`.

## Behaviors these modules do not cover

The implementation includes the following. The unit modules above do not yet assert them:

- `ton` / `tonne` using the metric-tonne factor, and the full synonym list beyond the cases in the table above.
- A boolean accepted by `convert` or by `multiplier`, because `bool` is an `int`.
- A required mapping that also has `default`. The service raises and does not use the default.
- An optional miss whose `default` is then multiplied.
- `items[0][1]`, a negative index, and a path segment with a leading space.
- Extracted values that do not match `metric.data_type`.
- `parse_rules_from_metric` when `metadata_json` is empty, `rules` is not a list, or an item is not a dict.
- A null observed value, which returns no alerts without running the rules.
- Operator aliases `gt`, `gte`, `lt`, `lte`, `eq`, and `ne`.
- A severity value outside `INFO`, `WARNING`, and `CRITICAL`.
- `evaluate_mapped_metrics` when the metric key is absent from the rule dict.

Add those cases in the unit modules before describing them as covered.
