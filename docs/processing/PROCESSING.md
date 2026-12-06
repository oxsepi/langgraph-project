# Processing Layer

## 1. Overview

The `processing` package is the deterministic data-shaping boundary. It does four jobs:

- convert a number between a fixed set of engineering units (`unit_converter.py`);
- pull values out of a JSON payload with a stored field path, optional conditional filter, optional unit conversion, and optional scale, plus flatten sample payloads for live path discovery (`field_mapping.py`);
- evaluate declarative threshold rules against an extracted value, including numeric-string coercion (`rule_engine.py`);
- chain field mapping, unit conversion, and rule evaluation into one unified guard stage (`pipeline.py`).

Nothing in this package writes `measurements`, `raw_payloads`, or audit rows. It also does not schedule periodic checks (scheduling lives in `application.rule_monitor_service`).

## 2. Package structure

| Module | Responsibility |
|---|---|
| `unit_converter.py` | Canonicalize unit strings and convert a number inside one physical dimension. |
| `field_mapping.py` | Read a dot/bracket path, apply `transform_config` (including `source_unit`/`target_unit` via `UnitConverter` and `when_path`/`when_equals` filters), return `MappedMetricValue` rows, and flatten payloads via `extract_json_paths`. |
| `rule_engine.py` | Compare one value with one or more `RuleDefinition`s (coercing numeric strings when comparing against numeric thresholds), and parse rules from `MetricDefinition.metadata_json`. |
| `pipeline.py` | `DataGuardPipeline` chaining `FieldMappingService` and `RuleEvaluator` over tool or monitor payloads. |
| `__init__.py` | Re-export the public types and functions. |

`field_mapping.py` imports `APIFieldMapping` and `MetricDefinition`. `rule_engine.py` imports `MetricDefinition` and `MappedMetricValue`. `unit_converter.py` imports neither the database nor the other processing modules.

## 3. Tools and why they are used

| Tool | Where it appears | Why this layer uses it |
|---|---|---|
| Python `float` arithmetic | `UnitConverter` and `apply_transformation`. | The conversions are fixed factors and temperature offsets. There is no unit library and no database lookup. |
| `re` | Path segments such as `wells[0]`. | One bracket index is recognized per path segment. The pattern is not a general JSONPath parser. |
| Dataclasses | `MappedMetricValue`, `RuleDefinition`, `RuleAlert`, `MetricEvaluationResult`. | Results are frozen values. They are not ORM rows. |
| `MetricDefinition.metadata_json` | `RuleEvaluator.parse_rules_from_metric`. | Rules are stored in the existing JSON column under the key `rules`. This package does not add a rules table. |

The graph guard (`graph.nodes`), `RuleMonitorService`, and `EndpointRuleService` call `DataGuardPipeline` (which chains `FieldMappingService`, `UnitConverter`, and `RuleEvaluator`).

## 4. Unit conversion

`UnitConverter` is a class of class methods. It has no instance state. `canonicalize` strips and lowercases the text, then maps a synonym to a canonical name. An unknown string raises `UnknownUnitError`. The error keeps the original text.

| Canonical name | Accepted input after strip and lower | Dimension | Scale to the base unit |
|---|---|---|---|
| `psi` | `psi` | pressure | 1. Base unit. |
| `bar` | `bar`, `bars` | pressure | 14.5037738 psi |
| `kpa` | `kpa` | pressure | 0.145037738 psi |
| `mpa` | `mpa` | pressure | 145.037738 psi |
| `atm` | `atm` | pressure | 14.6959488 psi |
| `celsius` | `c`, `celsius`, `degc`, `°c` | temperature | Affine. See below. |
| `fahrenheit` | `f`, `fahrenheit`, `degf`, `°f` | temperature | Affine. |
| `kelvin` | `k`, `kelvin` | temperature | Affine. |
| `gpm` | `gpm` | flow | 1. Base unit. |
| `lpm` | `lpm` | flow | 0.26417205 gpm |
| `m3_per_hr` | `m3/h`, `m3/hr`, `m3_per_hr` | flow | 4.40286754 gpm |
| `m` | `m`, `meter`, `meters` | length | 1. Base unit. |
| `ft` | `ft`, `foot`, `feet` | length | 0.3048 m |
| `in` | `in`, `inch`, `inches` | length | 0.0254 m |
| `km` | `km` | length | 1000 m |
| `klbs` | `klbs`, `klb` | weight | 1. Base unit. |
| `lbs` | `lbs`, `lb`, `pound`, `pounds` | weight | 0.001 klbs |
| `kg` | `kg` | weight | 0.00220462 klbs |
| `ton` | `ton`, `tonne` | weight | 2.20462 klbs |

`ton` and `tonne` share one factor. That factor is a metric tonne relative to kilopounds (1000 kg), not a 2000-pound short ton.

`convert(value, from_unit, to_unit, round_digits=None)`:

1. Canonicalize both units.
2. If they are the same canonical unit, return `float(value)`. No scale is applied.
3. If either unit is a temperature, both must be temperatures. Otherwise `IncompatibleUnitError`.
4. Temperature is converted through Celsius: Fahrenheit uses `(v - 32) * 5/9`, Kelvin uses `v - 273.15`, and the reverse formulas write the target unit.
5. Other units must both exist in the linear table and share a dimension. A mismatch raises `IncompatibleUnitError` and names both dimensions.
6. The linear result is `float(value) * from_factor / to_factor`.

`round_digits` uses Python `round` when it is not `None`. `None` leaves the full float. The factors are the literals in the table, so a round trip can differ in the last digits. `100` bar rounded to 2 digits is `1450.38` psi with the factor above.

`bool` is an `int` in Python. `float(True)` is `1.0`, so a boolean is accepted as a number. The method does not reject it.

There is no volume, time, density, or currency dimension. Adding a synonym that does not point at a linear or temperature entry raises `UnknownUnitError` from the conversion step, with the text `Conversion logic not defined`.

## 5. Path extraction

`extract_value_by_path(payload, path)` walks a JSON-like object. `payload is None` returns `None` immediately. The path is stripped once, then split on `.`. Segments are not stripped again, so `a. b` looks up the key `" b"`.

| Segment | Behavior |
|---|---|
| `pressure` | Key in a dict. A missing key returns `None`. |
| `data.telemetry.spp` | One dict step per segment. |
| `wells[0]` | Dict key `wells`, then index `0` of a list or tuple. The index must be digits. |
| `wells.1` | If the current value is a list or tuple and the whole segment is digits, use that index. |
| Anything else | Return `None`. |

A missing key, a non-dict where a key is required, a non-list where an index is required, or an index past the end returns `None`. It does not raise. Negative indexes are not recognized, because `-1` is not an all-digit segment and does not match the bracket pattern.

The bracket form is one index per segment: `name[digits]`, and `name` is letters, digits, `_`, or `-`. `items[0][1]` is not that pattern, so the lookup fails and returns `None`. There are no wildcards, filters, or quoted keys.

## 6. Transformation

`apply_transformation(value, config)` returns `value` when `config` is missing or empty. Unknown keys are ignored.

| Key | When it runs |
|---|---|
| `default` | Only when the current value is `None`. |
| `source_unit` / `target_unit` | After default, converts numeric values (including numeric strings) via `UnitConverter.convert(value, source_unit, target_unit)`. |
| `multiplier` | After unit conversion, only when the value is an `int` or `float`. `bool` qualifies because it is an `int`. |
| `offset` | Added after the multiplier, on the same numeric values. |
| `round` | Python `round` after offset, and only when the configured digit count is an `int`. |

In addition, `APIFieldMapping.transform_config` supports optional conditional filtering before extraction: if `when_path` and `when_equals` are set, the mapping is skipped unless the value at `when_path` matches `when_equals` (case-insensitive string comparison).

`extract_json_paths(payload)` recursively flattens a JSON dict/list into `(path, sample_value)` entries for live endpoint path discovery.

## 7. Field mapping

`FieldMappingService.map_payload(payload, mappings)` walks pairs of `(APIFieldMapping, MetricDefinition)` in order. It returns a list of `MappedMetricValue`.

A pair is skipped when `mapping.is_active` is false or `metric.is_active` is false. That skip happens even if the mapping is marked required. The payload is not read for that pair.

For an active pair:

1. Extract `mapping.source_path`.
2. If the value is `None` and `mapping.is_required` is true, raise `MissingRequiredFieldError`. This happens before `default` is considered. A required path that misses the payload raises even when `transform_config` contains `default`.
3. If the value is `None`, the mapping is optional, and `transform_config` contains `default`, use that default.
4. If the value is still missing, skip the pair.
5. Call `apply_transformation`. A default chosen in step 3 is then scaled when `multiplier` or `offset` is set.
6. Append a `MappedMetricValue` with `metric.key`, `metric.id`, the transformed value, `metric.data_type`, `metric.unit`, and `source_path`.

`data_type` is copied onto the result. The extracted value is not checked or coerced against it. `unit` is copied and not converted. The service does not open a session and does not insert a `measurements` row. The caller supplies the pairs. `aggregation_method` is not read.

`MappedMetricValue` is frozen. `extracted_value` has type `Any`.

## 8. Rules

`RuleDefinition` is a frozen value: `rule_id`, `operator`, `threshold`, `severity` (default `"WARNING"`), and `message`. It is not a database model. `Severity` is the type alias `"INFO" | "WARNING" | "CRITICAL"`. The evaluator does not check that a parsed severity is one of those three.

`evaluate_condition(value, operator, threshold)` strips and lowercases the operator.

| Operator | Also accepted | Triggers when |
|---|---|---|
| `>` | `gt` | `value > threshold` |
| `<` | `lt` | `value < threshold` |
| `>=` | `gte` | `value >= threshold` |
| `<=` | `lte` | `value <= threshold` |
| `==` | `eq` | `value == threshold` |
| `!=` | `ne` | `value != threshold` |
| `between` | | `threshold` is a list or tuple of length 2 and `min <= value <= max`. Both ends are included. |
| `outside` | | `threshold` is a list or tuple of length 2 and `value < min` or `value > max`. The endpoints themselves do not trigger. |

Any other operator raises `RuleEvaluationError`. `between` and `outside` raise `RuleEvaluationError` when the threshold is not a two-item list or tuple. When an API returns a numeric string (such as `"46696.89000000"`) and the rule threshold is numeric, `RuleEvaluator` coerces the string to `float` before comparison. A `TypeError` from an incompatible comparison is raised as `RuleEvaluationError` and the original error is chained. The message includes the value, its type name, and the threshold.

`evaluate(metric_key, value, rules)`:

- `value is None` returns a result with `has_violation=False` and no alerts. The rules are not run.
- Every rule is evaluated. There is no stop at the first match. Each match becomes a `RuleAlert`.
- `has_violation` is true when at least one alert was produced.
- Alerts are a tuple, in rule order.

`evaluate_mapped_metrics(mapped_values, rules_by_key)` evaluates `extracted_value` for each mapped item. A key missing from `rules_by_key` uses an empty rule list, so that item is still returned and has no violation. Units are not converted before the comparison.

`parse_rules_from_metric(metric)` reads `metadata_json["rules"]`.

| Input | Result |
|---|---|
| `metadata_json` missing, empty, or not a dict | `[]` |
| `rules` missing or not a list | `[]` |
| A list item that is not a dict | Skipped. |
| Dict item | One `RuleDefinition`. |

For a dict item, `id` becomes `rule_id`, or `{metric.key}_rule_{n}` when `id` is missing. `n` is the 1-based position in the raw list, including items that were skipped. A missing `operator` becomes `">"`. `threshold` is taken as stored, including a missing value of `None`. A missing `severity` becomes `"WARNING"`. A missing `message` becomes `"{metric.name or metric.key} condition triggered."`. Invalid items do not raise.

The workspace API writes this same `rules` list onto `MetricDefinition.metadata_json`. The graph guard and background monitor run `DataGuardPipeline`, which extracts endpoint-bound values via `FieldMappingService` (`extract_value_by_path` + `when_path` filters + `UnitConverter`) and evaluates them with `RuleEvaluator`, with a direct-key fallback for unmapped metrics.

## 9. Exceptions

| Exception | When |
|---|---|
| `UnitConversionError` | Base type. Not raised by itself. |
| `UnknownUnitError` | The unit string is not a known synonym, or a canonical name has no conversion entry. |
| `IncompatibleUnitError` | The two units are different dimensions, including temperature mixed with a linear unit. |
| `FieldMappingError` | Base type for mapping failures. |
| `MissingRequiredFieldError` | An active required path is missing or null. |
| `RuleEvaluationError` | The operator, the `between`/`outside` shape, or the comparison types are unusable. |

`extract_value_by_path` does not use these exceptions. A bad path returns `None`, and only a required mapping turns that into `MissingRequiredFieldError`.

## 10. Boundaries

This package does not:

- load mappings or metrics from a session;
- persist measurements, alerts, or audit events;
- convert units inside field mapping or rule evaluation;
- coerce an extracted value to `metric.data_type`;
- honor `aggregation_method`, `retry_config`, or a monitoring schedule;
- validate `severity` against `INFO`, `WARNING`, and `CRITICAL`;
- treat `bool` as distinct from a number during scaling;
- apply `default` for a required path that missed the payload.

`graph.nodes`, `api.routes.agent`, `application.endpoint_rule_service`, and `application.rule_monitor_service` all use `DataGuardPipeline`, `FieldMappingService`, `UnitConverter`, and `RuleEvaluator`.

## 11. Testing status

Processing unit tests construct values in memory. They do not open PostgreSQL.

| Module | What it currently asserts |
|---|---|
| `test_unit_converter.py` | Bar, MPa, and kPa to psi. Celsius, Fahrenheit, Kelvin, and `°C`. GPM, LPM, and `m3/hr`. Metres to feet and kilopounds to pounds. The same unit is unchanged. Pressure cannot convert to Celsius, and metres cannot convert to kilograms. An unknown unit raises `UnknownUnitError`. |
| `test_field_mapping.py` | Flat, nested, bracket, and digit-segment paths. Multiplier, offset, round, and a null default. A successful map copies the metric unit and rounds. A missing required path raises. An inactive metric is skipped even when the mapping is required. |
| `test_rule_engine.py` | `>`, `<`, `between`, `outside`, and `==`, plus numeric-string coercion. An unknown operator and a bad `between` threshold raise. Two thresholds on one value can both alert. Parsing one metadata rule keeps id, operator, threshold, and severity. A mapped batch alerts only the metric that crossed its rule. |
| `test_data_guard_pipeline.py` | End-to-end `DataGuardPipeline` chaining `FieldMappingService` (nested paths, `when_path`/`when_equals` filters, `UnitConverter` scaling) with `RuleEvaluator`. |

`TESTING.md` in this folder lists the command and the branches these modules do not cover.
